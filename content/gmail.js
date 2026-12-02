/**
 * Content Script for Gmail Integration
 * Adds a direct "Translate PDF" button to PDF attachment chips in Gmail.
 */

(() => {
  const getBrowser = () => (typeof chrome !== 'undefined' ? chrome : browser);

  // SVG Globe Icon
  const GLOBE_ICON_SVG = `
    <svg viewBox="0 0 24 24">
      <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-1 17.93c-3.95-.49-7-3.85-7-7.93 0-.62.08-1.21.21-1.79L9 15v1c0 1.1.9 2 2 2v1.93zm6.9-2.54c-.26-.81-1-1.39-1.9-1.39h-1v-3c0-.55-.45-1-1-1H8v-2h2c.55 0 1-.45 1-1V7h2c1.1 0 2-.9 2-2v-.41c2.93 1.19 5 4.06 5 7.41 0 2.08-.8 3.97-2.1 5.39z"/>
    </svg>
  `;

  function isPdfAttachment(element) {
    const text = (element.innerText || element.textContent || '').toLowerCase();
    const aria = (element.getAttribute('aria-label') || '').toLowerCase();
    const href = (element.getAttribute('href') || '').toLowerCase();
    const title = (element.getAttribute('title') || '').toLowerCase();

    return text.includes('.pdf') || aria.includes('.pdf') || href.includes('.pdf') || title.includes('.pdf');
  }

  function findAttachmentUrl(container) {
    // 1. Look for anchor with view=att or disp=inline
    const link = container.querySelector('a[href*="view=att"], a[href*="disp="], a[href*="/attachment/"], a[download]');
    if (link && link.href) {
      return link.href;
    }
    // 2. Look for any anchor in the card
    const anyLink = container.querySelector('a[href]');
    if (anyLink && anyLink.href && anyLink.href.startsWith('http')) {
      return anyLink.href;
    }
    return null;
  }

  function scanAndDecorateAttachments() {
    // Gmail attachment cards usually have role="button", class .aZo, .a3I, or data-tooltip attributes
    const candidateNodes = document.querySelectorAll(
      '.aZo, .a3I, [role="button"][aria-label*=".pdf" i], [aria-label*=".pdf" i], div[data-tooltip-id]'
    );

    candidateNodes.forEach((node) => {
      // Find the outermost card container for this attachment
      const card = node.closest('.aZo') || node.closest('.a3I') || node;
      if (!card || card.dataset.pdfTranslatorInjected) return;

      if (!isPdfAttachment(card)) return;

      const attachmentUrl = findAttachmentUrl(card);
      if (!attachmentUrl) return;

      card.dataset.pdfTranslatorInjected = 'true';

      const translateBtn = document.createElement('button');
      translateBtn.type = 'button';
      translateBtn.className = 'pdf-translate-gmail-btn';
      translateBtn.title = 'Translate this PDF with PDF Translator';
      translateBtn.innerHTML = `${GLOBE_ICON_SVG}<span>Translate PDF</span>`;

      translateBtn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();

        const latestUrl = findAttachmentUrl(card) || attachmentUrl;
        getBrowser().runtime.sendMessage({
          action: 'OPEN_VIEWER',
          pdfUrl: latestUrl
        });
      });

      // Insert button into attachment action area or bottom of card
      const actionArea = card.querySelector('.aZp, .aZj, [role="toolbar"]') || card;
      actionArea.appendChild(translateBtn);
    });
  }

  // Run on initial load
  scanAndDecorateAttachments();

  // Observe Gmail DOM updates as emails and attachments dynamically render
  const observer = new MutationObserver((mutations) => {
    let shouldScan = false;
    for (const mutation of mutations) {
      if (mutation.addedNodes.length > 0) {
        shouldScan = true;
        break;
      }
    }
    if (shouldScan) {
      scanAndDecorateAttachments();
    }
  });

  observer.observe(document.body, {
    childList: true,
    subtree: true
  });
})();
