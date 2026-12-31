/* LUNA Coverflow — "Giọng của bạn" trên Trang chủ: băng chuyền thẻ kính 3D.
   Bấm thẻ bên để đưa vào giữa; "Dùng giọng" chọn giọng rồi mở Tạo audio. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const MAX = 14, SPAN = 3;
  let voices = [], active = 0, root, stage, nameEl, favBtn, dots, unwatch = null, loadedAt = 0;

  function build() {
    const hero = $('lmHero'); if (!hero || $('lmCoverflow')) return !!$('lmCoverflow');
    root = el('section', 'lm-cf'); root.id = 'lmCoverflow';
    root.setAttribute('aria-roledescription', 'carousel'); root.setAttribute('aria-label', 'Giọng của bạn');
    const head = el('div', 'lm-cf-head');
    head.append(el('span', 'lm-cf-label', 'GIỌNG CỦA BẠN'));
    const more = el('button', 'lm-cf-more', 'Xem tất cả →'); more.type = 'button';
    more.addEventListener('click', () => go('voice-store')); head.append(more);
    stage = el('div', 'lm-cf-stage'); stage.tabIndex = 0;
    const pill = el('div', 'lm-cf-pill');
    const prev = el('button', 'lm-cf-arrow', '‹'); prev.type = 'button'; prev.setAttribute('aria-label', 'Giọng trước');
    const next = el('button', 'lm-cf-arrow', '›'); next.type = 'button'; next.setAttribute('aria-label', 'Giọng tiếp theo');
    nameEl = el('span', 'lm-cf-name', '—');
    favBtn = el('button', 'lm-cf-fav', '♡'); favBtn.type = 'button'; favBtn.setAttribute('aria-label', 'Yêu thích');
    pill.append(prev, nameEl, favBtn, next);
    dots = el('div', 'lm-cf-dots');
    root.append(head, stage, pill, dots);
    hero.classList.add('has-cf');
    hero.appendChild(root);
    skeleton();
    prev.addEventListener('click', () => step(-1));
    next.addEventListener('click', () => step(1));
    favBtn.addEventListener('click', toggleFav);
    stage.addEventListener('keydown', e => {
      if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
      else if (e.key === 'Enter' && e.target === stage) { e.preventDefault(); use(voices[active]); }
    });
    let x0 = null;
    stage.addEventListener('pointerdown', e => { x0 = e.clientX; });
    stage.addEventListener('pointerup', e => { if (x0 != null && Math.abs(e.clientX - x0) > 40) step(e.clientX < x0 ? 1 : -1); x0 = null; });
    return true;
  }

  function skeleton() {
    stage.replaceChildren();
    for (let i = -2; i <= 2; i++) {
      const s = el('span', 'lm-cf-card lm-cf-skel'); s.style.setProperty('--d', i); s.style.setProperty('--a', Math.abs(i)); s.style.zIndex = String(100 - Math.abs(i));
      stage.appendChild(s);
    }
    nameEl.textContent = 'Đang tải giọng…';
  }

  function go(view) { L.navigate?.(view); L.call?.('workspace_save_last_view', view).catch(() => {}); }

  function photo(v, i) {
    const user = L.scenes?.appearance?.gallery_in_ui !== false ? (L.media?.items('home') || []).filter(x => x.user) : [];
    if (user.length >= 3) return user[i % user.length].uri; // ít ảnh thì dùng ảnh quốc gia cho đa dạng
    return (L.media?.items(`lang:${v.locale || v.language || 'other'}`) || [])[0]?.uri || '';
  }

  function render() {
    if (!stage) return;
    stage.replaceChildren(); dots.replaceChildren();
    if (!voices.length) {
      const empty = el('button', 'lm-cf-empty'); empty.type = 'button';
      empty.innerHTML = '<strong>Chưa có giọng nào</strong><span>Mở Kho giọng để tải giọng đầu tiên</span>';
      empty.addEventListener('click', () => go('voice-store'));
      stage.appendChild(empty); nameEl.textContent = '—'; favBtn.hidden = true; return;
    }
    favBtn.hidden = false;
    voices.forEach((v, i) => {
      const card = el('button', 'lm-cf-card'); card.type = 'button'; card.dataset.i = i;
      const media = el('span', 'lm-cf-media'); media.setAttribute('aria-hidden', 'true');
      const uri = photo(v, i); if (uri) media.style.backgroundImage = `url("${uri}")`;
      const copy = el('span', 'lm-cf-copy');
      copy.append(el('small', '', [v.locale || v.language, v.gender].filter(Boolean).join(' · ') || 'Voice'), el('strong', '', v.name), el('span', 'lm-cf-cta', 'Dùng giọng'));
      card.append(media, copy);
      card.addEventListener('click', () => { if (i === active) use(v); else { active = i; layout(); } });
      stage.appendChild(card);
      const d = el('button', 'lm-cf-dot'); d.type = 'button'; d.tabIndex = -1; d.setAttribute('aria-label', v.name);
      d.addEventListener('click', () => { active = i; layout(); }); dots.appendChild(d);
    });
    layout();
  }

  function layout() {
    const cards = [...stage.querySelectorAll('.lm-cf-card')];
    cards.forEach((card, i) => {
      const d = i - active, a = Math.abs(d);
      card.style.setProperty('--d', d); card.style.setProperty('--a', a);
      card.classList.toggle('is-center', d === 0);
      card.classList.toggle('is-far', a > SPAN);
      card.style.zIndex = String(100 - a);
      card.tabIndex = d === 0 ? 0 : -1;
      card.setAttribute('aria-hidden', a > SPAN ? 'true' : 'false');
    });
    [...dots.children].forEach((d, i) => d.classList.toggle('on', i === active));
    const v = voices[active];
    nameEl.textContent = v ? v.name : '—';
    favBtn.textContent = v?.favorite ? '♥' : '♡'; favBtn.classList.toggle('on', !!v?.favorite);
  }
  function step(dir) { if (!voices.length) return; active = Math.max(0, Math.min(voices.length - 1, active + dir)); layout(); }

  async function use(v) {
    if (!v) return;
    const ok = await L.voiceSelectById?.(v.voice_id);
    go(ok ? 'voice' : 'voice-store');
    if (!ok) L.toast?.('Hãy chọn giọng trong Kho giọng.', 'info');
  }
  async function toggleFav() {
    const v = voices[active]; if (!v) return;
    try { const r = await L.call('voice_set_favorite', 'luna_voice', v.voice_id, !v.favorite); if (r?.ok !== false) { v.favorite = !v.favorite; layout(); } } catch (_) {}
  }

  let retry = 0, retryTimer = null;
  async function load(force) {
    if (!build()) return;
    if (!force && Date.now() - loadedAt < 60000) return;
    loadedAt = Date.now();
    try {
      const r = await L.call('voice_catalog', { provider_id: 'luna_voice', availability: 'all', collection: 'all' });
      if (!r?.ok) throw new Error(r?.error || 'catalog');
      retry = 0;
      apply((r.allVoices || r.voices || []).filter(v => v.installed));
    } catch (_) {
      // Danh mục chưa sẵn sàng lúc khởi động: thử lại 2s, 5s, 10s, 20s…
      loadedAt = 0; clearTimeout(retryTimer);
      retryTimer = setTimeout(() => load(true), [2000, 5000, 10000, 20000][Math.min(retry++, 3)]);
    }
  }

  function apply(list) {
    if (!build()) return;
    list.sort((a, b) => (b.favorite ? 1 : 0) - (a.favorite ? 1 : 0) || String(a.name).localeCompare(String(b.name), 'vi'));
    const prevId = voices[active]?.voice_id;
    voices = list.slice(0, MAX);
    const kept = voices.findIndex(v => v.voice_id === prevId);
    active = kept >= 0 ? kept : Math.max(0, Math.floor((voices.length - 1) / 2));
    render();
    unwatch?.();
    unwatch = L.media?.want([...new Set(voices.map(v => `lang:${v.locale || v.language || 'other'}`)), 'home'], () => {
      stage.querySelectorAll('.lm-cf-card').forEach((card, i) => { const uri = photo(voices[i], i); const m = card.querySelector('.lm-cf-media'); if (uri && m) m.style.backgroundImage = `url("${uri}")`; });
    }) || null;
  }

  async function init() {
    try { await L.waitForBridge?.(); } catch (_) { return; }
    load(true);
    window.addEventListener('luna:voice-catalog', e => { const list = (e.detail?.allVoices || e.detail?.voices || []).filter(v => v.installed); if (e.detail?.provider?.provider_id === 'luna_voice' && list.length) { clearTimeout(retryTimer); apply(list); } });
    const orig = L.navigate;
    if (typeof orig === 'function') {
      L.navigate = view => { const r = orig(view); if (view === 'overview') load(false); return r; };
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();
