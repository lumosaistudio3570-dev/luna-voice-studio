/* LUNA Motion — chuyển động có chủ đích cho LUNA Voice.
   - Chỉ bật khi người dùng cho phép hiệu ứng (Giảm hiệu ứng / Đồ họa Tiết kiệm / Windows giảm chuyển động => tắt).
   - Không có vòng lặp nhấp nháy; slideshow chỉ chạy khi Trang chủ đang hiển thị và cửa sổ đang mở. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const SLIDE_MS = 9000;

  /* ---------------- Mức chuyển động ---------------- */
  function motionAllowed() {
    const body = document.body;
    if (/(^|[#&])motion=0(&|$)/.test(location.hash)) return false;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return false;
    if (body.dataset.lmFx === 'off') return false;
    if (!body.dataset.lmFx && body.classList.contains('reduced-effects')) return false;
    return true;
  }
  function syncMotion() { document.documentElement.classList.toggle('lm-motion', motionAllowed()); }

  /* ---------------- Hiện dần khi cuộn ---------------- */
  let observer = null;
  function reveal(el) { el.classList.add('lm-in'); observer?.unobserve(el); }
  function watchReveal(scope) {
    const nodes = [...(scope || document).querySelectorAll('[data-lm-reveal]:not(.lm-in)')];
    if (!observer) { nodes.forEach(reveal); return; }
    const groups = new Map();
    nodes.forEach(el => {
      const parent = el.parentElement; const i = groups.get(parent) || 0; groups.set(parent, i + 1);
      el.style.setProperty('--lm-delay', `${Math.min(i * 70, 280)}ms`);
      observer.observe(el);
    });
  }
  function tagVoiceSections() {
    document.querySelectorAll('[data-view-panel="voice"] > :is(section,div,details):not([hidden]), [data-view-panel="voice-store"] .voice-catalog-card > :is(section,div):not(.voice-catalog-grid)').forEach(el => {
      if (!el.hasAttribute('data-lm-reveal') && !el.classList.contains('vsx')) el.setAttribute('data-lm-reveal', '');
    });
  }

  /* ---------------- Pill trượt trên menu ---------------- */
  let pill = null;
  function placePill() {
    const nav = document.querySelector('.main-nav'); if (!nav) return;
    if (!pill) { pill = document.createElement('span'); pill.className = 'lm-nav-pill'; pill.setAttribute('aria-hidden', 'true'); nav.prepend(pill); nav.classList.add('lm-has-pill'); }
    const active = nav.querySelector('.nav-item.active:not([hidden])');
    if (!active || !active.offsetParent) { pill.style.opacity = '0'; return; }
    pill.style.opacity = '';
    pill.style.setProperty('--lm-pill-y', `${active.offsetTop}px`);
    pill.style.height = `${active.offsetHeight}px`;
  }

  /* ---------------- Chuyển trang ---------------- */
  let lastView = '';
  function activeView() { return document.querySelector('[data-view-panel].active')?.dataset.viewPanel || ''; }
  function afterNavigate() {
    const view = activeView();
    placePill();
    if (view && view !== lastView) {
      const panel = document.querySelector(`[data-view-panel="${view}"]`);
      if (panel && document.documentElement.classList.contains('lm-motion') && lastView) {
        panel.classList.remove('lm-enter'); void panel.offsetWidth; panel.classList.add('lm-enter');
        panel.addEventListener('animationend', () => panel.classList.remove('lm-enter'), { once: true });
      }
      lastView = view;
      tagVoiceSections(); watchReveal(panel);
      hero.onVisibility();
    }
  }
  function hookNavigate() {
    if (typeof L.navigate !== 'function' || L.navigate.__lm) return;
    const original = L.navigate.bind(L);
    const wrapped = view => { const r = original(view); requestAnimationFrame(afterNavigate); return r; };
    wrapped.__lm = true; L.navigate = wrapped;
  }

  /* ---------------- Đếm số ---------------- */
  const counting = new WeakSet();
  function countUp(el) {
    const target = parseInt(el.textContent, 10);
    if (!Number.isFinite(target) || counting.has(el) || !document.documentElement.classList.contains('lm-motion')) return;
    const from = parseInt(el.dataset.lmLast || '0', 10) || 0;
    el.dataset.lmLast = String(target);
    if (from === target) return;
    counting.add(el);
    const start = performance.now(), dur = 700;
    const step = now => {
      const t = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - t, 3);
      el.textContent = String(Math.round(from + (target - from) * e));
      if (t < 1) requestAnimationFrame(step); else { el.textContent = String(target); counting.delete(el); }
    };
    requestAnimationFrame(step);
  }
  function watchMetrics() {
    ['proVoices', 'proProviders', 'proRunning', 'proDone'].forEach(id => {
      const el = $(id); if (!el) return;
      new MutationObserver(() => { if (!counting.has(el)) countUp(el); }).observe(el, { childList: true, characterData: true, subtree: true });
    });
  }

  /* ---------------- Banner Trang chủ ---------------- */
  const hero = {
    items: [], index: -1, timer: null,
    init() {
      const eq = $('lmHeroEq');
      if (eq && !eq.childElementCount) {
        for (let i = 0; i < 28; i++) {
          const s = document.createElement('span');
          const env = Math.sin(Math.PI * (i + .5) / 28), wobble = (Math.sin(i * 2.3) + 1) / 2;
          s.style.setProperty('--h', `${Math.round(14 + env * (40 + wobble * 46))}%`); s.style.setProperty('--i', i);
          eq.appendChild(s);
        }
      }
      $('lmHeroCreate')?.addEventListener('click', () => go('voice'));
      $('lmHeroStore')?.addEventListener('click', () => go('voice-store'));
      if (!L.media) return;
      L.media.want(['home', 'home-stage'], map => {
        const next = [...(map.home || []), ...(map['home-stage'] || [])];
        const changed = next.map(i => i.uri).join('|') !== this.items.map(i => i.uri).join('|');
        this.items = next;
        if (changed) { this.index = -1; this.renderDots(); if (next.length) this.show(0); }
      });
      document.addEventListener('visibilitychange', () => this.onVisibility());
    },
    renderDots() {
      const host = $('lmHeroDots'); if (!host) return;
      host.replaceChildren();
      if (this.items.length < 2) return;
      this.items.forEach((_, i) => { const b = document.createElement('button'); b.type = 'button'; b.tabIndex = -1; b.addEventListener('click', () => this.show(i)); host.appendChild(b); });
      host.style.setProperty('--lm-slide-ms', `${SLIDE_MS}ms`);
      this.markDots();
    },
    markDots() {
      const dots = [...($('lmHeroDots')?.children || [])];
      dots.forEach((d, i) => { d.classList.remove('on'); if (i === this.index) { void d.offsetWidth; d.classList.add('on'); } });
    },
    async show(i) {
      if (!this.items.length || document.body.classList.contains('lm-scene-on')) return; // có Bộ nền: banner trong suốt
      i = ((i % this.items.length) + this.items.length) % this.items.length;
      const item = this.items[i];
      if (!(await L.media.preload(item.uri))) return;
      const slides = [...document.querySelectorAll('#lmHero .lm-hero-slide')];
      const cur = slides.find(s => s.classList.contains('is-on'));
      const nxt = slides.find(s => s !== cur) || slides[0];
      nxt.style.backgroundImage = `url("${item.uri}")`;
      nxt.classList.remove('is-on'); void nxt.offsetWidth; nxt.classList.add('is-on');
      cur?.classList.remove('is-on');
      this.index = i; this.markDots();
      const credit = $('lmHeroCredit'); if (credit) { const c = L.media.credit(item); credit.textContent = c ? `Ảnh: ${c}` : ''; credit.title = item.landing_url || ''; }
      this.schedule();
    },
    schedule() {
      clearTimeout(this.timer); this.timer = null;
      const visible = activeView() === 'overview' && !document.hidden && !document.body.classList.contains('lm-scene-on');
      if (visible && this.items.length > 1 && document.documentElement.classList.contains('lm-motion')) this.timer = setTimeout(() => this.show(this.index + 1), SLIDE_MS);
    },
    onVisibility() { this.schedule(); }
  };

  L.heroResume = () => { hero.index = -1; if (hero.items.length) hero.show(0); };

  function go(view) { L.navigate?.(view); L.call?.('workspace_save_last_view', view).catch(() => {}); }

  /* ---------------- Thẻ ảnh & banner Tạo audio ---------------- */
  function paintPhoto(el, item, credit) {
    if (!el || !item) return;
    L.media.preload(item.uri).then(ok => {
      if (!ok) return;
      el.style.backgroundImage = `url("${item.uri}")`; el.classList.add('has-photo');
      if (credit) { const c = L.media.credit(item); credit.textContent = c ? `Ảnh: ${c}` : ''; credit.title = item.landing_url || ''; }
    });
  }
  function initTiles() {
    if (!L.media) return;
    L.media.want(['voice', 'store'], map => {
      document.querySelectorAll('.lm-tile[data-media]').forEach(tile => paintPhoto(tile.querySelector('.lm-tile-media'), (map[tile.dataset.media] || [])[0]));
      const banner = document.querySelector('.lm-banner');
      const photo = (map.voice || [])[1] || (map.voice || [])[0];
      if (banner && photo) paintPhoto(banner.querySelector('.lm-banner-media'), photo, banner.querySelector('.lm-credit'));
    });
  }
  function initVoiceBanner() {
    const head = document.querySelector('[data-view-panel="voice"] .voice-header');
    if (!head || head.classList.contains('lm-banner')) return;
    head.classList.add('lm-banner');
    const media = document.createElement('div'); media.className = 'lm-banner-media'; media.setAttribute('aria-hidden', 'true');
    const credit = document.createElement('small'); credit.className = 'lm-credit';
    head.prepend(media); head.appendChild(credit);
  }

  /* ---------------- Cài đặt: Ảnh trực tuyến ---------------- */
  function initSettings(appearance) {
    const anchor = $('lmOnlineAnchor');
    if (!anchor || $('lmOnlineImages')) return;
    const section = document.createElement('section');
    section.className = 'settings-section';
    section.innerHTML = '<label class="toggle-row"><div><strong>Ảnh trực tuyến</strong></div><span class="switch"><input type="checkbox" id="lmOnlineImages"><span></span></span></label><div class="lm-credits-head"><button class="ghost-button compact" id="lmShowCredits" type="button">Nguồn ảnh</button></div><div class="lm-credits" id="lmCredits" hidden></div>';
    anchor.replaceWith(section);
    const box = $('lmOnlineImages');
    box.checked = appearance?.online_images !== false;
    box.addEventListener('change', async () => {
      box.disabled = true;
      try { await L.media.setEnabled(box.checked); L.toast?.(box.checked ? 'Đã bật ảnh trực tuyến.' : 'Đã tắt ảnh trực tuyến.', 'success'); }
      catch (_) { box.checked = !box.checked; }
      finally { box.disabled = false; }
    });
    $('lmShowCredits').addEventListener('click', async () => {
      const host = $('lmCredits');
      if (!host.hidden) { host.hidden = true; return; }
      host.replaceChildren(); host.hidden = false;
      try {
        const r = await L.call('media_credits');
        const rows = (r && r.credits) || [];
        if (!rows.length) { host.textContent = 'Chưa có ảnh nào được tải.'; return; }
        rows.forEach(c => { const d = document.createElement('div'); d.textContent = L.media.credit(c) + (c.landing_url ? ` — ${c.landing_url}` : ''); host.appendChild(d); });
      } catch (_) { host.textContent = 'Không đọc được danh sách nguồn ảnh.'; }
    });
  }

  /* ---------------- Khởi động ---------------- */
  async function init() {
    syncMotion();
    new MutationObserver(syncMotion).observe(document.body, { attributes: true, attributeFilter: ['class', 'data-lm-fx'] });
    window.matchMedia?.('(prefers-reduced-motion: reduce)').addEventListener?.('change', syncMotion);
    if ('IntersectionObserver' in window) {
      observer = new IntersectionObserver(entries => entries.forEach(e => { if (e.isIntersecting) reveal(e.target); }), { root: document.querySelector('.workspace'), threshold: 0.08, rootMargin: '0px 0px -4% 0px' });
    }
    hookNavigate();
    // Các script khác có thể bọc lại navigate sau: kiểm tra lại một lần khi đã tải xong.
    setTimeout(hookNavigate, 0);
    initVoiceBanner();
    tagVoiceSections();
    watchReveal(document);
    watchMetrics();
    hero.init();
    initTiles();
    window.addEventListener('resize', () => requestAnimationFrame(placePill), { passive: true });
    new MutationObserver(() => requestAnimationFrame(afterNavigate)).observe(document.querySelector('.main-nav') || document.body, { subtree: true, attributes: true, attributeFilter: ['class', 'hidden'] });
    afterNavigate();
    let appearance = null;
    try { await L.waitForBridge?.(); const r = await L.call('get_appearance'); appearance = r?.appearance || null; } catch (_) {}
    document.body.classList.toggle('lm-no-photos', appearance?.online_images === false);
    initSettings(appearance);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();
