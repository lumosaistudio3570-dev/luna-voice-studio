/* Kho giọng Online — cập nhật thời gian thực.
   Hiển thị: thời điểm quét, nút "Quét ngay", giọng mới trên Hugging Face, bản cập nhật cho giọng đã cài.
   Mọi truy cập mạng do Python thực hiện; file này chỉ gọi bridge. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  let feed = null, timer = null, mounted = false;

  const fmtTime = s => s ? new Date(s * 1000).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' }) : 'chưa quét';
  const fmtBytes = n => { n = Number(n || 0); if (!n) return ''; const u = ['B', 'KB', 'MB', 'GB']; let i = 0; while (n >= 1024 && i < 3) { n /= 1024; i++; } return `${n.toFixed(i ? 1 : 0)} ${u[i]}`; };

  function mount() {
    const head = document.querySelector('#v289Market .v289-market-head');
    if (!head || $('vmlBar')) return !!$('vmlBar');
    const bar = el('div', 'vml-bar'); bar.id = 'vmlBar';
    bar.innerHTML = '<span class="vml-pulse" aria-hidden="true"></span><span id="vmlStatus">Đang kết nối nguồn giọng…</span><button id="vmlScan" type="button" class="secondary-button compact">↻ Quét ngay</button>';
    head.insertAdjacentElement('afterend', bar);
    const updates = el('section', 'vml-updates'); updates.id = 'vmlUpdates'; updates.hidden = true;
    const fresh = el('section', 'vml-fresh'); fresh.id = 'vmlFresh'; fresh.hidden = true;
    fresh.innerHTML = '<div class="vml-section-head"><strong>✦ Mới trên Hugging Face</strong><small>Model vừa đăng hoặc vừa được tác giả cập nhật mà LUNA có thể cài.</small></div><div class="v289-results vml-fresh-list" id="vmlFreshList"></div>';
    bar.insertAdjacentElement('afterend', updates);
    updates.insertAdjacentElement('afterend', fresh);
    $('vmlScan').addEventListener('click', scanNow);
    mounted = true;
    return true;
  }

  function renderStatus() {
    const s = $('vmlStatus'); if (!s || !feed) return;
    const bar = $('vmlBar');
    if (feed.scanning) {
      s.textContent = feed.scanning === 'feed' ? 'Đang quét model mới trên Hugging Face…' : 'Đang kiểm tra bản cập nhật cho giọng đã cài…';
      bar.classList.add('busy');
    } else {
      bar.classList.remove('busy');
      const errs = Object.values(feed.errors || {});
      const parts = [`Cập nhật lúc ${fmtTime(feed.feed_scanned_at)}`];
      if (feed.new_count) parts.push(`${feed.new_count} giọng mới`);
      if ((feed.updates || []).length) parts.push(`${feed.updates.length} bản cập nhật`);
      if (feed.next_scan_at) parts.push(`tự quét lại lúc ${fmtTime(feed.next_scan_at)}`);
      s.textContent = parts.join(' · ') + (errs.length ? ' · nguồn đang giới hạn, sẽ thử lại' : '');
    }
    const tab = $('v289OnlineMarket');
    if (tab) {
      const n = (feed.new_count || 0) + (feed.updates || []).length;
      let dot = tab.querySelector('.vml-tab-count');
      if (n && !dot) { dot = el('span', 'vml-tab-count'); tab.appendChild(dot); }
      if (dot) { dot.textContent = n > 99 ? '99+' : String(n); dot.hidden = !n; }
    }
  }

  function renderUpdates() {
    const host = $('vmlUpdates'); if (!host || !feed) return;
    const list = feed.updates || [];
    host.hidden = !list.length;
    host.replaceChildren();
    if (!list.length) return;
    const head = el('div', 'vml-section-head');
    head.append(el('strong', '', `↻ ${list.length} giọng đã cài có bản mới`), el('small', '', 'Tác giả đã sửa model. Cập nhật sẽ tải bản mới và kiểm tra lại bằng WAV thật.'));
    host.appendChild(head);
    list.forEach(u => {
      const row = el('div', 'vml-update');
      const copy = el('div', 'vml-update-copy');
      copy.append(el('strong', '', u.name || u.voice_id), el('small', '', `${u.repo} · ${String(u.from_revision).slice(0, 7)} → ${String(u.to_revision).slice(0, 7)}${u.download_bytes ? ' · ' + fmtBytes(u.download_bytes) : ''}`));
      const btn = el('button', 'primary-button compact', 'Cập nhật'); btn.type = 'button';
      btn.addEventListener('click', () => applyUpdate(u, btn, row));
      row.append(copy, btn); host.appendChild(row);
    });
  }

  function renderFresh() {
    const host = $('vmlFreshList'); const section = $('vmlFresh'); if (!host || !feed) return;
    const rows = feed.fresh || [];
    section.hidden = !rows.length;
    const market = L.onlineMarket; if (!market) return;
    rows.forEach(row => market.renderRepo(row, host));
  }

  async function applyUpdate(u, btn, row) {
    if (!confirm(`Cập nhật "${u.name}" lên bản mới?\nLUNA sẽ tải lại model và kiểm tra bằng WAV thật.`)) return;
    btn.disabled = true; btn.textContent = 'Đang chuẩn bị…';
    try {
      const r = await L.call('voice_online_apply_update', u.voice_id);
      if (!r.ok) throw new Error(r.error || 'Không cập nhật được.');
      if (r.job_id) { btn.textContent = 'Đang cập nhật…'; L.onlineMarket?.pollInstall(r.job_id, btn, row); }
      else { btn.textContent = '✓ Đã cập nhật'; L.voiceLibraryRefresh?.(); }
      feed.updates = (feed.updates || []).filter(x => x.voice_id !== u.voice_id); renderStatus();
    } catch (e) { btn.disabled = false; btn.textContent = 'Thử lại'; L.toast?.(e.message || String(e), 'error', 6000); }
  }

  async function refresh() {
    try {
      const r = await L.call('voice_online_feed');
      if (!r || !r.ok) return;
      feed = r;
      if (mount()) { renderStatus(); renderUpdates(); renderFresh(); }
    } catch (_) {}
    schedule();
  }
  async function scanNow() {
    const b = $('vmlScan'); if (b) b.disabled = true;
    try { const r = await L.call('voice_online_check_now'); if (r?.ok) { feed = { ...r, scanning: 'feed' }; renderStatus(); } }
    finally { setTimeout(() => { if (b) b.disabled = false; }, 4000); schedule(1500); }
  }
  function schedule(ms) {
    clearTimeout(timer);
    const storeVisible = !!document.querySelector('[data-view-panel="voice-store"].active');
    const wait = ms || (feed?.scanning ? 3000 : storeVisible ? 60000 : 300000);
    timer = setTimeout(() => { if (!document.hidden) refresh(); else schedule(); }, wait);
  }

  async function init() {
    try { await L.waitForBridge?.(); } catch (_) { return; }
    let tries = 0;
    const wait = setInterval(() => { tries++; if (mount() || tries > 150) { clearInterval(wait); refresh(); } }, 200);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && mounted) refresh(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();
