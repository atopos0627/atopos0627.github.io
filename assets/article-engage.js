// Article engagement module: static local comments, WeChat tipping modal, visit tracking, and conditional Cloudflare Web Analytics.
(function () {
  var cfg = window.ONTIC_SITE_CONFIG || {};

  // 1. Conditional Cloudflare Web Analytics injection (runs on all pages that include this script).
  function injectCloudflareAnalytics() {
    var token = cfg.analytics && typeof cfg.analytics.cfBeaconToken === 'string'
      ? cfg.analytics.cfBeaconToken.trim()
      : '';
    if (!token || document.querySelector('script[data-ontic-cf-beacon]')) return;
    var beacon = document.createElement('script');
    beacon.defer = true;
    beacon.src = 'https://static.cloudflareinsights.com/beacon.min.js';
    beacon.setAttribute('data-cf-beacon', JSON.stringify({ token: token }));
    beacon.setAttribute('data-ontic-cf-beacon', 'true');
    document.head.appendChild(beacon);
  }

  injectCloudflareAnalytics();

  // 1b. Lightweight anonymous visit tracking (silent, non-blocking).
  function trackArticleVisit() {
    if (typeof fetch !== 'function') return;
    try {
      fetch('https://api.ontic.top/api/custom/track-visit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: window.location.pathname, referrer: document.referrer || '' }),
        keepalive: true
      }).catch(function () {});
    } catch (_) {}
  }

  trackArticleVisit();

  // 2. Article-only engagement UI (tipping + comments).
  var article = document.querySelector('.article, article.post');
  var body = document.querySelector('.article .body, article.post [itemprop="articleBody"]');
  if (!article || !body || article.getAttribute('data-engage-ready')) return;
  article.setAttribute('data-engage-ready', 'true');

  // Inject fallback styles for legacy Hexo posts that do not load /assets/site.css.
  function ensureFallbackStyles() {
    if (document.querySelector('link[href*="/assets/site.css"]') || document.getElementById('ontic-engage-fallback-style')) {
      return;
    }
    var style = document.createElement('style');
    style.id = 'ontic-engage-fallback-style';
    style.textContent = [
      '.engage-card{background:#fff;border:1px solid #e7e3d8;border-radius:8px;padding:24px 28px;margin:28px 0;color:rgba(36,41,47,.9);box-sizing:border-box}',
      '.engage-tip-card{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}',
      '.engage-tip-copy{margin:0;color:#4a4e55;font-size:14px;line-height:1.6}',
      '.engage-btn{display:inline-block;font:inherit;font-size:14px;border:1px solid #24292f;color:#24292f;background:#fff;border-radius:6px;padding:7px 16px;cursor:pointer;text-decoration:none}',
      '.engage-btn:hover{background:#24292f;color:#fff}',
      '.engage-section-title{margin:0;font-size:18px;font-weight:700;color:#24292f}',
      '.engage-comments-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid #e7e3d8}',
      '.engage-comments-msg{margin:0;color:#4a4e55;font-size:14px}',
      '.engage-comment-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:16px}',
      '.engage-comment-item{padding:14px 16px;background:#fbfaf6;border:1px solid #e7e3d8;border-radius:8px}',
      '.engage-comment-meta{display:flex;align-items:baseline;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}',
      '.engage-comment-author{font-weight:700;font-size:14px;color:#24292f}',
      '.engage-comment-date{font-size:12px;color:#7d786e;font-variant-numeric:tabular-nums}',
      '.engage-comment-body{margin:0;font-size:14px;line-height:1.7;color:rgba(36,41,47,.9);white-space:pre-wrap;overflow-wrap:anywhere}',
      '.engage-reply-list{margin-top:12px;padding-left:14px;border-left:2px solid #e7e3d8;display:flex;flex-direction:column;gap:10px}',
      '.engage-reply-card{background:#fff;border:1px solid #e7e3d8;border-radius:6px;padding:10px 14px}',
      '.engage-reply-badge{display:inline-block;margin-left:6px;font-size:11px;font-weight:500;color:#2f6f4f;background:#eef5f0;border-radius:4px;padding:0 6px;vertical-align:1px}',
      '.engage-modal-overlay{position:fixed;inset:0;z-index:80;background:rgba(20,18,15,.58);display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box}',
      '.engage-modal{background:#fff;border:1px solid #e7e3d8;border-radius:10px;width:100%;max-width:400px;max-height:calc(100vh - 32px);overflow-y:auto;padding:22px 24px;box-sizing:border-box;color:rgba(36,41,47,.9)}',
      '.engage-modal-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:8px}',
      '.engage-modal-title{margin:0;font-size:18px;font-weight:700;color:#24292f}',
      '.engage-modal-close{font:inherit;font-size:14px;padding:3px 10px}',
      '.engage-modal-sub{margin:0 0 16px;font-size:13px;color:#7d786e;line-height:1.6}',
      '.engage-qr-wrap{text-align:center;background:#fbfaf6;border:1px solid #e7e3d8;border-radius:8px;padding:16px}',
      '.engage-qr-img{display:block;width:240px;max-width:100%;max-height:62vh;height:auto;object-fit:contain;margin:0 auto;border-radius:6px;background:#fff}',
      '.engage-qr-note{margin:12px 0 0;font-size:13px;color:#4a4e55;line-height:1.5}'
    ].join('\n');
    document.head.appendChild(style);
  }

  ensureFallbackStyles();

  var insertAnchor = article.querySelector('.back');
  function insertIntoArticle(node) {
    if (insertAnchor && insertAnchor.parentNode === article) {
      article.insertBefore(node, insertAnchor);
    } else {
      article.appendChild(node);
    }
  }

  // 3. Tipping button & modal.
  var tippingCfg = cfg.tipping || {};
  if (tippingCfg.enabled !== false) {
    var tipCard = document.createElement('section');
    tipCard.className = 'card engage-card engage-tip-card';
    tipCard.setAttribute('aria-label', '文章赞赏');

    var tipCopy = document.createElement('p');
    tipCopy.className = 'engage-tip-copy';
    tipCopy.textContent = tippingCfg.subtitle || '如果这篇文章对你有启发，欢迎随心赞赏支持持续写作';

    var tipBtn = document.createElement('button');
    tipBtn.type = 'button';
    tipBtn.className = 'btn engage-btn engage-tip-btn';
    tipBtn.textContent = '赞赏 / 请我喝杯咖啡';

    tipCard.appendChild(tipCopy);
    tipCard.appendChild(tipBtn);
    insertIntoArticle(tipCard);

    var modalOverlay = null;

    function closeTipModal() {
      if (!modalOverlay) return;
      modalOverlay.remove();
      modalOverlay = null;
      document.removeEventListener('keydown', onModalKeyDown);
      tipBtn.focus();
    }

    function onModalKeyDown(event) {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeTipModal();
      }
    }

    function openTipModal() {
      if (modalOverlay) return;

      modalOverlay = document.createElement('div');
      modalOverlay.className = 'engage-modal-overlay';
      modalOverlay.setAttribute('role', 'dialog');
      modalOverlay.setAttribute('aria-modal', 'true');
      modalOverlay.setAttribute('aria-labelledby', 'engage-tip-title');

      var modal = document.createElement('div');
      modal.className = 'engage-modal';

      var head = document.createElement('div');
      head.className = 'engage-modal-head';

      var title = document.createElement('h3');
      title.id = 'engage-tip-title';
      title.className = 'engage-modal-title';
      title.textContent = tippingCfg.title || '请我喝杯咖啡';

      var closeBtn = document.createElement('button');
      closeBtn.type = 'button';
      closeBtn.className = 'btn engage-btn engage-modal-close';
      closeBtn.setAttribute('aria-label', '关闭赞赏弹窗');
      closeBtn.textContent = '关闭';
      closeBtn.addEventListener('click', closeTipModal);

      head.appendChild(title);
      head.appendChild(closeBtn);

      var sub = document.createElement('p');
      sub.className = 'engage-modal-sub';
      sub.textContent = tippingCfg.subtitle || '如果这篇文章对你有启发，欢迎随心赞赏支持持续写作';

      var qrWrap = document.createElement('div');
      qrWrap.className = 'engage-qr-wrap';

      var qrImg = document.createElement('img');
      qrImg.className = 'engage-qr-img';
      qrImg.src = tippingCfg.wechatQr || '/assets/tip-wechat.jpg';
      qrImg.alt = '微信赞赏二维码';

      var qrNote = document.createElement('p');
      qrNote.className = 'engage-qr-note';
      qrNote.textContent = '打开微信扫一扫，感谢支持持续写作';

      qrWrap.appendChild(qrImg);
      qrWrap.appendChild(qrNote);

      modal.appendChild(head);
      modal.appendChild(sub);
      modal.appendChild(qrWrap);
      modalOverlay.appendChild(modal);

      modalOverlay.addEventListener('click', function (event) {
        if (event.target === modalOverlay) closeTipModal();
      });

      document.body.appendChild(modalOverlay);
      document.addEventListener('keydown', onModalKeyDown);
      closeBtn.focus();
    }

    tipBtn.addEventListener('click', openTipModal);
  }

  // 4. Static local comments section.
  function extractArticleSlug(pathname) {
    var clean = String(pathname || '').replace(/\/index\.html$/i, '').replace(/\/+$/, '');
    var match = clean.match(/^\/posts\/([a-z0-9-]+)$/);
    return match ? match[1] : '';
  }

  function createMetaRow(authorName, dateText, badgeText) {
    var meta = document.createElement('div');
    meta.className = 'engage-comment-meta';

    var authorWrap = document.createElement('span');
    var authorEl = document.createElement('span');
    authorEl.className = 'engage-comment-author';
    authorEl.textContent = authorName;
    authorWrap.appendChild(authorEl);

    if (badgeText) {
      var badge = document.createElement('span');
      badge.className = 'engage-reply-badge';
      badge.textContent = badgeText;
      authorWrap.appendChild(badge);
    }

    var dateEl = document.createElement('time');
    dateEl.className = 'engage-comment-date';
    dateEl.textContent = dateText || '';
    if (dateText) dateEl.setAttribute('datetime', dateText);

    meta.appendChild(authorWrap);
    meta.appendChild(dateEl);
    return meta;
  }

  var commentsCfg = cfg.comments || {};
  var commentEmail = (typeof commentsCfg.email === 'string' && commentsCfg.email.trim())
    ? commentsCfg.email.trim()
    : 'happydsz@126.com';
  var defaultReplyAuthor = (typeof commentsCfg.replyAuthor === 'string' && commentsCfg.replyAuthor.trim())
    ? commentsCfg.replyAuthor.trim()
    : 'max-KindAI';

  var slug = extractArticleSlug(window.location.pathname);
  var headingEl = article.querySelector('h1');
  var articleTitle = (headingEl && headingEl.textContent.trim()) || document.title || slug || 'ontic.top';

  var commentCard = document.createElement('section');
  commentCard.className = 'card engage-card engage-comments';
  commentCard.id = 'comments';
  commentCard.setAttribute('aria-label', '文章评论');

  var commentHead = document.createElement('div');
  commentHead.className = 'engage-comments-head';

  var commentTitle = document.createElement('h2');
  commentTitle.className = 'engage-section-title';
  commentTitle.textContent = '评论（0）';

  var mailBtn = document.createElement('a');
  mailBtn.className = 'btn engage-btn engage-mail-btn';
  mailBtn.href = 'mailto:' + commentEmail + '?subject=' + encodeURIComponent('评论文章：' + articleTitle);
  mailBtn.textContent = '写信留言';

  commentHead.appendChild(commentTitle);
  commentHead.appendChild(mailBtn);
  commentCard.appendChild(commentHead);

  var commentBodyWrap = document.createElement('div');
  commentBodyWrap.className = 'engage-comments-body';
  commentCard.appendChild(commentBodyWrap);

  function renderComments(items) {
    var list = Array.isArray(items) ? items : [];
    while (commentBodyWrap.firstChild) {
      commentBodyWrap.removeChild(commentBodyWrap.firstChild);
    }
    commentTitle.textContent = '评论（' + list.length + '）';

    if (list.length === 0) {
      var emptyMsg = document.createElement('p');
      emptyMsg.className = 'engage-comments-msg';
      emptyMsg.textContent = '暂无评论，欢迎通过邮件分享你的想法';
      commentBodyWrap.appendChild(emptyMsg);
      return;
    }

    var ul = document.createElement('ul');
    ul.className = 'engage-comment-list';

    for (var i = 0; i < list.length; i += 1) {
      var item = list[i] || {};
      var li = document.createElement('li');
      li.className = 'engage-comment-item';
      if (item.id) li.setAttribute('data-comment-id', String(item.id));

      li.appendChild(createMetaRow(item.author || '匿名读者', item.date || '', ''));

      var bodyP = document.createElement('p');
      bodyP.className = 'engage-comment-body';
      bodyP.textContent = item.content || '';
      li.appendChild(bodyP);

      if (Array.isArray(item.replies) && item.replies.length > 0) {
        var repliesWrap = document.createElement('div');
        repliesWrap.className = 'engage-reply-list';

        for (var j = 0; j < item.replies.length; j += 1) {
          var reply = item.replies[j] || {};
          var replyCard = document.createElement('div');
          replyCard.className = 'engage-reply-card';

          replyCard.appendChild(
            createMetaRow(reply.author || defaultReplyAuthor, reply.date || '', '作者')
          );

          var replyP = document.createElement('p');
          replyP.className = 'engage-comment-body';
          replyP.textContent = reply.content || '';
          replyCard.appendChild(replyP);

          repliesWrap.appendChild(replyCard);
        }

        li.appendChild(repliesWrap);
      }

      ul.appendChild(li);
    }

    commentBodyWrap.appendChild(ul);
  }

  insertIntoArticle(commentCard);

  if (slug && typeof fetch === 'function') {
    fetch('/data/comments/' + encodeURIComponent(slug) + '.json', { credentials: 'same-origin' })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (data) {
        renderComments(data && data.comments);
      })
      .catch(function () {
        renderComments([]);
      });
  } else {
    renderComments([]);
  }
})();
