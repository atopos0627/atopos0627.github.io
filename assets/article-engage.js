// Article engagement module: Giscus comments, WeChat/Alipay tipping modal, and conditional Cloudflare Web Analytics.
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
      '.engage-section-title{margin:0 0 12px;font-size:18px;font-weight:700;color:#24292f}',
      '.engage-comments-empty{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}',
      '.engage-comments-msg{margin:0;color:#4a4e55;font-size:14px}',
      '.engage-modal-overlay{position:fixed;inset:0;z-index:80;background:rgba(20,18,15,.58);display:flex;align-items:center;justify-content:center;padding:16px;box-sizing:border-box}',
      '.engage-modal{background:#fff;border:1px solid #e7e3d8;border-radius:10px;width:100%;max-width:400px;max-height:calc(100vh - 32px);overflow-y:auto;padding:22px 24px;box-sizing:border-box;color:rgba(36,41,47,.9)}',
      '.engage-modal-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:8px}',
      '.engage-modal-title{margin:0;font-size:18px;font-weight:700;color:#24292f}',
      '.engage-modal-close{font:inherit;font-size:14px;padding:3px 10px}',
      '.engage-modal-sub{margin:0 0 16px;font-size:13px;color:#7d786e;line-height:1.6}',
      '.engage-tabs{display:flex;gap:8px;margin-bottom:16px}',
      '.engage-tab{flex:1;font:inherit;font-size:14px;padding:7px 10px;border:1px solid #e7e3d8;border-radius:6px;background:#fbfaf6;color:#4a4e55;cursor:pointer}',
      '.engage-tab[aria-selected="true"]{border-color:#24292f;background:#fff;color:#24292f;font-weight:700}',
      '.engage-qr-wrap{text-align:center;background:#fbfaf6;border:1px solid #e7e3d8;border-radius:8px;padding:16px}',
      '.engage-qr-img{display:block;width:220px;max-width:100%;height:auto;margin:0 auto;border-radius:6px;background:#fff}',
      '.engage-qr-note{margin:10px 0 0;font-size:12px;color:#7d786e;line-height:1.5}'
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
    var activeTab = 'wechat';

    function getQrSpec(kind) {
      if (kind === 'alipay') {
        return {
          label: '支付宝赞赏',
          primary: tippingCfg.alipayQr || '/assets/tip-alipay.png',
          placeholder: tippingCfg.alipayPlaceholder || '/assets/tip-alipay-placeholder.svg'
        };
      }
      return {
        label: '微信赞赏',
        primary: tippingCfg.wechatQr || '/assets/tip-wechat.png',
        placeholder: tippingCfg.wechatPlaceholder || '/assets/tip-wechat-placeholder.svg'
      };
    }

    function renderModalQr(img, note, kind) {
      var spec = getQrSpec(kind);
      img.dataset.fallbackApplied = '0';
      img.alt = spec.label + '二维码';
      note.textContent = '使用' + (kind === 'alipay' ? '支付宝' : '微信') + '扫一扫，感谢支持';
      img.onerror = function () {
        if (img.dataset.fallbackApplied === '1') return;
        img.dataset.fallbackApplied = '1';
        img.src = spec.placeholder;
        note.textContent = '当前展示占位图，放置 ' + spec.primary + ' 后即刻生效';
      };
      img.src = spec.primary;
    }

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

      var tabs = document.createElement('div');
      tabs.className = 'engage-tabs';
      tabs.setAttribute('role', 'tablist');

      var wechatTab = document.createElement('button');
      wechatTab.type = 'button';
      wechatTab.className = 'engage-tab';
      wechatTab.setAttribute('role', 'tab');
      wechatTab.textContent = '微信赞赏';

      var alipayTab = document.createElement('button');
      alipayTab.type = 'button';
      alipayTab.className = 'engage-tab';
      alipayTab.setAttribute('role', 'tab');
      alipayTab.textContent = '支付宝赞赏';

      tabs.appendChild(wechatTab);
      tabs.appendChild(alipayTab);

      var qrWrap = document.createElement('div');
      qrWrap.className = 'engage-qr-wrap';
      qrWrap.setAttribute('role', 'tabpanel');

      var qrImg = document.createElement('img');
      qrImg.className = 'engage-qr-img';
      qrImg.width = 220;
      qrImg.height = 220;

      var qrNote = document.createElement('p');
      qrNote.className = 'engage-qr-note';

      qrWrap.appendChild(qrImg);
      qrWrap.appendChild(qrNote);

      function selectTab(kind) {
        activeTab = kind;
        wechatTab.setAttribute('aria-selected', kind === 'wechat' ? 'true' : 'false');
        alipayTab.setAttribute('aria-selected', kind === 'alipay' ? 'true' : 'false');
        renderModalQr(qrImg, qrNote, kind);
      }

      wechatTab.addEventListener('click', function () { selectTab('wechat'); });
      alipayTab.addEventListener('click', function () { selectTab('alipay'); });

      modal.appendChild(head);
      modal.appendChild(sub);
      modal.appendChild(tabs);
      modal.appendChild(qrWrap);
      modalOverlay.appendChild(modal);

      modalOverlay.addEventListener('click', function (event) {
        if (event.target === modalOverlay) closeTipModal();
      });

      document.body.appendChild(modalOverlay);
      document.addEventListener('keydown', onModalKeyDown);
      selectTab(activeTab);
      closeBtn.focus();
    }

    tipBtn.addEventListener('click', openTipModal);
  }

  // 4. Giscus comments section with graceful degradation.
  var giscusCfg = cfg.giscus || {};
  var repo = typeof giscusCfg.repo === 'string' ? giscusCfg.repo.trim() : '';
  var repoId = typeof giscusCfg.repoId === 'string' ? giscusCfg.repoId.trim() : '';
  var categoryId = typeof giscusCfg.categoryId === 'string' ? giscusCfg.categoryId.trim() : '';

  var commentCard = document.createElement('section');
  commentCard.className = 'card engage-card engage-comments';
  commentCard.id = 'comments';
  commentCard.setAttribute('aria-label', '文章评论');

  var commentTitle = document.createElement('h2');
  commentTitle.className = 'engage-section-title';
  commentTitle.textContent = '文章评论';
  commentCard.appendChild(commentTitle);

  if (repo && repoId && categoryId) {
    var giscusContainer = document.createElement('div');
    giscusContainer.className = 'giscus';
    commentCard.appendChild(giscusContainer);

    var giscusScript = document.createElement('script');
    giscusScript.src = 'https://giscus.app/client.js';
    giscusScript.setAttribute('data-repo', repo);
    giscusScript.setAttribute('data-repo-id', repoId);
    giscusScript.setAttribute('data-category', giscusCfg.category || 'Announcements');
    giscusScript.setAttribute('data-category-id', categoryId);
    giscusScript.setAttribute('data-mapping', giscusCfg.mapping || 'pathname');
    giscusScript.setAttribute('data-strict', '0');
    giscusScript.setAttribute('data-reactions-enabled', '1');
    giscusScript.setAttribute('data-emit-metadata', '0');
    giscusScript.setAttribute('data-input-position', 'top');
    giscusScript.setAttribute('data-theme', giscusCfg.theme || 'light');
    giscusScript.setAttribute('data-lang', giscusCfg.lang || 'zh-CN');
    giscusScript.setAttribute('crossorigin', 'anonymous');
    giscusScript.async = true;
    commentCard.appendChild(giscusScript);
  } else {
    var emptyWrap = document.createElement('div');
    emptyWrap.className = 'engage-comments-empty';

    var emptyMsg = document.createElement('p');
    emptyMsg.className = 'engage-comments-msg';
    emptyMsg.textContent = '评论区即将开放，欢迎通过 GitHub Discussions 交流';

    var discussionsUrl = repo && /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo)
      ? 'https://github.com/' + repo + '/discussions'
      : 'https://github.com/atopos0627/atopos0627.github.io/discussions';

    var discussionsLink = document.createElement('a');
    discussionsLink.className = 'btn engage-btn engage-discussions-link';
    discussionsLink.href = discussionsUrl;
    discussionsLink.target = '_blank';
    discussionsLink.rel = 'noopener noreferrer';
    discussionsLink.textContent = '前往 GitHub Discussions →';

    emptyWrap.appendChild(emptyMsg);
    emptyWrap.appendChild(discussionsLink);
    commentCard.appendChild(emptyWrap);
  }

  insertIntoArticle(commentCard);
})();
