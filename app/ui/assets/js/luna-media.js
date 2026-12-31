/* LUNA Media — ảnh trực tuyến do Python tải về cache (HTML không tự gọi mạng).
   LUNA.media.want(keys, onUpdate): gọi onUpdate(map) ngay với ảnh đã có và mỗi khi có ảnh mới.
   LUNA.media.preload(uri): Promise<boolean> — ảnh đã giải mã xong, tránh chớp khi chuyển cảnh. */
(() => {
  const L = window.LUNA = window.LUNA || {};
  const cache = new Map();          // key -> items[]
  const watchers = new Set();       // {keys:Set, fn}
  let enabled = true;
  let polling = null;
  let pollStarted = 0;
  const wanted = new Set();
  /* Ảnh của người dùng (Bộ nền) thay ảnh trực tuyến cho các khu trang trí. */
  let userImages = [];
  const OVERRIDE = { 'home': 0, 'home-stage': -1, 'voice': 1, 'store': 2 };
  function itemsFor(k) {
    if (userImages.length && k in OVERRIDE) {
      const i = OVERRIDE[k];
      if (i < 0) return [];
      if (k === 'home') return userImages;
      return [userImages[i % userImages.length], userImages[(i + 1) % userImages.length]];
    }
    return cache.get(k) || [];
  }

  function snapshot(keys) {
    const out = {};
    keys.forEach(k => { out[k] = itemsFor(k); });
    return out;
  }
  function notify() {
    watchers.forEach(w => { try { w.fn(snapshot([...w.keys])); } catch (_) {} });
  }
  async function fetchNow() {
    if (!wanted.size || !L.call) return [];
    try {
      const r = await L.call('media_images', [...wanted]);
      if (!r || !r.ok) return [];
      enabled = r.enabled !== false;
      let changed = false;
      const alias = r.aliases || {};
      for (const [raw, key] of Object.entries(alias)) {
        const items = (r.items || {})[key] || [];
        const prev = cache.get(raw) || [];
        if (items.length !== prev.length || items.some((it, i) => it.uri !== prev[i]?.uri)) { cache.set(raw, items); changed = true; }
      }
      if (changed) notify();
      return r.pending || [];
    } catch (_) { return []; }
  }
  function schedulePoll() {
    if (polling) return;
    pollStarted = Date.now();
    polling = setInterval(async () => {
      const pending = await fetchNow();
      if (!pending.length || Date.now() - pollStarted > 4 * 60 * 1000) { clearInterval(polling); polling = null; }
    }, 3500);
  }

  L.media = {
    get enabled() { return enabled; },
    want(keys, fn) {
      const set = new Set((keys || []).filter(Boolean).map(String));
      set.forEach(k => wanted.add(k));
      const watcher = { keys: set, fn };
      if (typeof fn === 'function') { watchers.add(watcher); fn(snapshot([...set])); }
      const run = async () => { if (L.waitForBridge) { try { await L.waitForBridge(); } catch (_) { return; } } const pending = await fetchNow(); if (pending.length) schedulePoll(); };
      run();
      return () => watchers.delete(watcher);
    },
    items(key) { return itemsFor(String(key)); },
    onlineItems(key) { return cache.get(String(key)) || []; },
    setUserImages(list) {
      const next = (list || []).filter(x => x && x.uri).map(x => ({ uri: x.uri, title: x.name || '', creator: '', license: '', user: true }));
      if (next.map(x => x.uri).join('|') === userImages.map(x => x.uri).join('|')) return;
      userImages = next; notify();
    },
    preload(uri) {
      return new Promise(resolve => {
        if (!uri) return resolve(false);
        const img = new Image();
        img.decoding = 'async';
        img.onload = () => (img.decode ? img.decode().then(() => resolve(true), () => resolve(true)) : resolve(true));
        img.onerror = () => resolve(false);
        img.src = uri;
      });
    },
    credit(item) {
      if (!item || item.user) return '';
      const lic = [String(item.license || '').toUpperCase().replace('CC0', 'CC0'), item.license_version].filter(Boolean).join(' ');
      return [item.title, item.creator && `© ${item.creator}`, lic && (lic.startsWith('CC') || lic.startsWith('PDM') ? lic : `CC ${lic}`)].filter(Boolean).join(' · ');
    },
    async setEnabled(on) {
      const r = await L.call('media_set_enabled', !!on);
      enabled = !!(r && r.enabled);
      if (!enabled) { cache.clear(); notify(); } else { await fetchNow(); schedulePoll(); }
      document.body.classList.toggle('lm-no-photos', !enabled);
      return r;
    },
    refresh() { return fetchNow().then(p => { if (p.length) schedulePoll(); }); }
  };
})();
