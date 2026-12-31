/* LUNA Scenes — Bộ nền ảnh/video, mức hiệu ứng và giao diện kính.
   fx: premium (video chạy, kính mờ, chuyển động đầy đủ) · balanced (chuyển động, không kính mờ, video dừng ở khung đầu)
       · off (không chuyển động, ảnh tĩnh). Mọi file do Python sao chép vào USER DATA; HTML chỉ đọc file:// cục bộ. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const FX_LABEL = { auto: '⚡ Tự động', premium: '✦ Cao cấp', balanced: '◐ Cân bằng', off: '○ Tắt' };
  const FX_ORDER = ['premium', 'balanced', 'off'];
  let A = null;              // appearance payload
  let scene = null;          // {root, layers, index, timer, list}

  /* ---------------- Mức hiệu ứng ---------------- */
  function applyFx(level) {
    const body = document.body;
    body.dataset.lmFx = level;
    body.classList.toggle('reduced-effects', level === 'off');
    // Đồng bộ các điều khiển cũ (ẩn) để logic hiện có vẫn đúng.
    const galaxy = $('galaxyEffects');
    if (galaxy) { const want = level === 'premium' ? 'premium' : 'light'; if (galaxy.value !== want) { galaxy.value = want; galaxy.dispatchEvent(new Event('change')); } }
    const reduced = $('reducedEffects'); if (reduced) reduced.checked = level === 'off';
    const auto = !!A?.fx_auto;
    const choice = auto ? 'auto' : level;
    document.querySelectorAll('#lmFxSeg [data-fx]').forEach(b => { const on = b.dataset.fx === choice; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    const quick = $('lmFxQuick'); if (quick) { quick.textContent = auto ? '⚡' : FX_LABEL[level].split(' ')[0]; quick.title = auto ? `Hiệu ứng: Tự động (${FX_LABEL[level].slice(2)})` : `Hiệu ứng: ${FX_LABEL[level].slice(2)}`; quick.classList.toggle('off', level === 'off'); }
    document.querySelectorAll('#lmFxMenu [data-fx]').forEach(b => b.classList.toggle('on', b.dataset.fx === choice));
    if (scene) scene.restart();
  }
  async function setFx(choice) {
    if (!A) return;
    if (choice === 'auto') { A.fx_auto = true; applyFx(A.fx_level); await save({ fx_auto: true }); autoTune(true); return; }
    // Người dùng tự chọn: tôn trọng lựa chọn, tắt tự động.
    A.fx_auto = false; A.fx_level = choice; applyFx(choice);
    save({ fx_level: choice, fx_auto: false });
  }

  /* ---------------- Tự động theo cấu hình máy + đo khung hình thật ---------------- */
  let tuning = false;
  function measureFps(frames = 110) {
    return new Promise(resolve => {
      const times = []; let last = performance.now(), n = 0;
      const tick = now => { times.push(now - last); last = now; if (++n < frames && !document.hidden) requestAnimationFrame(tick); else resolve(times.slice(5)); };
      requestAnimationFrame(tick);
    });
  }
  async function autoTune(force) {
    if (!A?.fx_auto || tuning) return;
    tuning = true;
    try {
      const cores = Number(navigator.hardwareConcurrency || 0), mem = Number(navigator.deviceMemory || 0);
      let level = A.fx_level || 'premium';
      if (force || !A.fx_tuned) level = ((cores && cores <= 4) || (mem && mem <= 4)) ? 'balanced' : 'premium';
      if (level !== A.fx_level) { A.fx_level = level; applyFx(level); }
      await new Promise(r => setTimeout(r, 2500)); // chờ giao diện ổn định
      for (let step = 0; step < 2 && A.fx_auto; step++) {
        // Chỉ đo khi cửa sổ đang được dùng: cửa sổ bị che/không focus bị trình duyệt cố ý giảm khung hình.
        if (document.hidden || !document.hasFocus() || document.body.classList.contains('lm-generating')) break;
        const t = await measureFps();
        if (t.length < 30) break;
        const avg = t.reduce((a, b) => a + b, 0) / t.length;
        const janky = t.filter(x => x > 50).length / t.length;
        if (avg <= 24 && janky <= 0.06) break;           // ≥ ~42 khung/giây: giữ nguyên
        const next = FX_ORDER[Math.min(FX_ORDER.indexOf(A.fx_level) + 1, FX_ORDER.length - 1)];
        if (next === A.fx_level) break;
        A.fx_level = next; applyFx(next);
        await new Promise(r => setTimeout(r, 1200));
      }
      A.fx_tuned = true;
      save({ fx_level: A.fx_level });
    } finally { tuning = false; }
  }

  async function save(payload) {
    try {
      const r = await L.call('scene_save', payload);
      if (r?.ok) { A = r.appearance; render(); }
    } catch (_) {}
  }

  /* ---------------- Nút hiệu ứng nhanh trên thanh tiêu đề ---------------- */
  function mountQuick() {
    const anchor = $('notificationButton'); if (!anchor || $('lmFxQuick')) return;
    const wrap = el('div', 'lm-fx-wrap no-drag');
    const btn = el('button', 'icon-button lm-fx-quick', '✦'); btn.id = 'lmFxQuick'; btn.type = 'button'; btn.setAttribute('aria-haspopup', 'true');
    const menu = el('div', 'lm-fx-menu'); menu.id = 'lmFxMenu'; menu.hidden = true; menu.setAttribute('role', 'menu');
    Object.entries(FX_LABEL).forEach(([k, v]) => { const b = el('button', '', v); b.type = 'button'; b.dataset.fx = k; b.setAttribute('role', 'menuitemradio'); b.addEventListener('click', () => { setFx(k); menu.hidden = true; }); menu.appendChild(b); });
    btn.addEventListener('click', e => { e.stopPropagation(); menu.hidden = !menu.hidden; });
    document.addEventListener('click', () => { menu.hidden = true; });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') menu.hidden = true; });
    wrap.append(btn, menu);
    anchor.insertAdjacentElement('beforebegin', wrap);
  }

  /* ---------------- Lớp nền ---------------- */
  function sceneList() {
    if (!A) return [];
    if (A.bg_source === 'gallery') return (A.gallery || []).map(g => ({ uri: g.uri, type: g.type }));
    if (A.bg_source === 'online' && A.online_images !== false) {
      const keys = ['home', 'home-stage', 'voice', 'store'];
      const seen = new Set(); const out = [];
      keys.forEach(k => (L.media?.onlineItems(k) || []).forEach(i => { if (!seen.has(i.uri)) { seen.add(i.uri); out.push({ uri: i.uri, type: 'image', credit: L.media.credit(i) }); } }));
      return out;
    }
    return [];
  }

  function createScene() {
    const root = el('div', 'lm-scene'); root.id = 'lmScene'; root.setAttribute('aria-hidden', 'true');
    const layers = [el('div', 'lm-scene-layer'), el('div', 'lm-scene-layer')];
    layers.forEach(l => root.appendChild(l));
    root.appendChild(el('div', 'lm-scene-dim'));
    document.body.prepend(root);
    const s = { root, layers, index: -1, timer: null, list: [], front: 0 };
    s.show = async i => {
      const list = s.list; if (!list.length) return;
      i = ((i % list.length) + list.length) % list.length;
      const item = list[i];
      const level = document.body.dataset.lmFx || 'premium';
      const back = s.layers[1 - s.front];
      back.replaceChildren();
      if (item.type === 'video') {
        const v = document.createElement('video');
        v.muted = true; v.loop = list.length === 1 || !A.bg_interval; v.playsInline = true; v.preload = 'auto'; v.src = item.uri;
        v.setAttribute('aria-hidden', 'true');
        back.appendChild(v);
        await new Promise(res => { const done = () => res(); v.addEventListener('loadeddata', done, { once: true }); v.addEventListener('error', done, { once: true }); setTimeout(done, 4000); });
        if (level === 'premium' && !document.hidden) v.play().catch(() => {});
        else { try { v.currentTime = Math.min(1, (v.duration || 2) / 2); } catch (_) {} }
        if (!v.loop) v.addEventListener('ended', () => s.show(s.index + 1), { once: true });
      } else {
        if (L.media && !(await L.media.preload(item.uri))) { if (list.length > 1) { s.index = i; s.schedule(); } return; }
        const img = el('div', 'lm-scene-img'); img.style.backgroundImage = `url("${item.uri}")`;
        back.appendChild(img);
      }
      back.classList.add('on'); s.layers[s.front].classList.remove('on');
      const credit = $('lmHeroCredit'); if (credit) credit.textContent = item.credit ? `Ảnh: ${item.credit}` : '';
      const old = s.layers[s.front];
      setTimeout(() => { if (!old.classList.contains('on')) { old.querySelectorAll('video').forEach(v => { v.pause(); v.removeAttribute('src'); v.load(); }); old.replaceChildren(); } }, 1600);
      s.front = 1 - s.front; s.index = i;
      s.schedule(item);
    };
    s.schedule = item => {
      clearTimeout(s.timer); s.timer = null;
      const level = document.body.dataset.lmFx || 'premium';
      if (s.list.length < 2 || !A.bg_interval || level === 'off' || document.hidden) return;
      if (item?.type === 'video' && level === 'premium') return; // video tự chuyển khi phát xong
      s.timer = setTimeout(() => s.show(s.index + 1), A.bg_interval * 1000);
    };
    s.restart = () => {
      const list = sceneList();
      const key = list.map(x => x.uri).join('|');
      document.body.classList.toggle('lm-scene-on', list.length > 0);
      if (!list.length) { const was = !!s.key; s.list = []; clearTimeout(s.timer); if (was) setTimeout(() => L.heroResume?.(), 50); s.layers.forEach(l => { l.classList.remove('on'); l.querySelectorAll('video').forEach(v => v.pause()); l.replaceChildren(); }); s.key = ''; return; }
      if (key !== s.key) { s.key = key; s.list = list; s.show(Math.max(0, Math.min(s.index, list.length - 1))); return; }
      // Cùng danh sách: chỉ áp mức hiệu ứng cho video đang hiện và hẹn giờ lại.
      const level = document.body.dataset.lmFx || 'premium';
      s.layers[s.front].querySelectorAll('video').forEach(v => { if (level === 'premium' && !document.hidden) v.play().catch(() => {}); else v.pause(); });
      s.schedule(s.list[s.index]);
    };
    document.addEventListener('visibilitychange', () => s.restart());
    return s;
  }

  /* ---------------- Bảng Bộ nền trong Cài đặt ---------------- */
  function renderGallery() {
    const host = $('lmGallery'); if (!host || !A) return;
    host.replaceChildren();
    (A.gallery || []).forEach((g, i) => {
      const tile = el('div', 'lm-tile-item'); tile.title = g.name || '';
      if (g.type === 'video') {
        const v = document.createElement('video'); v.muted = true; v.preload = 'metadata'; v.src = g.uri + '#t=0.5'; tile.appendChild(v);
        tile.appendChild(el('span', 'lm-tile-kind', '▶'));
      } else { const im = el('div', 'lm-tile-img'); im.style.backgroundImage = `url("${g.uri}")`; tile.appendChild(im); }
      const tools = el('div', 'lm-tile-tools');
      const left = el('button', '', '‹'); left.type = 'button'; left.title = 'Đưa lên trước'; left.disabled = i === 0;
      left.addEventListener('click', () => call('gallery_move', g.id, -1));
      const del = el('button', 'del', '×'); del.type = 'button'; del.title = 'Xóa khỏi Bộ nền';
      del.addEventListener('click', () => call('gallery_remove', g.id));
      tools.append(left, del); tile.appendChild(tools);
      host.appendChild(tile);
    });
    const add = el('button', 'lm-tile-add'); add.type = 'button';
    add.innerHTML = '<span aria-hidden="true">＋</span><small>Thêm ảnh / video</small>';
    add.addEventListener('click', async () => {
      add.disabled = true;
      try {
        const r = await L.call('gallery_add');
        if (r?.ok) { A = r.appearance; render(); if (r.added) L.toast?.(`Đã thêm ${r.added} mục vào Bộ nền.`, 'success'); if (r.skipped?.length) L.toast?.(`Bỏ qua: ${r.skipped.slice(0, 3).join(', ')}`, 'info', 6000); }
      } finally { add.disabled = false; }
    });
    host.appendChild(add);
  }
  async function call(name, ...args) {
    try { const r = await L.call(name, ...args); if (r?.ok) { A = r.appearance; render(); } } catch (_) {}
  }

  function bindSettings() {
    $('lmFxSeg')?.addEventListener('click', e => { const b = e.target.closest('[data-fx]'); if (b) setFx(b.dataset.fx); });
    $('lmBgSourceSeg')?.addEventListener('click', e => {
      const b = e.target.closest('[data-src]'); if (!b || !A) return;
      if (b.dataset.src === 'gallery' && !(A.gallery || []).length) { document.querySelector('#lmGallery .lm-tile-add')?.click(); return; }
      A.bg_source = b.dataset.src; render(); save({ bg_source: b.dataset.src });
    });
    $('lmIntervalSeg')?.addEventListener('click', e => { const b = e.target.closest('[data-s]'); if (!b || !A) return; A.bg_interval = Number(b.dataset.s); render(); save({ bg_interval: A.bg_interval }); });
    $('lmStyleSeg')?.addEventListener('click', e => { const b = e.target.closest('[data-style]'); if (!b || !A) return; A.ui_style = b.dataset.style; render(); save({ ui_style: A.ui_style }); });
    $('lmButtonSeg')?.addEventListener('click', e => { const b = e.target.closest('[data-btn]'); if (!b || !A) return; A.button_style = b.dataset.btn; render(); save({ button_style: A.button_style }); });
    $('lmGalleryInUi')?.addEventListener('change', e => { if (!A) return; A.gallery_in_ui = e.target.checked; render(); save({ gallery_in_ui: A.gallery_in_ui }); });
  }

  function render() {
    if (!A) return;
    applyFx(A.fx_level || 'premium');
    document.querySelectorAll('#lmBgSourceSeg [data-src]').forEach(b => { const on = b.dataset.src === A.bg_source; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    document.querySelectorAll('#lmIntervalSeg [data-s]').forEach(b => { const on = Number(b.dataset.s) === Number(A.bg_interval); b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    document.body.dataset.lmStyle = A.ui_style || 'galaxy';
    document.body.dataset.lmButtons = A.button_style || 'standard';
    document.querySelectorAll('#lmStyleSeg [data-style]').forEach(b => { const on = b.dataset.style === document.body.dataset.lmStyle; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    document.querySelectorAll('#lmButtonSeg [data-btn]').forEach(b => { const on = b.dataset.btn === document.body.dataset.lmButtons; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    const inUi = $('lmGalleryInUi'); if (inUi) inUi.checked = A.gallery_in_ui !== false;
    renderGallery();
    const userImgs = A.gallery_in_ui !== false ? (A.gallery || []).filter(g => g.type !== 'video') : [];
    L.media?.setUserImages(userImgs);
    document.body.classList.toggle('lm-user-photos', userImgs.length > 0);
    scene?.restart();
  }

  async function init() {
    mountQuick();
    bindSettings();
    for (let attempt = 0; attempt < 6 && !A; attempt++) {
      try { await L.waitForBridge?.(); const r = await L.call('get_appearance'); A = r?.appearance || null; } catch (_) {}
      if (!A) await new Promise(r => setTimeout(r, 1500 * (attempt + 1)));
    }
    if (!A) return;
    scene = createScene();
    render();
    autoTune(false);
    // Đang tạo giọng: tạm dừng video nền để dồn sức máy cho việc tổng hợp giọng.
    new MutationObserver(() => { const busy = document.body.classList.contains('lm-generating'); document.querySelectorAll('.lm-scene-layer video').forEach(v => { if (busy) v.pause(); else if (document.body.dataset.lmFx === 'premium' && !document.hidden && v.closest('.lm-scene-layer.on')) v.play().catch(() => {}); }); }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
    // Nguồn "Trực tuyến": vẽ lại khi ảnh về.
    L.media?.want(['home', 'home-stage', 'voice', 'store'], () => { if (A?.bg_source === 'online') scene.restart(); });
  }
  L.scenes = { get appearance() { return A; }, setFx };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();
