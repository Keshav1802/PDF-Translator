/**
 * Background Service Worker / Script for PDF Translator
 * Compatible with Chrome MV3 and Firefox MV3
 * Handles context menus, tab creation, and CORS-free translation fetches
 */

const getBrowser = () => (typeof chrome !== 'undefined' ? chrome : browser);

// Initialize context menus
getBrowser().runtime.onInstalled.addListener(() => {
  const browserApi = getBrowser();

  browserApi.contextMenus.create({
    id: 'translate-pdf-page',
    title: '🌐 Translate this PDF with PDF Translator',
    contexts: ['page', 'frame'],
    documentUrlPatterns: [
      '*://*/*.pdf*',
      'file://*/*.pdf*',
      '*://mail.google.com/*',
      '*://*.googleusercontent.com/*',
      '*://drive.google.com/*'
    ]
  });

  browserApi.contextMenus.create({
    id: 'translate-pdf-link',
    title: '🌐 Translate linked PDF with PDF Translator',
    contexts: ['link'],
    targetUrlPatterns: [
      '*://*/*.pdf*',
      'file://*/*.pdf*',
      '*://mail.google.com/*',
      '*://*.googleusercontent.com/*',
      '*://drive.google.com/*'
    ]
  });
});

// Handle context menu clicks
getBrowser().contextMenus.onClicked.addListener((info, tab) => {
  let targetPdfUrl = '';

  if (info.menuItemId === 'translate-pdf-link' && info.linkUrl) {
    targetPdfUrl = info.linkUrl;
  } else if (info.menuItemId === 'translate-pdf-page' && (tab?.url || info.pageUrl)) {
    targetPdfUrl = tab?.url || info.pageUrl;
  }

  if (targetPdfUrl) {
    openViewerWithPdf(targetPdfUrl);
  }
});

// Auto-detect & translate Gmail PDF attachments opened in new tabs
const interceptedTabs = new Set();

getBrowser().tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (!tab || !tab.url) return;
  if (tab.url.startsWith('chrome-extension://') || tab.url.startsWith('moz-extension://')) return;

  // Trigger when tab has loaded its title or completed loading
  if (isGmailAttachmentPdf(tab.url, tab.title)) {
    if (interceptedTabs.has(tabId)) return;

    getBrowser().storage.sync.get({ autoTranslateGmail: true }, (items) => {
      if (items.autoTranslateGmail !== false) {
        interceptedTabs.add(tabId);
        setTimeout(() => interceptedTabs.delete(tabId), 15000);

        const viewerUrl = getBrowser().runtime.getURL(`viewer/viewer.html?pdf=${encodeURIComponent(tab.url)}`);
        getBrowser().tabs.update(tabId, { url: viewerUrl });
      }
    });
  }
});

getBrowser().tabs.onRemoved.addListener((tabId) => {
  interceptedTabs.delete(tabId);
});

function isGmailAttachmentPdf(url, title = '') {
  if (!url) return false;
  const u = url.toLowerCase();
  const t = (title || '').toLowerCase();

  const isGmailHost = u.includes('mail.google.com') || u.includes('googleusercontent.com');
  const isAttachmentEndpoint = u.includes('view=att') || u.includes('disp=inline') || u.includes('/attachment/');
  const isDriveHost = u.includes('drive.google.com/file/d/');

  if (!isGmailHost && !isDriveHost) return false;

  const isPdfDoc = u.includes('.pdf') || t.includes('.pdf') || (u.includes('filename=') && u.includes('.pdf'));
  return (isGmailHost && isAttachmentEndpoint && isPdfDoc) || (isDriveHost && isPdfDoc);
}

// Global shared translation cache across all pages & tabs
const backgroundTranslationCache = new Map();

// Concurrency-limited queue to prevent HTTP 429 rate limiting during fast scrolling
let activeTranslationsCount = 0;
const MAX_CONCURRENT_TRANSLATIONS = 2;
const translationQueue = [];

function enqueueTranslationTask(taskFn) {
  return new Promise((resolve, reject) => {
    translationQueue.push({ taskFn, resolve, reject });
    processTranslationQueue();
  });
}

async function processTranslationQueue() {
  if (activeTranslationsCount >= MAX_CONCURRENT_TRANSLATIONS || translationQueue.length === 0) {
    return;
  }
  activeTranslationsCount++;
  const { taskFn, resolve, reject } = translationQueue.shift();
  try {
    const result = await taskFn();
    resolve(result);
  } catch (err) {
    reject(err);
  } finally {
    activeTranslationsCount--;
    // Short 60ms breather between queue items to prevent rate limits
    setTimeout(() => processTranslationQueue(), 60);
  }
}

// Handle incoming messages (including CORS-bypassing background translation)
getBrowser().runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.action === 'OPEN_VIEWER') {
    openViewerWithPdf(message.pdfUrl);
    sendResponse({ success: true });
    return true;
  }

  if (message.action === 'OPEN_LOCAL_VIEWER') {
    const viewerUrl = getBrowser().runtime.getURL('viewer/viewer.html');
    getBrowser().tabs.create({ url: viewerUrl });
    sendResponse({ success: true });
    return true;
  }

  if (message.action === 'FETCH_PDF_BUFFER') {
    fetchPdfBufferInBg(message.url)
      .then((base64) => sendResponse({ success: true, base64 }))
      .catch((err) => sendResponse({ success: false, error: err.message }));
    return true;
  }

  if (message.action === 'TRANSLATE_BATCH') {
    enqueueTranslationTask(() => executeBackgroundTranslation(message.texts, message.targetLang, message.sourceLang))
      .then((result) => sendResponse({ success: true, data: result }))
      .catch((err) => sendResponse({ success: false, error: err.message }));
    return true; // Keep channel open for async response
  }

  if (message.action === 'TRANSLATE_GEMINI') {
    enqueueTranslationTask(() => executeBackgroundGeminiTranslation(
      message.texts,
      message.targetLang,
      message.sourceLang,
      message.apiKey,
      message.modelName
    ))
      .then((result) => sendResponse({ success: true, data: result }))
      .catch((err) => sendResponse({ success: false, error: err.message }));
    return true; // Keep channel open for async response
  }

  if (message.action === 'PERFORM_OCR') {
    executeBackgroundOcr(message.base64Image, message.language)
      .then((parsedText) => sendResponse({ success: true, parsedText }))
      .catch((err) => sendResponse({ success: false, error: err.message }));
    return true;
  }
});

function normalizePdfUrl(url) {
  if (!url) return url;
  // Convert Google Drive view URL to direct export stream
  const driveMatch = url.match(/drive\.google\.com\/file\/d\/([a-zA-Z0-9_-]+)/);
  if (driveMatch && driveMatch[1]) {
    return `https://drive.google.com/uc?export=download&id=${driveMatch[1]}`;
  }
  return url;
}

async function fetchPdfBufferInBg(rawUrl) {
  const url = normalizePdfUrl(rawUrl);

  const resp = await fetch(url, {
    method: 'GET',
    credentials: 'include',
    headers: {
      'Accept': 'application/pdf,*/*;q=0.8'
    }
  });

  if (!resp.ok) {
    throw new Error(`HTTP error ${resp.status} (${resp.statusText})`);
  }

  const buffer = await resp.arrayBuffer();
  if (!buffer || buffer.byteLength === 0) {
    throw new Error('Retrieved PDF data stream is empty');
  }

  // Validate PDF magic bytes (%PDF-)
  if (buffer.byteLength >= 5) {
    const headerBytes = new Uint8Array(buffer.slice(0, 5));
    const headerStr = String.fromCharCode.apply(null, headerBytes);
    if (headerStr !== '%PDF-') {
      const previewBytes = new Uint8Array(buffer.slice(0, Math.min(buffer.byteLength, 300)));
      const previewStr = String.fromCharCode.apply(null, previewBytes).toLowerCase();
      if (previewStr.includes('<!doctype') || previewStr.includes('<html') || previewStr.includes('login') || previewStr.includes('accounts.google')) {
        throw new Error('Google sign-in required or attachment session expired. Please open the email and try again, or download the PDF and drag it into the viewer.');
      }
      throw new Error('The retrieved file is not a valid PDF document.');
    }
  }

  const bytes = new Uint8Array(buffer);
  let binary = '';
  const chunkSize = 8192;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const chunk = bytes.subarray(i, Math.min(i + chunkSize, bytes.length));
    binary += String.fromCharCode.apply(null, chunk);
  }
  return btoa(binary);
}

function openViewerWithPdf(pdfUrl) {
  const browserApi = getBrowser();
  const normalized = normalizePdfUrl(pdfUrl);
  const viewerUrl = browserApi.runtime.getURL(`viewer/viewer.html?pdf=${encodeURIComponent(normalized)}`);
  browserApi.tabs.create({ url: viewerUrl });
}

/**
 * Background translation runner (bypasses CORS restrictions)
 * Features shared background memory cache & intelligent chunking with rate-limit protection
 */
async function executeBackgroundTranslation(texts, targetLang = 'en', sourceLang = 'auto') {
  if (!texts || texts.length === 0) {
    return { translations: [], detectedLang: sourceLang };
  }

  const effectiveTarget = targetLang || 'en';
  const effectiveSource = sourceLang || 'auto';
  const results = new Array(texts.length);
  let detectedLanguage = effectiveSource;

  // 1. Resolve from background shared memory cache first
  const uncachedIndices = [];
  const uncachedTexts = [];

  for (let idx = 0; idx < texts.length; idx++) {
    const raw = texts[idx];
    const trimmed = (raw || '').trim();

    if (!trimmed || /^[\d\s\p{P}]+$/u.test(trimmed)) {
      results[idx] = raw;
      continue;
    }

    const cacheKey = `${effectiveSource}:${effectiveTarget}:${trimmed}`;
    if (backgroundTranslationCache.has(cacheKey)) {
      results[idx] = backgroundTranslationCache.get(cacheKey);
    } else {
      uncachedIndices.push(idx);
      uncachedTexts.push(trimmed);
    }
  }

  // If all strings were resolved from cache, return immediately (0ms, 0 network requests!)
  if (uncachedTexts.length === 0) {
    return { translations: results, detectedLang: detectedLanguage };
  }

  // 2. Translate uncached items in robust chunks (up to 50 items per chunk)
  const delimiter = '\n[[[TR_SEP]]]\n';
  const sepRegex = /\s*(?:\[\[\[\s*TR_SEP\s*\]\]\]|\[\[\s*TR_SEP\s*\]\]|TR_SEP)\s*/gi;
  const chunkSize = 50;

  for (let i = 0; i < uncachedTexts.length; i += chunkSize) {
    const chunk = uncachedTexts.slice(i, i + chunkSize);
    const chunkIndices = uncachedIndices.slice(i, i + chunkSize);
    const joined = chunk.join(delimiter);

    let chunkTranslations = null;

    // Attempt batch translation with backoff retry on HTTP 429
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const params = new URLSearchParams();
        params.append('client', 'gtx');
        params.append('sl', effectiveSource);
        params.append('tl', effectiveTarget);
        params.append('dt', 't');
        params.append('q', joined);

        const response = await fetch('https://translate.googleapis.com/translate_a/single', {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: params.toString()
        });

        if (response.status === 429) {
          console.warn(`[PDF Translator] Rate limit encountered, backing off for 1200ms... (attempt ${attempt + 1})`);
          await sleep(1200);
          continue;
        }

        if (!response.ok) {
          throw new Error(`Google Translate status ${response.status}`);
        }

        const json = await response.json();
        if (json[2]) detectedLanguage = json[2];

        let combined = '';
        if (json[0] && Array.isArray(json[0])) {
          for (const item of json[0]) {
            if (item && item[0]) combined += item[0];
          }
        }

        const splitParts = combined.split(sepRegex).map(p => p.trim());

        if (splitParts.length === chunk.length) {
          chunkTranslations = splitParts;
        } else if (splitParts.length > 0) {
          chunkTranslations = new Array(chunk.length);
          for (let k = 0; k < chunk.length; k++) {
            chunkTranslations[k] = splitParts[k] || chunk[k];
          }
        }
        break; // Success, exit retry loop
      } catch (err) {
        console.warn(`[PDF Translator] Batch translation chunk failed (attempt ${attempt + 1}):`, err);
        if (attempt < 1) await sleep(800);
      }
    }

    // Apply translations and cache them
    for (let j = 0; j < chunk.length; j++) {
      const origIdx = chunkIndices[j];
      const translatedVal = (chunkTranslations && chunkTranslations[j]) ? chunkTranslations[j] : chunk[j];
      results[origIdx] = translatedVal;

      // Cache valid translations
      if (translatedVal && translatedVal !== chunk[j]) {
        const cacheKey = `${effectiveSource}:${effectiveTarget}:${chunk[j]}`;
        backgroundTranslationCache.set(cacheKey, translatedVal);
      }
    }

    // Gentle throttle between multi-chunks
    if (i + chunkSize < uncachedTexts.length) {
      await sleep(120);
    }
  }

  // Guarantee all positions have values
  for (let m = 0; m < results.length; m++) {
    if (results[m] === undefined) {
      results[m] = texts[m];
    }
  }

  return {
    translations: results,
    detectedLang: detectedLanguage
  };
}

async function translateSingleInBg(text, targetLang, sourceLang) {
  if (!text || !text.trim() || /^[\d\s\p{P}]+$/u.test(text.trim())) {
    return text;
  }
  const url = `https://translate.googleapis.com/translate_a/single?client=gtx&sl=${encodeURIComponent(sourceLang || 'auto')}&tl=${encodeURIComponent(targetLang || 'en')}&dt=t&q=${encodeURIComponent(text)}`;
  const resp = await fetch(url);
  if (!resp.ok) return text;
  const json = await resp.json();
  let translated = '';
  if (json[0] && Array.isArray(json[0])) {
    for (const item of json[0]) {
      if (item && item[0]) translated += item[0];
    }
  }
  return translated || text;
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

async function executeBackgroundOcr(base64Image, language = 'chs') {
  const langMap = {
    'zh-CN': 'chs', 'zh': 'chs', 'zh-TW': 'cht',
    'ja': 'jpn', 'ko': 'kor', 'fr': 'fre', 'de': 'ger',
    'es': 'spa', 'ru': 'rus', 'ar': 'ara', 'it': 'ita', 'pt': 'por'
  };
  const ocrLang = langMap[language] || 'chs';

  const formData = new URLSearchParams();
  formData.append('base64Image', base64Image);
  formData.append('language', ocrLang);
  formData.append('isOverlayRequired', 'false');
  formData.append('OCREngine', '2');
  formData.append('apikey', 'helloworld');

  const response = await fetch('https://api.ocr.space/parse/image', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: formData.toString()
  });

  if (!response.ok) {
    throw new Error(`OCR service returned HTTP ${response.status}`);
  }

  const json = await response.json();
  if (json.IsErroredOnProcessing) {
    throw new Error(json.ErrorMessage?.[0] || 'OCR processing error');
  }

  const parsedText = json.ParsedResults?.[0]?.ParsedText || '';
  return parsedText;
}

/**
 * Background Gemini translation runner (bypasses CORS & Firefox extension page restrictions)
 * Features auto-chunking (max 25 items) and robust markdown/JSON parse recovery
 */
async function executeBackgroundGeminiTranslation(texts, targetLang = 'en', sourceLang = 'auto', apiKey, modelName = 'gemini-1.5-flash') {
  if (!apiKey) {
    throw new Error('MISSING_API_KEY: Gemini API key is missing. Please provide it in Settings.');
  }
  if (!texts || texts.length === 0) {
    return { translations: [], detectedLang: sourceLang };
  }

  const effectiveTarget = targetLang || 'en';
  const effectiveSource = sourceLang || 'auto';
  const results = new Array(texts.length);

  const translatableIndices = [];
  const translatableTexts = [];

  for (let i = 0; i < texts.length; i++) {
    const raw = texts[i];
    const trimmed = (raw || '').trim();
    if (!trimmed || /^[\d\s\p{P}]+$/u.test(trimmed)) {
      results[i] = raw;
    } else {
      translatableIndices.push(i);
      translatableTexts.push(trimmed);
    }
  }

  if (translatableTexts.length === 0) {
    return { translations: results, detectedLang: effectiveSource };
  }

  // Chunk in batches of 25 to ensure Gemini stays within token limits and avoids array truncation
  const CHUNK_SIZE = 25;
  const model = modelName || 'gemini-1.5-flash';

  for (let c = 0; c < translatableTexts.length; c += CHUNK_SIZE) {
    const chunkTexts = translatableTexts.slice(c, c + CHUNK_SIZE);
    const chunkIndices = translatableIndices.slice(c, c + CHUNK_SIZE);

    const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${apiKey}`;
    const prompt = `You are a high-precision professional document translation engine.
Translate the following JSON array of strings into '${effectiveTarget}' (source language is '${effectiveSource}').
Guidelines:
1. Maintain exact semantic meaning, technical terms, and document tone.
2. Keep numbers, formulas, punctuation, bullet symbols intact.
3. Return ONLY a valid JSON array of translated strings with exactly ${chunkTexts.length} items.

Input:
${JSON.stringify(chunkTexts)}`;

    const body = {
      contents: [{ parts: [{ text: prompt }] }],
      generationConfig: {
        temperature: 0.1,
        responseMimeType: 'application/json'
      }
    };

    const resp = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });

    if (!resp.ok) {
      let errDetails = '';
      try {
        const errJson = await resp.json();
        errDetails = errJson.error?.message || errJson.error?.status || '';
      } catch (e) {}

      if (resp.status === 400 && errDetails.toLowerCase().includes('api_key_invalid')) {
        throw new Error('INVALID_API_KEY: The provided Gemini API key is invalid. Please check Google AI Studio.');
      } else if (resp.status === 429 || errDetails.includes('RESOURCE_EXHAUSTED')) {
        throw new Error('QUOTA_EXHAUSTED: Gemini API quota exceeded (15 req/min on free tier).');
      } else {
        throw new Error(`Gemini API HTTP ${resp.status}: ${errDetails || resp.statusText}`);
      }
    }

    const data = await resp.json();
    const candidate = data.candidates?.[0]?.content?.parts?.[0]?.text;
    if (!candidate) throw new Error('Empty translation candidate from Gemini');

    let cleanText = (candidate || '').trim();
    // Strip markdown code fences if present (e.g. ````json ... ````)
    cleanText = cleanText.replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/i, '').trim();

    let parsed;
    try {
      parsed = JSON.parse(cleanText);
    } catch (parseErr) {
      const match = cleanText.match(/\[[\s\S]*\]/);
      if (match) {
        parsed = JSON.parse(match[0]);
      } else {
        throw new Error(`Invalid JSON returned by Gemini: ${parseErr.message}`);
      }
    }

    if (!Array.isArray(parsed)) {
      if (typeof parsed === 'object' && parsed !== null) {
        parsed = Object.values(parsed).find(v => Array.isArray(v)) || Object.values(parsed);
      }
    }

    for (let k = 0; k < chunkIndices.length; k++) {
      const origIdx = chunkIndices[k];
      results[origIdx] = (Array.isArray(parsed) && parsed[k] !== undefined) ? parsed[k] : chunkTexts[k];
    }
  }

  for (let i = 0; i < results.length; i++) {
    if (results[i] === undefined) {
      results[i] = texts[i];
    }
  }

  return { translations: results, detectedLang: effectiveSource };
}
