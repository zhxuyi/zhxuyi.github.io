(() => {
  'use strict';
  const $ = (s, root = document) => root.querySelector(s);
  const all = (s, root = document) => Array.from(root.querySelectorAll(s));
  const lower = s => String(s || '').normalize('NFKC').toLocaleLowerCase();
  const words = s => lower(s).trim().split(/\s+/).filter(Boolean);
  const match = (text, query) => words(query).every(w => lower(text).includes(w));
  // Open outbound links and links in article content in a separate tab.
  // Keep site navigation, filters and same-page anchors in the current tab.
  all('a[href]').forEach(link => {
    const href = link.getAttribute('href').trim();
    if (!href || href.startsWith('#') || link.hasAttribute('download')) return;
    let url;
    try { url = new URL(href, document.baseURI); } catch { return; }
    if (!['http:', 'https:'].includes(url.protocol)) return;
    const samePage = url.origin === location.origin && url.pathname === location.pathname && url.search === location.search;
    if (samePage) return;
    if (url.origin !== location.origin || link.closest('.post-content, .paper-meta')) {
      link.target = '_blank';
      link.relList.add('noopener', 'noreferrer');
    }
  });
  const content = $('.post-content');
  const toc = $('.research-toc');
  if (content && toc) {
    const headings = all('h2,h3,h4,h5,h6', content);
    const list = $('ol', toc);
    headings.forEach((h, i) => {
      if (!h.id) {
        let id = 'note-heading-' + (i + 1);
        while (document.getElementById(id)) id += '-';
        h.id = id;
      }
      const li = document.createElement('li');
      li.className = 'toc-' + h.tagName.toLowerCase();
      const a = document.createElement('a');
      a.href = '#' + encodeURIComponent(h.id);
      a.textContent = h.textContent;
      li.append(a); list.append(li);
    });
    toc.hidden = headings.length === 0;
  }
  if (content && typeof HTMLDialogElement !== 'undefined') {
    const dialog = document.createElement('dialog');
    dialog.className = 'image-dialog';
    dialog.setAttribute('aria-label', '图片放大预览');
    const close = document.createElement('button');
    close.type = 'button'; close.textContent = '关闭 (Esc)';
    const large = document.createElement('img');
    const caption = document.createElement('p');
    dialog.append(close, large, caption);
    document.body.append(dialog);
    let opener;
    const open = img => {
      opener = img;
      large.src = img.currentSrc || img.src;
      large.alt = img.alt; caption.textContent = img.alt;
      if (!dialog.open) dialog.showModal();
      close.focus();
    };
    close.addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', e => { if(e.target === dialog) dialog.close(); });
    dialog.addEventListener('close', () => { large.removeAttribute('src'); if(opener) opener.focus(); });
    all('img', content).filter(img => !img.closest('a')).forEach(img => {
      img.classList.add('zoom-image'); img.tabIndex = 0;
      img.setAttribute('role','button'); img.setAttribute('aria-label','放大图片：' + (img.alt || '图片'));
      img.addEventListener('click', () => open(img));
      img.addEventListener('keydown', e => { if(e.key === 'Enter' || e.key === ' ') {e.preventDefault();open(img);} });
    });
  }
  const list = $('#paper-list');
  if (list) {
    const query = $('#paper-query'), tag = $('#paper-tag'), status = $('#paper-status');
    const initialTag = new URLSearchParams(location.search).get('tag');
    if (initialTag && !Array.from(tag.options).some(o => o.value === initialTag)) {
      const option = new Option(initialTag, initialTag); tag.add(option);
    }
    if (initialTag) tag.value = initialTag;
    const filter = () => {
      let count = 0;
      all('.library-item', list).forEach(item => {
        const tags = JSON.parse(item.dataset.tags || '[]');
        item.hidden = !(match(item.textContent + ' ' + tags.join(' '), query.value) &&
          (!tag.value || tags.includes(tag.value)) && (!status.value || item.dataset.status === status.value));
        if (!item.hidden) count++;
      });
      $('#paper-count').textContent = count ? '共 ' + count + ' 篇论文笔记' : '没有符合条件的论文笔记';
    };
    query.addEventListener('input', filter);
    tag.addEventListener('change', filter); status.addEventListener('change', filter);
    filter();
  }
  const app = $('#search-app');
  if (app) {
    const input = $('#search-query'), msg = $('#search-message'), results = $('#search-results');
    msg.textContent = '正在加载文章索引…';
    fetch(app.dataset.index).then(r => { if (!r.ok) throw Error('index'); return r.json(); }).then(index => {
      const render = () => {
        results.replaceChildren();
        const q = input.value.trim();
        if (!q) {msg.textContent = '请输入关键词搜索全部已发布文章。';return;}
        const found = index.filter(p => match([p.title,p.authors,p.venue,(p.tags||[]).join(' '),p.content].join(' '),q));
        msg.textContent = '找到 ' + found.length + ' 篇文章';
        found.forEach(p => {
          const article = document.createElement('article'); article.className='library-item';
          const h = document.createElement('h2'), a = document.createElement('a');
          a.href=p.url; a.textContent=p.title; h.append(a);
          const meta = document.createElement('p'); meta.textContent=p.date;
          const excerpt = document.createElement('p');
          const body = p.content || '', pos = lower(body).indexOf(words(q)[0]);
          const start = Math.max(0,pos-45);
          excerpt.textContent=(start?'…':'')+body.slice(start,start+180)+(body.length>start+180?'…':'');
          article.append(h,meta,excerpt);results.append(article);
        });
      };
      input.addEventListener('input',render); render();
    }).catch(() => {msg.textContent='文章索引加载失败，请刷新页面后重试。';});
  }
})();
