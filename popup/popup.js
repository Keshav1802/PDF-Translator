/**
 * Popup Script for PDF Translator Extension
 */

const getBrowser = () => (typeof chrome !== 'undefined' ? chrome : browser);

document.addEventListener('DOMContentLoaded', async () => {
  const browserApi = getBrowser();

  const tabStatusCard = document.getElementById('tab-status-card');
  const statusTitle = document.getElementById('status-title');
  const statusSub = document.getElementById('status-sub');
  const btnTranslateActive = document.getElementById('btn-translate-active-tab');
  const btnOpenViewer = document.getElementById('btn-open-viewer');
  const selectTargetLang = document.getElementById('popup-target-lang');

  let activePdfUrl = null;

  // Load saved target language preference
  if (browserApi.storage && browserApi.storage.sync) {
    browserApi.storage.sync.get({ targetLang: 'en' }, (items) => {
      if (items.targetLang) selectTargetLang.value = items.targetLang;
    });
  }

  // Handle target language change
  selectTargetLang.addEventListener('change', (e) => {
    if (browserApi.storage && browserApi.storage.sync) {
      browserApi.storage.sync.set({ targetLang: e.target.value });
    }
  });

  // Helper to detect if a tab contains or represents a PDF document
  function detectPdfInTab(tab) {
    if (!tab || !tab.url) return { isPdf: false };
    const url = tab.url.toLowerCase();
    const title = (tab.title || '').toLowerCase();

    // 1. Direct PDF URL
    if (url.includes('.pdf') || (url.startsWith('chrome-extension://') && url.includes('.pdf')) || (url.startsWith('file://') && url.includes('.pdf'))) {
      let fileName = 'Current Tab PDF';
      try {
        const parts = tab.url.split('/');
        fileName = parts[parts.length - 1].split('?')[0] || fileName;
      } catch (e) {}
      return { isPdf: true, url: tab.url, fileName, type: 'direct' };
    }

    // 2. Gmail Attachment Tab
    const isGmailHost = url.includes('mail.google.com') || url.includes('googleusercontent.com');
    const isAttachmentEndpoint = url.includes('view=att') || url.includes('disp=inline') || url.includes('/attachment/');
    if (isGmailHost && (isAttachmentEndpoint || title.includes('.pdf'))) {
      let fileName = 'Gmail Attachment.pdf';
      if (tab.title && tab.title.toLowerCase().includes('.pdf')) {
        fileName = tab.title;
      } else {
        try {
          const urlObj = new URL(tab.url);
          fileName = urlObj.searchParams.get('filename') || fileName;
        } catch (e) {}
      }
      return { isPdf: true, url: tab.url, fileName, type: 'gmail' };
    }

    // 3. Google Drive PDF viewer
    if (url.includes('drive.google.com/file/d/')) {
      let fileName = tab.title || 'Google Drive PDF';
      return { isPdf: true, url: tab.url, fileName, type: 'drive' };
    }

    // 4. Tab title ends with .pdf
    if (title.endsWith('.pdf') || title.includes('.pdf')) {
      return { isPdf: true, url: tab.url, fileName: tab.title, type: 'title' };
    }

    return { isPdf: false };
  }

  // Query active tab to check if a PDF is open
  try {
    const [activeTab] = await browserApi.tabs.query({ active: true, currentWindow: true });

    if (activeTab && activeTab.url) {
      const detection = detectPdfInTab(activeTab);

      if (detection.isPdf) {
        activePdfUrl = detection.url;
        tabStatusCard.classList.add('pdf-found');
        statusTitle.textContent = detection.fileName;
        statusSub.textContent = detection.type === 'gmail'
          ? 'Gmail attachment ready to translate'
          : 'Ready to translate in new tab';
        btnTranslateActive.disabled = false;
      } else {
        statusTitle.textContent = 'No PDF in active tab';
        statusSub.textContent = 'Open a PDF or use viewer upload';
        btnTranslateActive.disabled = true;
      }
    }
  } catch (err) {
    console.error('Failed to query active tab:', err);
    statusTitle.textContent = 'PDF Translator Ready';
    statusSub.textContent = 'Open viewer to translate any PDF';
  }

  // Translate active PDF tab
  btnTranslateActive.addEventListener('click', () => {
    if (activePdfUrl) {
      const viewerUrl = browserApi.runtime.getURL(`viewer/viewer.html?pdf=${encodeURIComponent(activePdfUrl)}`);
      browserApi.tabs.create({ url: viewerUrl });
      window.close();
    }
  });

  // Open empty viewer
  btnOpenViewer.addEventListener('click', () => {
    const viewerUrl = browserApi.runtime.getURL('viewer/viewer.html');
    browserApi.tabs.create({ url: viewerUrl });
    window.close();
  });
});
