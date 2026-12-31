/* LUNA · Clone Mạnh nhất (Qwen3-TTS 1.7B). Chỉ tải model khi người dùng chủ động bấm. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};
  const $ = (id) => document.getElementById(id);
  const S = { status: null, job: '', timer: null, busy: false };

  function el(tag, cls, html) { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; }
  const lang = () => ($('voiceCloneLanguage')?.value || 'vi');
  const wantId = () => (S.status?.models || []).find((m) => m.model_id === (lang() === 'vi' ? 'beyoru/Qwen3-TTS-12Hz-1.7B-Vi' : 'Qwen/Qwen3-TTS-12Hz-1.7B-Base'));

  function ensureOption() {
    const sel = $('voiceCloneMode');
    if (!sel || sel.querySelector('option[value="max"]')) return sel;
    const o = document.createElement('option'); o.value = 'max'; o.textContent = '💎 Mạnh nhất · Qwen3-TTS 1.7B (tải riêng)';
    sel.appendChild(o);
    sel.addEventListener('change', render);
    $('voiceCloneLanguage')?.addEventListener('change', render);
    return sel;
  }

  function ensureCard() {
    let card = $('cloneMaxCard');
    if (card) return card;
    const host = document.querySelector('.voice-clone-mode');
    if (!host) return null;
    card = el('div', 'clone-max-card');
    card.id = 'cloneMaxCard';
    card.innerHTML = `
      <div class="cmx-head"><span class="cmx-gem">💎</span><div><b>Clone Mạnh nhất</b><small id="cmxSub">Qwen3-TTS 1.7B · độ giống và cảm xúc cao nhất</small></div><span class="cmx-badge" id="cmxBadge">—</span></div>
      <p class="cmx-note" id="cmxNote"></p>
      <div class="cmx-bar" id="cmxBarWrap" hidden><i id="cmxBar"></i></div>
      <div class="cmx-row"><span class="cmx-msg" id="cmxMsg"></span>
        <button type="button" class="cmx-btn" id="cmxDownload">Tải model Mạnh nhất</button>
        <button type="button" class="cmx-link" id="cmxDelete" hidden>Xóa model (giải phóng ổ đĩa)</button></div>`;
    host.insertAdjacentElement('afterend', card);
    $('cmxDownload').addEventListener('click', download);
    $('cmxDelete').addEventListener('click', remove);
    return card;
  }

  function render() {
    const sel = ensureOption(); const card = ensureCard();
    if (!sel || !card) return;
    const st = S.status; const model = wantId();
    const chosen = sel.value === 'max';
    card.classList.toggle('chosen', chosen);
    card.hidden = !st;
    if (!st) return;
    const hw = st.hardware || {};
    const badge = $('cmxBadge'); badge.textContent = hw.label || '';
    badge.dataset.level = hw.level || '';
    const size = model ? `${model.size_gb} GB` : '~4.7 GB';
    $('cmxSub').textContent = `Qwen3-TTS 1.7B${lang() === 'vi' ? ' · tinh chỉnh tiếng Việt' : ''} · dung lượng ${size}`;
    const downloading = !!S.job;
    const ready = !!model?.downloaded;
    $('cmxNote').textContent = ready
      ? 'Đã tải xong. Chọn “💎 Mạnh nhất” ở Cách Clone để dùng. Dán đúng lời trong file mẫu sẽ cho độ giống cao nhất.'
      : (hw.note || '') + (hw.disk_ok === false ? ` Ổ đĩa chỉ còn ${hw.free_gb} GB trống.` : '');
    const btn = $('cmxDownload');
    btn.hidden = ready;
    btn.disabled = downloading || !hw.allowed || hw.disk_ok === false || !st.engine_ready;
    btn.textContent = downloading ? 'Đang tải…' : (model && model.on_disk_gb > 0.05 ? `Tải tiếp (${model.on_disk_gb}/${model.size_gb} GB)` : `Tải model Mạnh nhất · ${size}`);
    if (!st.engine_ready && !ready) $('cmxMsg').textContent = 'Cài bộ Clone trước, rồi tải model này.';
    else if (!downloading && !S.busy) $('cmxMsg').textContent = ready ? '✓ Sẵn sàng' : (chosen ? 'Cần tải model trước khi Clone ở chế độ này.' : 'Không bắt buộc · chỉ tải khi bạn muốn.');
    $('cmxDelete').hidden = !ready || downloading;
    $('cmxBarWrap').hidden = !downloading;
  }

  async function refresh() {
    try {
      const r = await L.call('voice_clone_max_status', lang());
      if (!r.ok) return;
      S.status = r;
      if (r.active_job_id && !S.job) poll(r.active_job_id);
      render();
    } catch (_e) { /* bridge chưa sẵn sàng: lần sau thử lại */ }
  }

  function poll(jobId) {
    S.job = jobId; clearInterval(S.timer);
    const tick = async () => {
      let r;
      try { r = await L.call('voice_clone_engine_job_status', S.job); } catch (_e) { return; }
      if (!r || !r.ok) return;
      const pct = Math.max(0, Math.min(100, Number(r.progress || 0)));
      const bar = $('cmxBar'); if (bar) bar.style.width = pct + '%';
      const msg = $('cmxMsg'); if (msg) msg.textContent = r.message || `Đang tải… ${pct}%`;
      if (['COMPLETED', 'FAILED', 'CANCELLED'].includes(r.status)) {
        clearInterval(S.timer); S.timer = null; S.job = '';
        if (r.status === 'COMPLETED') { L.toast?.('Đã tải xong model Clone Mạnh nhất.', 'success'); const sel = $('voiceCloneMode'); if (sel) { sel.value = 'max'; sel.dispatchEvent(new Event('change', { bubbles: true })); } }
        else L.toast?.(r.error || 'Tải model chưa xong. Bấm Tải tiếp để tiếp tục từ phần đã tải.', 'error', 6000);
        await refresh();
      }
    };
    S.timer = setInterval(tick, 1200); tick(); render();
  }

  async function download() {
    const model = wantId(); if (!model) return;
    if (!confirm(`Tải model Clone Mạnh nhất (${model.size_gb} GB) từ Hugging Face?\nChỉ cần tải một lần; bị ngắt mạng thì lần sau tải tiếp phần còn lại.`)) return;
    S.busy = true; $('cmxMsg').textContent = 'Đang bắt đầu tải…';
    try {
      const r = await L.call('voice_clone_max_download', model.model_id);
      if (!r.ok) { L.toast?.(r.error || 'Không tải được model.', 'error', 6000); return; }
      S.status = r;
      if (r.job_id) poll(r.job_id); else render();
    } finally { S.busy = false; render(); }
  }

  async function remove() {
    const model = wantId(); if (!model) return;
    if (!confirm(`Xóa model Clone Mạnh nhất (${model.size_gb} GB) khỏi máy?\nCác giọng đã clone bằng chế độ này sẽ cần tải lại model để dùng tiếp.`)) return;
    const r = await L.call('voice_clone_max_delete', model.model_id);
    if (!r.ok) return L.toast?.(r.error || 'Không xóa được model.', 'error');
    S.status = r; L.toast?.('Đã xóa model, giải phóng ổ đĩa.', 'success');
    const sel = $('voiceCloneMode'); if (sel && sel.value === 'max') { sel.value = 'auto'; sel.dispatchEvent(new Event('change', { bubbles: true })); }
    render();
  }

  function init() {
    if (!ensureOption()) return;
    ensureCard(); render();
    const go = () => { if (document.querySelector('#voiceCloneMode') && document.querySelector('.voice-clone-mode')?.offsetParent !== null) refresh(); };
    document.addEventListener('click', (e) => { if (e.target.closest?.('#voiceModeClone,[data-voice-mode="clone"],.nav-item[data-view="voice"]')) setTimeout(go, 400); });
    setTimeout(refresh, 1500);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
