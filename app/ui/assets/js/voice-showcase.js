/* LUNA Voice Showcase — slider chọn giọng kiểu "thẻ phóng to thành nền".
   Đọc dữ liệu từ các thẻ .voice-item trong #voiceCatalogGrid và chọn giọng bằng
   chính click handler gốc của thẻ, nên không đụng tới logic voice-studio.js. */
(() => {
  const RAIL_SIZE = 6;
  const FLY_MS = 720;
  const EASE = 'cubic-bezier(.7,0,.2,1)';

  let root, bg, copy, rail, bar, countNow, countAll, prevBtn, nextBtn;
  let items = [];
  let active = 0;
  let busy = false;
  let queued = null;
  let target = 0;
  let selfClick = false;
  let syncScheduled = false;
  let lastSignature = '';

  const grid = () => document.getElementById('voiceCatalogGrid');
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };

  function effectsOn() {
    const body = document.body;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return false;
    if (body.classList.contains('reduced-effects')) return false;
    if (body.dataset.galaxyEffective === 'light') return false;
    return typeof Element.prototype.animate === 'function';
  }

  /* ---------- Art sinh tự động cho từng giọng (không cần ảnh) ---------- */
  function hash(str) { let h = 2166136261; for (const ch of String(str)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
  function rng(seed) { return () => { seed = (seed + 0x6D2B79F5) >>> 0; let t = seed; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
  const artCache = new Map();
  function palette(item) {
    const key = item.id || item.name;
    const base = hash(item.lang || item.locale || item.name) % 360;
    const h1 = (base + (hash(item.name) % 60) - 30 + 360) % 360;
    const h2 = (h1 + 35 + (hash(key) % 55)) % 360;
    return { h1, h2 };
  }
  /* Ảnh trực tuyến theo quốc gia/ngôn ngữ (LUNA.media); không có thì dùng art tự vẽ. */
  const placeKey = item => `lang:${item.locale || item.lang || 'other'}`;
  function photoFor(item) { return window.LUNA?.media?.items(placeKey(item))[0] || null; }
  function background(item) {
    const photo = document.body.classList.contains('lm-no-photos') ? null : photoFor(item);
    if (!photo) return art(item);
    const { h1, h2 } = palette(item);
    return `linear-gradient(160deg, hsl(${h1} 60% 14% / .5), hsl(${h2} 60% 8% / .25)), url("${photo.uri}") center/cover no-repeat, #0a0e1d`;
  }
  function art(item) {
    const key = item.id || item.name;
    if (artCache.has(key)) return artCache.get(key);
    const { h1, h2 } = palette(item);
    const r = rng(hash(key));
    const n = 56; let bars = '';
    for (let i = 0; i < n; i++) {
      const env = Math.pow(Math.sin(Math.PI * (i + 0.5) / n), 0.8);
      const v = Math.max(4, (0.1 + env * (0.22 + r() * 0.68)) * 100);
      bars += `<rect x="${i * 10 + 2}" y="${(50 - v / 2).toFixed(1)}" width="5" height="${v.toFixed(1)}" rx="2.5"/>`;
    }
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${n * 10} 100" preserveAspectRatio="none"><g fill="hsl(${h1} 90% 82%)" fill-opacity=".34">${bars}</g></svg>`;
    const value = [
      `url("data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}") 50% 64% / 120% 42% no-repeat`,
      `radial-gradient(110% 85% at 80% 12%, hsl(${h1} 85% 62% / .62), transparent 62%)`,
      `radial-gradient(85% 80% at 8% 105%, hsl(${h2} 80% 52% / .5), transparent 66%)`,
      `radial-gradient(60% 50% at 55% 55%, hsl(${(h1 + 180) % 360} 70% 40% / .18), transparent 70%)`,
      `linear-gradient(160deg, hsl(${h1} 48% 17%), hsl(${h2} 55% 7%))`
    ].join(',');
    artCache.set(key, value);
    return value;
  }

  /* ---------- Đọc danh sách giọng từ lưới gốc ---------- */
  function readItems() {
    const g = grid(); if (!g) return [];
    return [...g.querySelectorAll('.voice-item')]
      .filter(card => !card.hidden && !card.classList.contains('v273-group-hidden') && !card.classList.contains('v273-rank-filter-hidden'))
      .map(card => {
        const tags = [...card.querySelectorAll('.voice-tags span')].map(s => s.textContent.trim()).filter(Boolean);
        const desc = [...card.children].find(c => c.tagName === 'SMALL' && !c.classList.contains('voice-size-info'));
        return {
          card,
          id: card.dataset.voiceId || '',
          name: (card.dataset.voiceName || card.querySelector('.voice-item-top strong')?.textContent || 'Voice').trim(),
          locale: (card.querySelector('.voice-locale')?.textContent || '').trim(),
          lang: tags[0] || '',
          tags,
          desc: (desc?.textContent || '').trim(),
          size: card.dataset.downloadLabel || '',
          installed: card.classList.contains('is-installed'),
          downloadable: card.classList.contains('is-downloadable'),
          unavailable: card.classList.contains('is-unavailable'),
          featured: card.classList.contains('is-featured'),
          favorite: card.classList.contains('is-favorite'),
          selected: card.classList.contains('selected'),
          modelPresent: card.dataset.modelPresent === '1',
          qualityFail: card.dataset.qualityState === 'FAIL'
        };
      });
  }

  function titleLines(name) {
    let words = name.replace(/[_]+/g, ' ').split(/\s+/).filter(Boolean);
    if (words.length === 1 && words[0].includes('-')) words = words[0].split('-').filter(Boolean);
    words = words.filter(w => !/^[—–-]$/.test(w));
    if (words.length <= 1) return [words[0] || name];
    let best = 1, bestDiff = Infinity;
    for (let i = 1; i < words.length; i++) {
      const a = words.slice(0, i).join(' ').length, b = words.slice(i).join(' ').length;
      const diff = Math.abs(a - b); if (diff < bestDiff) { bestDiff = diff; best = i; }
    }
    return [words.slice(0, best).join(' '), words.slice(best).join(' ')];
  }

  /* ---------- Dựng giao diện ---------- */
  function build() {
    const g = grid(); if (!g || document.getElementById('voiceShowcase')) return Boolean(root);
    root = el('section', 'vsx');
    root.id = 'voiceShowcase'; root.tabIndex = 0; root.hidden = true;
    root.setAttribute('aria-roledescription', 'carousel');
    root.setAttribute('aria-label', 'Chọn giọng nổi bật');
    bg = el('div', 'vsx-bg');
    copy = el('div', 'vsx-copy'); copy.setAttribute('aria-live', 'polite');
    rail = el('div', 'vsx-rail'); rail.setAttribute('role', 'list');
    const nav = el('div', 'vsx-nav');
    prevBtn = el('button', 'vsx-arrow', '‹'); prevBtn.type = 'button'; prevBtn.setAttribute('aria-label', 'Giọng trước');
    nextBtn = el('button', 'vsx-arrow', '›'); nextBtn.type = 'button'; nextBtn.setAttribute('aria-label', 'Giọng tiếp theo');
    const progress = el('div', 'vsx-progress'); bar = el('i'); progress.appendChild(bar);
    const count = el('div', 'vsx-count'); countNow = el('b', '', '01'); countAll = el('small', '', '/ 00'); count.append(countNow, countAll);
    nav.append(prevBtn, nextBtn, progress, count);
    root.append(bg, el('div', 'vsx-shade'), copy, rail, nav, el('small', 'vsx-credit'));

    // Đặt ngay trước thanh phân trang/lưới, bên trong khối catalog (đi cùng khi Voice Store di chuyển khối này)
    const anchor = document.querySelector('.voice-catalog-card .voice-controls') || g;
    anchor.parentNode.insertBefore(root, anchor);

    prevBtn.addEventListener('click', () => step(-1));
    nextBtn.addEventListener('click', () => step(1));
    root.addEventListener('keydown', e => {
      if (e.target.closest('button') && (e.key === 'Enter' || e.key === ' ')) return;
      if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
    });
    return true;
  }

  function paintHero(animateIn) {
    const item = items[active]; if (!item) return;
    bg.style.background = background(item);
    const photo = photoFor(item);
    const credit = root.querySelector('.vsx-credit');
    if (credit) { credit.textContent = photo && !document.body.classList.contains('lm-no-photos') ? `Ảnh: ${window.LUNA.media.credit(photo)}` : ''; credit.title = photo?.landing_url || ''; }
    copy.replaceChildren();
    copy.appendChild(el('span', 'vsx-rule'));
    const kicker = [item.lang, item.locale && item.locale !== item.lang ? item.locale : '', item.size].filter(Boolean).join(' · ');
    copy.appendChild(el('div', 'vsx-kicker', kicker || 'LUNA Voice'));

    const title = el('h2', 'vsx-title');
    const lines = titleLines(item.name);
    const longest = Math.max(...lines.map(l => l.length));
    root.style.setProperty('--vsx-title-size', longest > 16 ? 'clamp(26px,3.8cqi,40px)' : longest > 11 ? 'clamp(30px,4.6cqi,50px)' : '');
    title.title = item.name;
    lines.forEach(line => { const mask = el('span', 'vsx-mask'); mask.appendChild(el('span', '', line)); title.appendChild(mask); });
    copy.appendChild(title);

    copy.appendChild(el('p', 'vsx-desc', item.desc || ''));
    const tags = el('div', 'vsx-tags');
    item.tags.slice(1).filter(t => !/^QUALITY/i.test(t)).slice(0, 4).forEach(t => {
      const s = el('span', /SẴN SÀNG|GIỌNG CỦA TÔI/i.test(t) ? 'ok' : '', t); tags.appendChild(s);
    });
    if (tags.childElementCount) copy.appendChild(tags);
    copy.appendChild(buildActions(item));

    if (animateIn && effectsOn()) {
      const parts = [copy.querySelector('.vsx-rule'), copy.querySelector('.vsx-kicker'), ...copy.querySelectorAll('.vsx-mask>span'), copy.querySelector('.vsx-desc'), copy.querySelector('.vsx-tags'), copy.querySelector('.vsx-actions')].filter(Boolean);
      parts.forEach((p, i) => {
        const inMask = p.parentElement?.classList.contains('vsx-mask');
        p.animate(inMask
          ? [{ transform: 'translateY(105%)' }, { transform: 'none' }]
          : [{ opacity: 0, transform: 'translateY(14px)' }, { opacity: 1, transform: 'none' }],
        { duration: 520, delay: 60 * i, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' });
      });
    }
  }

  function buildActions(item) {
    const wrap = el('div', 'vsx-actions');
    const fav = el('button', `vsx-fav${item.favorite ? ' active' : ''}`, item.favorite ? '♥' : '♡');
    fav.type = 'button'; fav.title = item.favorite ? 'Bỏ khỏi Yêu thích' : 'Thêm vào Yêu thích';
    fav.addEventListener('click', () => item.card.querySelector('.voice-card-favorite')?.click());
    wrap.appendChild(fav);

    const add = (label, cls, fn, disabled) => { const b = el('button', `vsx-btn${cls ? ' ' + cls : ''}`, label); b.type = 'button'; b.disabled = Boolean(disabled); b.addEventListener('click', fn); wrap.appendChild(b); };
    const press = id => { const b = document.getElementById(id); if (b && !b.hidden && !b.disabled) { b.click(); return true; } return false; };
    const run = async (id, after) => {
      if (!(await choose(item))) { window.LUNA?.toast?.('Không chọn được giọng này, hãy thử lại.', 'error'); return; }
      await new Promise(r => requestAnimationFrame(r));
      if (id && !press(id)) window.LUNA?.toast?.('Giọng chưa sẵn sàng cho thao tác này, hãy thử lại sau giây lát.', 'info');
      after?.();
    };

    if (item.installed) {
      add('▶ Nghe thử', 'primary', () => run('voicePreviewButton'));
      add('Dùng giọng', '', () => run('', () => window.LUNA?.navigate?.('voice')));
    } else if (item.downloadable && !item.unavailable) {
      const label = item.modelPresent ? (item.qualityFail ? 'Kiểm định lại' : 'Kiểm định giọng') : '↓ Tải & kiểm định';
      add(label, 'primary', () => run('voiceInstallButton'));
      if (!item.selected) add('Chọn giọng', '', () => run('', () => paintHero(false)));
    } else {
      add('Chưa khả dụng', '', () => {}, true);
    }
    return wrap;
  }

  function railIndices() {
    const out = []; const n = items.length;
    for (let k = 1; k <= Math.min(RAIL_SIZE, n - 1); k++) out.push((active + k) % n);
    return out;
  }

  function paintRail(animateIn) {
    rail.replaceChildren();
    railIndices().forEach((idx, i) => {
      const item = items[idx];
      const card = el('button', 'vsx-card'); card.type = 'button'; card.dataset.idx = String(idx);
      card.setAttribute('role', 'listitem');
      card.setAttribute('aria-label', `Chọn giọng ${item.name}`);
      card.style.background = background(item);
      if (item.locale) card.appendChild(el('span', 'vsx-card-loc', item.locale));
      if (item.installed) card.appendChild(el('span', 'vsx-card-badge', '✓'));
      else if (item.featured) card.appendChild(el('span', 'vsx-card-badge', '★'));
      card.appendChild(el('span', 'vsx-card-rule'));
      card.appendChild(el('span', 'vsx-card-kicker', [item.lang, item.tags.find(t => /^(nam|nữ|male|female)$/i.test(t))].filter(Boolean).join(' · ') || 'Voice'));
      card.appendChild(el('span', 'vsx-card-name', item.name.replace(/[_]+/g, ' ')));
      card.addEventListener('click', () => goTo(idx));
      rail.appendChild(card);
      if (animateIn && effectsOn()) {
        card.animate([{ opacity: 0, transform: 'translateX(40px)' }, { opacity: 1, transform: 'none' }],
          { duration: 480, delay: 70 * i, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards' });
      }
    });
  }

  function paintNav() {
    const n = items.length;
    bar.style.width = n ? `${((active + 1) / n) * 100}%` : '0';
    countNow.textContent = String(active + 1).padStart(2, '0');
    countAll.textContent = `/ ${String(n).padStart(2, '0')}`;
    prevBtn.disabled = nextBtn.disabled = n < 2;
  }

  function paintAll(animate) { paintHero(animate); paintRail(animate); paintNav(); }

  /* ---------- Chọn giọng qua handler gốc ---------- */
  /* Chọn giọng. Danh sách gốc có thể vừa được vẽ lại (lần chạy đầu trên máy sạch làm mới nhiều lần),
     nên luôn tìm lại thẻ theo ID; không thấy thì nhờ Voice Studio chọn theo ID. Trả về Promise<boolean>. */
  async function choose(item) {
    if (!item) return false;
    let card = item.card;
    if (!card?.isConnected && item.id) {
      card = [...document.querySelectorAll('#voiceCatalogGrid .voice-item')].find(c => c.dataset.voiceId === item.id) || null;
      if (card) item.card = card;
    }
    if (card?.isConnected) {
      if (!card.classList.contains('selected')) {
        selfClick = true;
        try { card.click(); } finally { selfClick = false; }
      }
    } else if (!(item.id && await window.LUNA?.voiceSelectById?.(item.id))) {
      return false;
    }
    item.selected = true;
    items.forEach(it => { if (it !== item) it.selected = false; });
    return true;
  }

  /* ---------- Chuyển cảnh ---------- */
  function flyFrom(source, item) {
    const sr = root.getBoundingClientRect(), r = source.getBoundingClientRect();
    const ghost = el('div', 'vsx-ghost');
    ghost.style.background = background(item);
    root.insertBefore(ghost, rail);
    source.style.visibility = 'hidden';
    const radius = getComputedStyle(root).borderTopLeftRadius || '18px';
    const anim = ghost.animate([
      { left: `${r.left - sr.left}px`, top: `${r.top - sr.top}px`, width: `${r.width}px`, height: `${r.height}px`, borderRadius: '14px' },
      { left: '0px', top: '0px', width: `${sr.width}px`, height: `${sr.height}px`, borderRadius: radius }
    ], { duration: FLY_MS, easing: EASE, fill: 'forwards' });
    return anim.finished.catch(() => {}).then(() => ghost);
  }
  function fadeIn(item) {
    const ghost = el('div', 'vsx-ghost');
    Object.assign(ghost.style, { background: background(item), inset: '0', borderRadius: '0', boxShadow: 'none' });
    root.insertBefore(ghost, rail);
    return ghost.animate([{ opacity: 0, transform: 'scale(1.04)' }, { opacity: 1, transform: 'none' }], { duration: 480, easing: 'ease-out', fill: 'forwards' })
      .finished.catch(() => {}).then(() => ghost);
  }

  async function goTo(idx, { select = true } = {}) {
    const n = items.length; if (!n) return;
    idx = ((idx % n) + n) % n;
    if (idx === active) { if (select) { choose(items[idx]); paintHero(false); } return; }
    if (busy) { queued = { idx, select }; target = idx; return; }
    busy = true; target = idx;
    const item = items[idx];
    if (select) choose(item);
    try {
      if (effectsOn()) {
        copy.animate([{ opacity: 1, transform: 'none' }, { opacity: 0, transform: 'translateY(-10px)' }], { duration: 240, easing: 'ease-in', fill: 'forwards' });
        const source = rail.querySelector(`.vsx-card[data-idx="${idx}"]`);
        const ghost = await (source ? flyFrom(source, item) : fadeIn(item));
        active = idx;
        copy.getAnimations().forEach(a => a.cancel());
        paintAll(true);
        ghost.remove();
      } else {
        active = idx;
        paintAll(false);
      }
    } finally {
      busy = false;
      if (queued) { const q = queued; queued = null; goTo(q.idx, q); }
    }
  }
  // Khi đang chạy hiệu ứng, bước tiếp theo tính từ đích đang tới chứ không phải giọng cũ.
  function step(dir) { if (items.length > 1) goTo((busy ? target : active) + dir); }

  /* ---------- Đồng bộ với lưới gốc ---------- */
  function sync() {
    syncScheduled = false;
    if (!root && !build()) return;
    const prevId = items[active]?.id;
    items = readItems();
    root.hidden = items.length === 0;
    if (!items.length) { lastSignature = ''; return; }
    let idx = items.findIndex(i => i.selected);
    if (idx < 0) idx = items.findIndex(i => i.id === prevId);
    if (idx < 0) idx = 0;
    const signature = items.map(i => `${i.id}:${i.favorite ? 1 : 0}${i.installed ? 1 : 0}${i.selected ? 1 : 0}`).join('|');
    if (busy || (signature === lastSignature && idx === active)) return;
    lastSignature = signature;
    active = target = idx;
    paintAll(false);
    requestPhotos();
  }
  let unwatchPhotos = null, photoKeys = '';
  function requestPhotos() {
    const media = window.LUNA?.media; if (!media) return;
    const keys = [...new Set(items.map(placeKey))];
    if (keys.join('|') === photoKeys) return;
    photoKeys = keys.join('|');
    unwatchPhotos?.();
    unwatchPhotos = media.want(keys, () => {
      if (busy || !items.length) return;
      const item = items[active];
      const photo = item && photoFor(item);
      const apply = () => { if (!busy) { paintHero(false); rail.querySelectorAll('.vsx-card').forEach(c => { const it = items[+c.dataset.idx]; if (it) c.style.background = background(it); }); } };
      if (photo) media.preload(photo.uri).then(apply); else apply();
    });
  }
  function scheduleSync() { if (syncScheduled) return; syncScheduled = true; requestAnimationFrame(sync); }

  function onGridClick(e) {
    if (selfClick) return;
    const card = e.target.closest('.voice-item');
    if (!card || e.target.closest('button')) return;
    // Thẻ gốc đã tự chọn giọng ở handler của nó; showcase chỉ chạy hiệu ứng tới giọng đó.
    const idx = items.findIndex(i => i.card === card);
    if (idx >= 0) { items.forEach(i => { i.selected = i.card === card; }); goTo(idx, { select: false }); }
  }

  function init() {
    const g = grid();
    if (!g) return setTimeout(init, 150);
    build();
    new MutationObserver(scheduleSync).observe(g, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
    g.addEventListener('click', onGridClick);
    window.addEventListener('resize', () => { if (!busy && items.length) paintRail(false); }, { passive: true });
    scheduleSync();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
})();
