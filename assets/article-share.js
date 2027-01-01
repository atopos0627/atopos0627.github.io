// Article poster controls for both modern articles and archived Hexo posts.
(function () {
  const article = document.querySelector('.article, article.post');
  const body = article?.querySelector('.body, [itemprop="articleBody"]');
  if (!body || article.hasAttribute('data-share-ready')) return;
  article.setAttribute('data-share-ready', '');
  const base = new URL('.', document.currentScript.src);
  const stylesheet = document.createElement('link');
  stylesheet.rel = 'stylesheet';
  stylesheet.href = '/assets/article-poster.css';
  document.head.append(stylesheet);

  function button(label, handler) {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = 'engage-btn editorial-button';
    el.textContent = label;
    el.addEventListener('click', handler);
    return el;
  }

  let dependencies;
  function load(src) {
    return new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = src;
      el.onload = resolve;
      el.onerror = () => { el.remove(); reject(new Error('Script unavailable')); };
      document.head.append(el);
    });
  }
  function prepare() {
    return dependencies ||= Promise.all([
      window.qrcode || load('/assets/vendor/qrcode-generator-1.4.4.js'),
      window.onticArticlePoster || load(new URL('article-poster.js', base))
    ]).catch(error => {
      dependencies = null;
      throw error;
    });
  }
  // Keep both dependencies in memory so an open article can share while offline.
  prepare().catch(() => {});
  async function open(trigger, quote) {
    trigger.disabled = true;
    try {
      await prepare();
      window.onticArticlePoster(article, body, quote, trigger);
    } catch {
      status.textContent = '海报加载失败，请再点一次生成海报。';
    } finally {
      trigger.disabled = false;
    }
  }
  const share = button('生成海报', () => open(share, ''));
  const status = document.createElement('span');
  status.setAttribute('role', 'status');
  function place() {
    const bar = document.querySelector('.engage-actions-group, .engage-tip-card');
    if (bar) bar.append(share, status);
    else body.before(share, status);
  }
  place();
  document.addEventListener('DOMContentLoaded', place, { once: true });
  document.addEventListener('ontic-engage-ready', place, { once: true });

  if (document.querySelector('.engage-actions-group') && !article.hasAttribute('data-article-image-share')) return;
  let quote = '';
  const selection = button('划线分享', () => { if (quote) open(selection, quote); });
  selection.classList.add('editorial-selection');
  selection.hidden = true;
  document.body.append(selection);
  selection.addEventListener('pointerdown', event => event.preventDefault());
  function update() {
    const sel = window.getSelection();
    const range = sel.rangeCount && sel.getRangeAt(0);
    quote = range && body.contains(range.commonAncestorContainer) ? sel.toString().trim() : '';
    selection.hidden = !quote || Boolean(document.querySelector('.editorial-dialog[open]'));
    if (selection.hidden) return;
    const rect = range.getBoundingClientRect();
    selection.style.left = Math.max(8, Math.min(innerWidth - selection.offsetWidth - 8, rect.left)) + 'px';
    selection.style.top = Math.max(8, Math.min(innerHeight - selection.offsetHeight - 8, rect.bottom + 6)) + 'px';
  }
  document.addEventListener('selectionchange', update);
  window.addEventListener('scroll', update, { passive: true });
})();
