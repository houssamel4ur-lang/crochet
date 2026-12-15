/* CozyLoops favorites: heart button per article, saved in this browser only. */
(() => {
  'use strict';
  const KEY = 'cozyloops:favorites:v1';

  function read() {
    try {
      const data = JSON.parse(localStorage.getItem(KEY) || '[]');
      return Array.isArray(data) ? data.filter(x => x && typeof x.slug === 'string') : [];
    } catch { return []; }
  }
  function write(list) {
    try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* private mode */ }
  }
  const isFav = slug => read().some(x => x.slug === slug);

  const style = document.createElement('style');
  style.textContent = `
    .fav-btn{position:absolute;top:10px;right:10px;z-index:5;width:44px;height:44px;border-radius:50%;
      border:1px solid #e5e7df;background:rgba(255,255,255,.94);color:#8a4b5e;font-size:21px;line-height:1;
      display:grid;place-items:center;cursor:pointer;box-shadow:0 2px 10px #29342d22}
    .fav-btn:hover,.fav-btn:focus-visible{color:#c21847;outline:3px solid #bd946e;outline-offset:2px}
    .fav-btn[aria-pressed="true"]{color:#c21847}
    .fav-btn--inline{position:static;width:auto;height:44px;border-radius:25px;padding:8px 16px;
      font:600 14px/1.4 system-ui,sans-serif;color:#4f694c;box-shadow:none}
    .fav-btn--inline[aria-pressed="true"]{color:#c21847;border-color:#c21847}
    .card{position:relative}
    .fav-nav{position:relative;display:inline-flex;align-items:center;justify-content:center;flex:none;
      width:44px;height:44px;border:1px solid var(--line,#e5e7df);border-radius:999px;background:#fff;
      color:#8a4b5e;font-size:20px;text-decoration:none}
    .fav-nav:hover,.fav-nav:focus-visible{color:#c21847;outline:3px solid #bd946e;outline-offset:2px}
    .fav-count{position:absolute;top:-5px;right:-5px;min-width:19px;height:19px;padding:0 4px;border-radius:999px;
      background:#c21847;color:#fff;font:700 11px/19px system-ui,sans-serif;text-align:center}
    .fav-count[hidden]{display:none}
    @media print{.fav-btn,.fav-nav{display:none!important}}`;
  document.head.appendChild(style);

  function updateNavCount() {
    const badge = document.querySelector('.fav-count');
    if (!badge) return;
    const n = read().length;
    badge.textContent = String(n);
    badge.hidden = n === 0;
  }

  function addNavLink() {
    const nav = document.querySelector('header > nav.nav, header nav');
    if (!nav || nav.querySelector('.fav-nav')) return;
    const link = document.createElement('a');
    link.className = 'fav-nav';
    link.href = '/favorites/';
    link.setAttribute('aria-label', 'Your favorite articles');
    link.title = 'Favorites';
    link.innerHTML = '<span aria-hidden="true">♥</span><span class="fav-count" hidden>0</span>';
    const search = nav.querySelector('.nav-search-trigger');
    if (search) search.before(link); else nav.appendChild(link);
    updateNavCount();
  }

  function paint(btn, slug) {
    const fav = isFav(slug);
    btn.setAttribute('aria-pressed', String(fav));
    const label = btn.dataset.favTitle || 'this article';
    btn.setAttribute('aria-label', (fav ? 'Remove from favorites: ' : 'Save to favorites: ') + label);
    btn.title = fav ? 'Saved to favorites' : 'Save to favorites';
    const heart = btn.querySelector('.fav-heart');
    if (heart) heart.textContent = fav ? '♥' : '♡';
    if (btn.classList.contains('fav-btn--inline')) {
      const text = btn.querySelector('.fav-text');
      if (text) text.textContent = fav ? 'Saved to favorites' : 'Save to favorites';
    }
  }

  function toggle(item) {
    const list = read();
    const i = list.findIndex(x => x.slug === item.slug);
    if (i >= 0) list.splice(i, 1); else list.unshift(item);
    write(list);
    document.querySelectorAll('.fav-btn[data-fav-slug]').forEach(btn => {
      if (btn.dataset.favSlug === item.slug) paint(btn, item.slug);
    });
    updateNavCount();
    document.dispatchEvent(new CustomEvent('cozyloops:favorites-changed'));
  }

  function makeButton(item, inline) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'fav-btn' + (inline ? ' fav-btn--inline' : '');
    btn.dataset.favSlug = item.slug;
    btn.dataset.favTitle = item.title || item.slug;
    btn.innerHTML = '<span class="fav-heart" aria-hidden="true">♡</span>' +
      (inline ? '<span class="fav-text">Save to favorites</span>' : '');
    btn.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      toggle(item);
    });
    paint(btn, item.slug);
    return btn;
  }

  function slugFromHref(href) {
    try {
      const url = new URL(href, location.href);
      const match = url.pathname.match(/\/posts\/([a-z0-9]+(?:-[a-z0-9]+)*)\/?$/);
      if (match) return match[1];
      if (url.hash.startsWith('#post/')) return decodeURIComponent(url.hash.slice(6));
    } catch { /* ignore */ }
    return null;
  }

  function decorateCards(root = document) {
    root.querySelectorAll('article.card').forEach(card => {
      if (card.querySelector(':scope > .fav-btn')) return;
      const link = card.querySelector('a[data-post-slug], a[href*="/posts/"]');
      if (!link) return;
      const slug = link.dataset.postSlug || slugFromHref(link.getAttribute('href'));
      if (!slug) return;
      const title = (card.querySelector('h3')?.textContent || slug).trim();
      const img = card.querySelector('img');
      const tag = card.querySelector('.tag');
      card.appendChild(makeButton({
        slug, title,
        url: '/posts/' + slug + '/',
        image: img ? img.currentSrc || img.src : '',
        category: tag ? tag.textContent.trim() : ''
      }, false));
    });
  }

  function decorateArticle() {
    const match = location.pathname.match(/\/posts\/([a-z0-9]+(?:-[a-z0-9]+)*)\/?$/);
    const hashSlug = location.hash.startsWith('#post/') ? decodeURIComponent(location.hash.slice(6)) : null;
    const slug = match ? match[1] : hashSlug;
    if (!slug) return;
    const article = document.querySelector('article.article, main article, #app article');
    if (!article || article.querySelector('.fav-btn--inline')) return;
    const title = (article.querySelector('h1')?.textContent || document.title).trim();
    const img = article.querySelector('img.article-cover, figure img, img');
    const tag = article.querySelector('.tag');
    const btn = makeButton({
      slug, title,
      url: '/posts/' + slug + '/',
      image: img ? img.currentSrc || img.src : '',
      category: tag ? tag.textContent.trim() : ''
    }, true);
    const share = article.querySelector('.article-share');
    if (share) share.appendChild(btn);
    else {
      const h1 = article.querySelector('h1');
      if (h1) h1.after(btn);
    }
  }

  function renderFavoritesPage() {
    const grid = document.getElementById('favoritesGrid');
    if (!grid) return;
    const list = read();
    const empty = document.getElementById('favoritesEmpty');
    if (empty) empty.hidden = list.length > 0;
    grid.replaceChildren(...list.map(item => {
      const card = document.createElement('article');
      card.className = 'card';
      const media = document.createElement('a');
      media.className = 'card-media';
      media.href = item.url || ('/posts/' + item.slug + '/');
      if (item.image) {
        const img = document.createElement('img');
        img.loading = 'lazy'; img.src = item.image; img.alt = item.title || item.slug;
        img.width = 640; img.height = 400;
        media.appendChild(img);
      }
      const body = document.createElement('div');
      body.className = 'card-body';
      if (item.category) {
        const tag = document.createElement('span');
        tag.className = 'tag'; tag.textContent = item.category;
        body.appendChild(tag);
      }
      const h3 = document.createElement('h3');
      const titleLink = document.createElement('a');
      titleLink.href = media.href;
      titleLink.textContent = item.title || item.slug;
      h3.appendChild(titleLink);
      body.appendChild(h3);
      card.append(media, body, makeButton(item, false));
      return card;
    }));
  }

  function init() {
    addNavLink();
    decorateCards();
    decorateArticle();
    renderFavoritesPage();
  }

  document.addEventListener('cozyloops:favorites-changed', renderFavoritesPage);
  window.addEventListener('storage', event => {
    if (event.key === KEY) { updateNavCount(); renderFavoritesPage(); init(); }
  });
  window.addEventListener('hashchange', () => setTimeout(init, 0));

  // Homepage cards are rendered by JavaScript after load / filtering.
  let queued = false;
  const observer = new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; decorateCards(); decorateArticle(); addNavLink(); });
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
