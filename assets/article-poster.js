// Two device pixels per editorial layout unit. Reserve the footer before fitting text.
(function () {
  const serif = '"Songti SC","Noto Serif CJK SC","Times New Roman",serif';
  const sans = '"PingFang SC","Microsoft YaHei",system-ui,sans-serif';

  function lines(ctx, text, width, limit) {
    const result = [];
    let line = '';
    const tokens = text.trim().replace(/\s+/gu, ' ').match(/[\p{Script=Latin}\d’'-]+|./gu) || [];
    for (const token of tokens) {
      if (line && ctx.measureText(line + token).width > width) {
        result.push(line.trimEnd());
        line = '';
      }
      if (result.length >= limit) break;
      for (const char of token) {
        if (!line && char === ' ') continue;
        if (ctx.measureText(line + char).width > width) {
          result.push(line);
          line = '';
          if (result.length >= limit) break;
        }
        line += char;
      }
      if (result.length >= limit) break;
    }
    if (result.length < limit) {
      if (line) result.push(line.trimEnd());
    } else {
      const tail = Array.from(result.pop());
      while (tail.length && ctx.measureText(tail.join('') + '…').width > width) tail.pop();
      result.push(tail.join('') + '…');
    }
    return result;
  }

  window.onticArticlePoster = function (article, body, quote, trigger) {
    const title = article.querySelector('h1, [itemprop="headline"]')?.textContent.trim() || document.title;
    const summary = quote || document.querySelector('meta[name="description"]')?.content || body.querySelector('p')?.textContent || '';
    const dateNode = article.querySelector('time, .date, [itemprop="datePublished"]');
    const date = (dateNode?.dateTime || dateNode?.content || dateNode?.textContent || '').match(/\d{4}-\d{2}-\d{2}/)?.[0];
    const text = body.innerText;
    const locked = body.querySelector('#pwd-gate')?.checkVisibility();
    const minutes = Math.max(1, Math.round((text.match(/\p{Script=Han}/gu) || []).length / 400 + (text.match(/[a-z0-9]+/gi) || []).length / 220));
    const tag = article.dataset.tags || [...article.querySelectorAll('.date a[href*="/tags/"], .article-tag a, [rel="tag"]')].map(el => el.textContent.trim()).join(' · ') || article.dataset.category;
    const url = new URL(document.querySelector('link[rel="canonical"]')?.href || location.href);
    for (const key of [...url.searchParams.keys()]) {
      if (/^(utm_.*|fbclid|gclid|from|isappinstalled|mc_[ce]id)$/i.test(key)) url.searchParams.delete(key);
    }
    url.hash = '';
    const qr = window.qrcode(0, 'M');
    qr.addData(url.href);
    qr.make();
    const dialog = document.createElement('dialog');
    dialog.className = 'editorial-dialog';
    dialog.setAttribute('aria-label', '文章分享海报');
    const canvas = document.createElement('canvas');
    canvas.width = 1080;
    canvas.height = 1620;
    canvas.setAttribute('aria-label', title + ' · 分享海报');
    const ctx = canvas.getContext('2d');
    let dark = document.documentElement.dataset.theme === 'dark';
    function draw() {
      const ink = dark ? '#f8fafc' : '#0f172a';
      const muted = dark ? '#bdc6d2' : '#475569';
      const line = dark ? '#48505b' : '#d6dce3';
      ctx.setTransform(2, 0, 0, 2, 0, 0);
      function rect(x, y, w, h, color) {
        ctx.fillStyle = color;
        ctx.fillRect(x, y, w, h);
      }
      function type(value, x, y, font, color) {
        ctx.font = font;
        ctx.fillStyle = color;
        ctx.fillText(value, x, y);
      }
      rect(0, 0, 540, 810, dark ? '#141517' : '#f8fafc');
      rect(18, 18, 504, 774, line);
      rect(19, 19, 502, 772, dark ? '#202328' : '#ffffff');
      rect(44, 42, 27, 3, ink);
      type('ontic.top · max-KindAI', 44, 76, '18px ' + serif, ink);
      rect(44, 96, 452, 1, line);
      type([date, locked ? '' : '约 ' + minutes + ' 分钟读完'].filter(Boolean).join('    /    '), 44, 135, '14px ' + sans, muted);
      let size = 42;
      let titleLines;
      do {
        ctx.font = '600 ' + size + 'px ' + serif;
        titleLines = lines(ctx, title, 452, 5);
        if (!titleLines.at(-1)?.endsWith('…') || size <= 30) break;
        size -= 2;
      } while (true);
      let y = 206;
      for (const row of titleLines) {
        type(row, 44, y, ctx.font, ink);
        y += size * 1.38;
      }
      y += 18;
      ctx.font = '19px ' + serif;
      const excerpt = lines(ctx, summary, 430, Math.max(1, Math.floor((584 - y) / 31) + 1));
      if (excerpt.length) rect(44, y - 17, 2, 22 + 31 * (excerpt.length - 1), line);
      for (const row of excerpt) {
        type(row, 60, y, ctx.font, muted);
        y += 31;
      }
      ctx.font = '14px ' + sans;
      if (tag) type(lines(ctx, tag, 450, 1)[0], 44, 622, ctx.font, muted);
      rect(44, 645, 452, 1, line);
      type('扫码阅读全文', 44, 707, '600 22px ' + serif, ink);
      type(url.host, 44, 737, '16px ' + sans, muted);
      ctx.resetTransform();
      const count = qr.getModuleCount();
      const step = Math.max(1, Math.floor(226 / (count + 8)));
      const edge = (count + 8) * step;
      const x = 992 - edge, top = 1422 - Math.floor(edge / 2);
      rect(x, top, edge, edge, '#ffffff');
      for (let r = 0; r < count; r++) for (let c = 0; c < count; c++) {
        if (qr.isDark(r, c)) rect(x + (c + 4) * step, top + (r + 4) * step, step, step, '#0f172a');
      }
    }
    const actions = document.createElement('div');
    actions.className = 'editorial-actions';
    const status = document.createElement('output');
    status.setAttribute('role', 'status');
    function action(label, handler) {
      const el = document.createElement('button');
      el.type = 'button';
      el.textContent = label;
      el.addEventListener('click', handler);
      actions.append(el);
      return el;
    }
    action('下载高清海报 (PNG)', () => canvas.toBlob(blob => {
      if (!blob) { status.textContent = '下载失败，请重试'; return; }
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      const slug = decodeURIComponent(url.pathname.split('/').filter(Boolean).pop() || 'article').replace(/[^\p{L}\p{N}_-]/gu, '-');
      a.download = 'ontic-' + slug + '-poster.png';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }, 'image/png'));
    const toggle = action('切换浅色/深色版式', () => {
      dark = !dark;
      toggle.setAttribute('aria-pressed', String(dark));
      draw();
    });
    toggle.setAttribute('aria-pressed', String(dark));
    action('复制文章链接', async () => {
      try {
        await navigator.clipboard.writeText(url.href);
        status.textContent = '文章链接已复制';
        setTimeout(() => { status.textContent = ''; }, 2400);
      } catch { status.textContent = url.href; }
    });
    const close = action('关闭', () => dialog.close());
    dialog.append(canvas, actions, status);
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const bounds = dialog.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
    });
    dialog.addEventListener('close', () => { dialog.remove(); trigger.focus(); });
    draw();
    document.body.append(dialog);
    dialog.showModal();
    close.focus();
  };
})();
