// Article sharing UI. Poster code and QR dependencies load only after a share action.
(function () {
  var article = document.querySelector('.article, article.post');
  var body = document.querySelector('.article .body, article.post [itemprop="articleBody"]');
  if (!article || !body || article.getAttribute('data-share-ready')) return;
  article.setAttribute('data-share-ready', 'true');

  var titleNode = article.querySelector('h1, [itemprop="headline"]');
  var dateNode = article.querySelector('time[datetime], [itemprop="datePublished"]');
  var title = titleNode ? titleNode.textContent.trim() : document.title.split(' · ')[0];
  var date = dateNode ? (dateNode.getAttribute('datetime') || dateNode.getAttribute('content') || dateNode.textContent).trim() : '';
  var canonical = document.querySelector('link[rel="canonical"]');
  var url = canonical ? canonical.href : location.href.split('#')[0];
  var summaryNode = body.querySelector('p');
  var summary = summaryNode ? summaryNode.textContent.replace(/^导语：\s*/, '').trim() : '';
  var posterPromise;

  function loadPoster() {
    if (!posterPromise) posterPromise = new Promise(function (resolve, reject) {
      if (window.onticPoster && window.onticPoster.showArticle) return resolve(window.onticPoster);
      var script = document.createElement('script');
      script.src = '/assets/poster.js';
      script.onload = function () {
        if (window.onticPoster && window.onticPoster.showArticle) resolve(window.onticPoster);
        else reject(new Error('poster.js did not expose showArticle'));
      };
      script.onerror = function () { posterPromise = null; reject(new Error('poster.js failed to load')); };
      document.head.appendChild(script);
    });
    return posterPromise;
  }

  function makeButton(text, className) {
    var button = document.createElement('button');
    button.type = 'button'; button.className = className; button.textContent = text;
    return button;
  }

  var share = makeButton('生成分享图', 'btn article-share-button');
  share.addEventListener('click', function () {
    loadPoster().then(function (poster) {
      poster.showArticle({ kind: 'article', title: title, date: date, summary: summary, url: url });
    }).catch(function () { showNotice('分享图加载失败，请稍后重试。'); });
  });
  var controls = document.createElement('div');
  controls.className = 'article-share-controls';
  controls.appendChild(share);
  if (titleNode && titleNode.parentNode) titleNode.parentNode.insertBefore(controls, titleNode.nextSibling);

  var selectionButton = makeButton('划线分享', 'btn article-selection-button');
  selectionButton.hidden = true;
  document.body.appendChild(selectionButton);
  selectionButton.addEventListener('mousedown', function (event) { event.preventDefault(); });
  selectionButton.addEventListener('click', function () {
    var quote = window.getSelection().toString().trim();
    if (!quote) return;
    selectionButton.hidden = true;
    loadPoster().then(function (poster) {
      poster.showArticle({ kind: 'quote', title: title, date: date, quote: quote, url: url });
    }).catch(function () { showNotice('分享图加载失败，请稍后重试。'); });
  });

  var hideTimer;
  function selectionInsideArticle() {
    var selection = window.getSelection();
    if (!selection || selection.isCollapsed) return null;
    var text = selection.toString().trim();
    if (Array.from(text).length < 4 || !selection.rangeCount) return null;
    var range = selection.getRangeAt(0);
    if (!body.contains(range.commonAncestorContainer)) return null;
    return range;
  }
  function positionSelectionButton() {
    window.clearTimeout(hideTimer);
    var range = selectionInsideArticle();
    if (!range) { selectionButton.hidden = true; return; }
    var rect = range.getBoundingClientRect();
    if (!rect.width && !rect.height) { selectionButton.hidden = true; return; }
    selectionButton.hidden = false;
    var left = Math.max(8, Math.min(window.innerWidth - selectionButton.offsetWidth - 8, rect.left + rect.width / 2 - selectionButton.offsetWidth / 2));
    var top = rect.top - selectionButton.offsetHeight - 10;
    if (top < 8) top = rect.bottom + 10;
    selectionButton.style.left = left + 'px';
    selectionButton.style.top = Math.min(window.innerHeight - selectionButton.offsetHeight - 8, top) + 'px';
  }
  document.addEventListener('selectionchange', function () {
    window.clearTimeout(hideTimer);
    hideTimer = window.setTimeout(positionSelectionButton, 80);
  });
  body.addEventListener('mouseup', function () { window.setTimeout(positionSelectionButton, 0); });
  document.addEventListener('mousedown', function (event) {
    if (event.target !== selectionButton && !selectionButton.contains(event.target)) selectionButton.hidden = true;
  });
  window.addEventListener('resize', function () { if (!selectionButton.hidden) positionSelectionButton(); });
  window.addEventListener('scroll', function () { if (!selectionButton.hidden) positionSelectionButton(); }, true);

  function showNotice(message) {
    var notice = document.querySelector('.article-share-notice');
    if (!notice) {
      notice = document.createElement('div');
      notice.className = 'article-share-notice';
      notice.setAttribute('role', 'status');
      document.body.appendChild(notice);
    }
    notice.textContent = message;
    window.setTimeout(function () { notice.remove(); }, 3000);
  }
})();
