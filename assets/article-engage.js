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
      fetch('https://new.ontic.top/api/custom/track-visit', {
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
      '.engage-comment-form{display:flex;flex-direction:column;gap:12px;margin-bottom:20px;padding-bottom:18px;border-bottom:1px solid #e7e3d8}',
      '.engage-field{display:flex;flex-direction:column;gap:4px}',
      '.engage-label{font-size:13px;color:#4a4e55}',
      '.engage-input,.engage-textarea{width:100%;font:inherit;font-size:14px;line-height:1.6;color:rgba(36,41,47,.9);background:#fbfaf6;border:1px solid #e7e3d8;border-radius:6px;padding:8px 12px;box-sizing:border-box}',
      '.engage-input:focus,.engage-textarea:focus{outline:none;border-color:#24292f;background:#fff}',
      '.engage-textarea{resize:vertical;min-height:84px}',
      '.engage-form-foot{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}',
      '.engage-form-hint{margin:0;font-size:12px;color:#7d786e}',
      '.engage-form-msg{margin:0;font-size:13px;color:#9a3b2e}',
      '.engage-form-msg:empty{display:none}',
      '.engage-comments-msg{margin:0;color:#4a4e55;font-size:14px}',
      '.engage-comment-list{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:16px}',
      '.engage-comment-item{padding:14px 16px;background:#fbfaf6;border:1px solid #e7e3d8;border-radius:8px}',
      '.engage-comment-meta{display:flex;align-items:baseline;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:6px}',
      '.engage-comment-right{display:inline-flex;align-items:baseline;gap:10px}',
      '.engage-comment-author{font-weight:700;font-size:14px;color:#24292f}',
      '.engage-comment-date{font-size:12px;color:#7d786e;font-variant-numeric:tabular-nums}',
      '.engage-comment-delete{font:inherit;font-size:12px;color:#7d786e;background:none;border:none;padding:0;cursor:pointer}',
      '.engage-comment-delete:hover{color:#9a3b2e;text-decoration:underline}',
      '.engage-comment-body{margin:0;font-size:14px;line-height:1.7;color:rgba(36,41,47,.9);white-space:pre-wrap;overflow-wrap:anywhere}',
      '.engage-reply-list{margin-top:12px;padding-left:14px;border-left:2px solid #e7e3d8;display:flex;flex-direction:column;gap:10px}',
      '.engage-reply-card{background:#fff;border:1px solid #e7e3d8;border-radius:6px;padding:10px 14px}',
      '.engage-reply-badge{display:inline-block;margin-left:6px;font-size:11px;font-weight:500;color:#2f6f4f;background:#eef5f0;border-radius:4px;padding:0 6px;vertical-align:1px}',
      '.engage-local-badge{display:inline-block;margin-left:6px;font-size:11px;font-weight:500;color:#4a4e55;background:#f5f4ed;border:1px solid #e7e3d8;border-radius:4px;padding:0 6px;vertical-align:1px}',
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

  // 4. Direct in-page comments (static JSON + browser localStorage).
  var STORAGE_PREFIX = 'ontic_local_comments_';
  var MAX_AUTHOR_LEN = 32;
  var MAX_CONTENT_LEN = 1000;

  function extractArticleSlug(pathname) {
    var clean = String(pathname || '').replace(/\/index\.html$/i, '').replace(/\/+$/, '');
    var match = clean.match(/^\/posts\/([a-z0-9-]+)$/);
    return match ? match[1] : '';
  }

  function getStorageKey(articleSlug, pathname) {
    if (articleSlug) return STORAGE_PREFIX + articleSlug;
    var normalized = String(pathname || '')
      .replace(/\/index\.html$/i, '')
      .replace(/^\/+|\/+$/g, '')
      .replace(/[^a-zA-Z0-9_-]+/g, '_');
    return STORAGE_PREFIX + (normalized || 'page');
  }

  function formatLocalDate(dateObj) {
    var y = dateObj.getFullYear();
    var m = String(dateObj.getMonth() + 1);
    var d = String(dateObj.getDate());
    return y + '-' + (m.length < 2 ? '0' + m : m) + '-' + (d.length < 2 ? '0' + d : d);
  }

  function loadLocalComments(storageKey) {
    try {
      var raw = window.localStorage.getItem(storageKey);
      if (!raw) return [];
      var parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      var out = [];
      for (var i = 0; i < parsed.length; i += 1) {
        var entry = parsed[i];
        if (!entry || typeof entry !== 'object') continue;
        var content = typeof entry.content === 'string' ? entry.content.trim() : '';
        if (!content) continue;
        out.push({
          id: typeof entry.id === 'string' && entry.id ? entry.id : 'local_' + i,
          author: (typeof entry.author === 'string' && entry.author.trim()) ? entry.author.trim().slice(0, MAX_AUTHOR_LEN) : '访客',
          content: content.slice(0, MAX_CONTENT_LEN),
          date: typeof entry.date === 'string' ? entry.date : '',
          isLocal: true
        });
      }
      return out;
    } catch (_) {
      return [];
    }
  }

  function saveLocalComments(storageKey, items) {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(items));
      return true;
    } catch (_) {
      return false;
    }
  }

  function createMetaRow(authorName, dateText, badgeText, badgeClass, onDelete) {
    var meta = document.createElement('div');
    meta.className = 'engage-comment-meta';

    var authorWrap = document.createElement('span');
    var authorEl = document.createElement('span');
    authorEl.className = 'engage-comment-author';
    authorEl.textContent = authorName;
    authorWrap.appendChild(authorEl);

    if (badgeText) {
      var badge = document.createElement('span');
      badge.className = badgeClass || 'engage-reply-badge';
      badge.textContent = badgeText;
      authorWrap.appendChild(badge);
    }

    var rightWrap = document.createElement('span');
    rightWrap.className = 'engage-comment-right';

    var dateEl = document.createElement('time');
    dateEl.className = 'engage-comment-date';
    dateEl.textContent = dateText || '';
    if (dateText) dateEl.setAttribute('datetime', dateText);
    rightWrap.appendChild(dateEl);

    if (typeof onDelete === 'function') {
      var delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'engage-comment-delete';
      delBtn.textContent = '删除';
      delBtn.addEventListener('click', onDelete);
      rightWrap.appendChild(delBtn);
    }

    meta.appendChild(authorWrap);
    meta.appendChild(rightWrap);
    return meta;
  }

  var commentsCfg = cfg.comments || {};
  var defaultReplyAuthor = (typeof commentsCfg.replyAuthor === 'string' && commentsCfg.replyAuthor.trim())
    ? commentsCfg.replyAuthor.trim()
    : 'max-KindAI';

  var slug = extractArticleSlug(window.location.pathname);
  var storageKey = getStorageKey(slug, window.location.pathname);

  var commentCard = document.createElement('section');
  commentCard.className = 'card engage-card engage-comments';
  commentCard.id = 'comments';
  commentCard.setAttribute('aria-label', '文章评论');

  var commentHead = document.createElement('div');
  commentHead.className = 'engage-comments-head';

  var commentTitle = document.createElement('h2');
  commentTitle.className = 'engage-section-title';
  commentTitle.textContent = '评论（0）';

  commentHead.appendChild(commentTitle);
  commentCard.appendChild(commentHead);

  // Direct comment form.
  var commentForm = document.createElement('form');
  commentForm.className = 'engage-comment-form';
  commentForm.noValidate = true;

  var authorField = document.createElement('div');
  authorField.className = 'engage-field';

  var authorLabel = document.createElement('label');
  authorLabel.className = 'engage-label';
  authorLabel.setAttribute('for', 'engage-comment-author');
  authorLabel.textContent = '昵称（选填，默认「访客」）';

  var authorInput = document.createElement('input');
  authorInput.id = 'engage-comment-author';
  authorInput.name = 'author';
  authorInput.type = 'text';
  authorInput.className = 'engage-input';
  authorInput.maxLength = MAX_AUTHOR_LEN;
  authorInput.placeholder = '访客';
  authorInput.autocomplete = 'nickname';

  authorField.appendChild(authorLabel);
  authorField.appendChild(authorInput);

  var contentField = document.createElement('div');
  contentField.className = 'engage-field';

  var contentLabel = document.createElement('label');
  contentLabel.className = 'engage-label';
  contentLabel.setAttribute('for', 'engage-comment-content');
  contentLabel.textContent = '评论内容（必填）';

  var contentInput = document.createElement('textarea');
  contentInput.id = 'engage-comment-content';
  contentInput.name = 'content';
  contentInput.className = 'engage-textarea';
  contentInput.rows = 3;
  contentInput.maxLength = MAX_CONTENT_LEN;
  contentInput.required = true;
  contentInput.placeholder = '写下你的想法（最多 1000 字）';

  contentField.appendChild(contentLabel);
  contentField.appendChild(contentInput);

  var formMsg = document.createElement('p');
  formMsg.className = 'engage-form-msg';
  formMsg.setAttribute('role', 'status');
  formMsg.setAttribute('aria-live', 'polite');

  var formFoot = document.createElement('div');
  formFoot.className = 'engage-form-foot';

  var formHint = document.createElement('p');
  formHint.className = 'engage-form-hint';
  formHint.textContent = '仅保存在当前浏览器本地，最多 1000 字';

  var submitBtn = document.createElement('button');
  submitBtn.type = 'submit';
  submitBtn.className = 'btn engage-btn engage-submit-btn';
  submitBtn.textContent = '发表评论';

  formFoot.appendChild(formHint);
  formFoot.appendChild(submitBtn);

  commentForm.appendChild(authorField);
  commentForm.appendChild(contentField);
  commentForm.appendChild(formMsg);
  commentForm.appendChild(formFoot);
  commentCard.appendChild(commentForm);

  var commentBodyWrap = document.createElement('div');
  commentBodyWrap.className = 'engage-comments-body';
  commentCard.appendChild(commentBodyWrap);

  var staticComments = [];
  var localComments = loadLocalComments(storageKey);

  function deleteLocalComment(commentId) {
    localComments = localComments.filter(function (entry) {
      return entry && entry.id !== commentId;
    });
    saveLocalComments(storageKey, localComments);
    renderAllComments();
  }

  function renderAllComments() {
    var list = [];
    var i;
    for (i = 0; i < staticComments.length; i += 1) {
      if (staticComments[i]) list.push(staticComments[i]);
    }
    for (i = 0; i < localComments.length; i += 1) {
      if (localComments[i]) list.push(localComments[i]);
    }

    while (commentBodyWrap.firstChild) {
      commentBodyWrap.removeChild(commentBodyWrap.firstChild);
    }
    commentTitle.textContent = '评论（' + list.length + '）';

    if (list.length === 0) {
      var emptyMsg = document.createElement('p');
      emptyMsg.className = 'engage-comments-msg';
      emptyMsg.textContent = '暂无评论，欢迎在下方发表你的第一条评论';
      commentBodyWrap.appendChild(emptyMsg);
      return;
    }

    var ul = document.createElement('ul');
    ul.className = 'engage-comment-list';

    for (i = 0; i < list.length; i += 1) {
      (function (item) {
        var li = document.createElement('li');
        li.className = 'engage-comment-item';
        if (item.id) li.setAttribute('data-comment-id', String(item.id));

        var isLocal = Boolean(item.isLocal);
        li.appendChild(
          createMetaRow(
            item.author || '访客',
            item.date || '',
            isLocal ? '本机' : '',
            isLocal ? 'engage-local-badge' : '',
            isLocal ? function () { deleteLocalComment(item.id); } : null
          )
        );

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
              createMetaRow(reply.author || defaultReplyAuthor, reply.date || '', '作者', 'engage-reply-badge', null)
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
      })(list[i]);
    }

    commentBodyWrap.appendChild(ul);
  }

  commentForm.addEventListener('submit', function (event) {
    event.preventDefault();
    var rawAuthor = authorInput.value.trim();
    var rawContent = contentInput.value.trim();

    if (!rawContent) {
      formMsg.textContent = '请输入评论内容后再发表';
      contentInput.focus();
      return;
    }

    var newComment = {
      id: 'local_' + Date.now() + '_' + Math.random().toString(36).slice(2, 8),
      author: (rawAuthor || '访客').slice(0, MAX_AUTHOR_LEN),
      content: rawContent.slice(0, MAX_CONTENT_LEN),
      date: formatLocalDate(new Date()),
      isLocal: true
    };

    localComments.push(newComment);
    if (!saveLocalComments(storageKey, localComments)) {
      formMsg.textContent = '当前浏览器无法写入本地存储，刷新后评论将不会保留';
    } else {
      formMsg.textContent = '';
    }

    contentInput.value = '';
    renderAllComments();
  });

  insertIntoArticle(commentCard);
  renderAllComments();

  if (slug && typeof fetch === 'function') {
    fetch('/data/comments/' + encodeURIComponent(slug) + '.json', { credentials: 'same-origin' })
      .then(function (resp) {
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        return resp.json();
      })
      .then(function (data) {
        staticComments = (data && Array.isArray(data.comments)) ? data.comments : [];
        renderAllComments();
      })
      .catch(function () {
        staticComments = [];
        renderAllComments();
      });
  }
  document.dispatchEvent(new Event('ontic-engage-ready'));
})();
