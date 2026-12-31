/* LUNA Studio — bố cục một màn hình cho trang Tạo audio.
   Chỉ sắp xếp lại các khối đang có (giữ nguyên ID và mọi xử lý cũ):
   trình soạn ở giữa · Lịch sử bên phải · thanh tạo audio cố định ở đáy · Sáng/Tối. */
(() => {
  'use strict';
  const L = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const THEME_KEY = 'luna_studio_theme_v1';
  const MODES = [
    { id: 'voiceModeSingle', label: 'Một giọng', icon: '◉', start: 'voiceQuickStart' },
    { id: 'voiceModeMulti', label: 'Nhiều người', icon: '◎', start: 'voiceMultiStart' },
    { id: 'voiceModeMultilingual', label: 'Đa ngôn ngữ', icon: '◍', start: 'v24MultilingualStart' },
    { id: 'voiceModeClone', label: 'Clone giọng', icon: '✧', start: '' },
  ];
  let root, dock, chipName, chipMeta, genBtn, genLabel, genFill, hint, counter, picker, pickerList, pickerSearch, styleSel, built = false;
  let voices = [];

  /* ---------------- Dựng khung ---------------- */
  function ready() {
    return $('voiceSourceSection') && $('voiceQuickStart') && $('projectAudioPanel') && document.querySelector('[data-view-panel="voice"]');
  }

  function build() {
    if (built || !ready()) return built;
    const view = document.querySelector('[data-view-panel="voice"]');
    root = el('div', 'lms'); root.id = 'lunaStudio';
    root.dataset.theme = localStorage.getItem(THEME_KEY) === 'light' ? 'light' : 'dark';
    const holder = el('div', 'lms-holder'); holder.hidden = true; // nơi cất các khối cũ không hiển thị

    // Thanh trên: tiêu đề + chế độ + công cụ
    const top = el('header', 'lms-top');
    const titleWrap = el('div', 'lms-title');
    titleWrap.append(el('h1', '', 'Tạo audio'));
    const tabs = el('div', 'lms-tabs'); tabs.setAttribute('role', 'tablist');
    MODES.forEach(m => {
      const b = el('button', 'lms-tab'); b.type = 'button'; b.dataset.mode = m.id; b.setAttribute('role', 'tab');
      b.append(el('span', 'lms-tab-ico', m.icon), el('span', '', m.label));
      b.addEventListener('click', () => { $(m.id)?.click(); requestAnimationFrame(syncMode); });
      tabs.appendChild(b);
    });
    const tools = el('div', 'lms-tools');
    const batchBtn = toolButton('▤', 'Tạo hàng loạt');
    const folderBtn = toolButton('▭', 'Thư mục lưu');
    const themeBtn = toolButton('', 'Sáng / Tối'); themeBtn.classList.add('lms-theme');
    themeBtn.addEventListener('click', () => { root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light'; localStorage.setItem(THEME_KEY, root.dataset.theme); });
    tools.append(batchBtn, folderBtn, themeBtn);
    top.append(titleWrap, tabs, tools);

    // Popover: hàng loạt + thư mục lưu (dời khối cũ vào)
    const batchPop = popover(batchBtn, 'Tạo hàng loạt');
    const batch = $('voiceBatch014'); if (batch) { batch.open = true; batchPop.body.appendChild(batch); }
    const folderPop = popover(folderBtn, 'Thư mục lưu audio');
    const out = $('voiceOutputSettings'); if (out) folderPop.body.appendChild(out);
    const prov = document.querySelector('[data-view-panel="voice"] .pro-voice-provider'); if (prov) folderPop.body.appendChild(prov);

    // Thân: cột soạn thảo + cột lịch sử
    const body = el('div', 'lms-body');
    const main = el('main', 'lms-main');
    const source = $('voiceSourceSection');
    main.appendChild(source);
    decorateEditor(source);
    ['voiceMultiPanel', 'voiceMultilingualPanel', 'voiceClonePanel'].forEach(id => { const p = $(id); if (p) main.appendChild(p); });
    const side = el('aside', 'lms-side');
    const latest = el('section', 'lms-latest'); latest.id = 'lmsLatest';
    latest.append(el('span', 'lms-side-label', 'Vừa tạo'));
    ['voiceQuickAudio', 'voiceQuickResult'].forEach(id => { const n = $(id); if (n) latest.appendChild(n); });
    const history = $('projectAudioPanel');
    const h2 = history.querySelector('.pro-section-head h2'); if (h2) h2.textContent = 'Lịch sử';
    side.append(latest, history);
    body.append(main, side);

    // Thanh tạo audio ở đáy
    dock = el('footer', 'lms-dock');
    const chip = el('button', 'lms-chip'); chip.type = 'button'; chip.setAttribute('aria-haspopup', 'listbox');
    const avatar = el('span', 'lms-avatar', 'V');
    const chipText = el('span', 'lms-chip-text'); chipName = el('strong', '', 'Chọn giọng'); chipMeta = el('small', '', '');
    chipText.append(chipName, chipMeta);
    chip.append(avatar, chipText, el('span', 'lms-caret', '▾'));
    const play = el('button', 'lms-round', '▶'); play.type = 'button'; play.title = 'Nghe thử giọng';
    play.addEventListener('click', () => { const b = $('voicePreviewButton'); if (b && !b.disabled) b.click(); else L.toast?.('Giọng này cần tải trong Kho giọng trước khi nghe thử.', 'info'); });
    styleSel = el('select', 'lms-select'); styleSel.title = 'Phong cách đọc';
    styleSel.addEventListener('change', () => { const o = $('voicePerformancePreset'); if (o) { o.value = styleSel.value; o.dispatchEvent(new Event('change', { bubbles: true })); } });
    hint = el('span', 'lms-hint');
    genBtn = el('button', 'lms-generate'); genBtn.type = 'button';
    genFill = el('span', 'lms-gen-fill'); genLabel = el('span', 'lms-gen-label', 'Tạo audio');
    genBtn.append(genFill, genLabel, el('kbd', '', 'Ctrl ↵'));
    genBtn.addEventListener('click', generate);
    dock.append(chip, play, styleSel, hint, genBtn);
    buildPicker(chip);

    root.append(top, body, dock);
    view.prepend(root);
    // Cất các khối đã được thay thế
    [view.querySelector('.voice-header'), view.querySelector('.voice-mode-bar'), $('v27VoiceSelectedStrip')].forEach(n => { if (n) holder.appendChild(n); });
    const create = $('voiceSingleCreateCard'); if (create) holder.appendChild(create);
    root.appendChild(holder);

    observe();
    syncAll();
    built = true;
    document.body.classList.add('lms-on');
    return true;
  }

  function toolButton(icon, label) { const b = el('button', 'lms-tool', icon); b.type = 'button'; b.title = label; b.setAttribute('aria-label', label); return b; }
  function popover(anchor, title) {
    const pop = el('div', 'lms-pop'); pop.hidden = true;
    const head = el('div', 'lms-pop-head'); head.append(el('strong', '', title));
    const close = el('button', 'lms-round', '×'); close.type = 'button'; close.addEventListener('click', () => { pop.hidden = true; });
    head.appendChild(close);
    const body = el('div', 'lms-pop-body');
    pop.append(head, body);
    anchor.after(pop);
    anchor.addEventListener('click', e => { e.stopPropagation(); document.querySelectorAll('.lms-pop').forEach(p => { if (p !== pop) p.hidden = true; }); pop.hidden = !pop.hidden; });
    pop.addEventListener('click', e => e.stopPropagation());
    document.addEventListener('click', () => { pop.hidden = true; });
    return { pop, body };
  }

  /* ---------------- Trình soạn ---------------- */
  function decorateEditor(source) {
    // Khối đang được dời vào khung chưa gắn vào trang: tìm trong chính khối, không dùng getElementById.
    const ta = source.querySelector('#voicePasteText'); if (!ta) return;
    ta.placeholder = 'Dán hoặc kéo thả văn bản vào đây…';
    const foot = el('div', 'lms-editor-foot');
    counter = el('span', 'lms-counter', '0 ký tự');
    const sample = el('button', 'lms-link', '✦ Thử câu mẫu'); sample.type = 'button';
    sample.addEventListener('click', () => {
      if (ta.value.trim() && !confirm('Thay văn bản hiện tại bằng câu mẫu?')) return;
      const vi = /vi|việt/i.test(chipMeta?.textContent || '') || !/en|anh|english/i.test(chipMeta?.textContent || '');
      ta.value = vi ? 'Xin chào! Đây là LUNA Voice Studio. Chỉ cần dán văn bản, chọn giọng đọc yêu thích và bấm Tạo audio, bạn sẽ có ngay một bản thu tự nhiên, rõ ràng.' : 'Hello! This is LUNA Voice Studio. Paste your text, pick a voice you love, and press Generate to get a natural, clear recording in seconds.';
      ta.dispatchEvent(new Event('input', { bubbles: true })); ta.focus();
    });
    const file = el('button', 'lms-link', '⇪ Mở file'); file.type = 'button';
    file.addEventListener('click', () => { document.querySelector('[data-voice-source="file"]')?.click(); $('voiceChooseTextFile')?.click(); });
    const clear = el('button', 'lms-link', 'Xóa'); clear.type = 'button';
    clear.addEventListener('click', () => { if (!ta.value) return; ta.value = ''; ta.dispatchEvent(new Event('input', { bubbles: true })); ta.focus(); });
    foot.append(counter, el('span', 'lms-spacer'), sample, file, clear);
    source.appendChild(foot);
    ta.addEventListener('input', updateCounter);

    // Kéo thả file văn bản vào trình soạn
    const zone = source;
    zone.addEventListener('dragover', e => { if ([...(e.dataTransfer?.types || [])].includes('Files')) { zone.classList.add('lms-drop'); } });
    zone.addEventListener('dragleave', e => { if (!zone.contains(e.relatedTarget)) zone.classList.remove('lms-drop'); });
    zone.addEventListener('drop', async e => {
      zone.classList.remove('lms-drop');
      const files = [...(e.dataTransfer?.files || [])].filter(f => /\.(txt|srt|vtt|md)$/i.test(f.name));
      if (!files.length) { L.toast?.('Hãy thả file TXT, SRT, VTT hoặc MD.', 'info'); return; }
      if (files.length > 1) { L.toast?.('Nhiều file: dùng nút Tạo hàng loạt ở góc trên.', 'info'); document.querySelector('.lms-tools .lms-tool')?.click(); return; }
      const f = files[0];
      if (f.size > 8 * 1024 * 1024) { L.toast?.('File lớn hơn 8 MB.', 'error'); return; }
      let text = await f.text();
      if (/\.(srt|vtt)$/i.test(f.name)) text = cleanCaptions(text);
      document.querySelector('[data-voice-source="paste"]')?.click();
      ta.value = text.trim(); ta.dispatchEvent(new Event('input', { bubbles: true }));
      L.toast?.(`Đã nhập ${f.name}`, 'success');
    });
  }
  function cleanCaptions(text) {
    return text.replace(/\r/g, '').split('\n').map(s => s.trim())
      .filter(s => s && s.toUpperCase() !== 'WEBVTT' && !/^\d+$/.test(s) && !s.includes('-->') && !/^(NOTE|STYLE|REGION)\b/i.test(s))
      .map(s => s.replace(/<[^>]+>/g, '')).join('\n');
  }
  function updateCounter() {
    const ta = $('voicePasteText'); if (!counter || !ta) return;
    const n = ta.value.trim().length;
    const sec = Math.round(n / 15);
    const dur = sec < 60 ? `~${sec} giây` : `~${Math.floor(sec / 60)} phút ${sec % 60} giây`;
    counter.textContent = n ? `${n.toLocaleString('vi-VN')} ký tự · ${dur}` : '0 ký tự';
  }

  /* ---------------- Chọn giọng nhanh ---------------- */
  function buildPicker(chip) {
    picker = el('div', 'lms-picker'); picker.hidden = true; picker.setAttribute('role', 'listbox');
    pickerSearch = el('input', 'lms-picker-search'); pickerSearch.type = 'search'; pickerSearch.placeholder = 'Tìm giọng…';
    pickerList = el('div', 'lms-picker-list');
    const more = el('button', 'lms-link', 'Mở Kho giọng →'); more.type = 'button';
    more.addEventListener('click', () => { picker.hidden = true; L.navigate?.('voice-store'); });
    picker.append(pickerSearch, pickerList, more);
    chip.after(picker);
    chip.addEventListener('click', async e => { e.stopPropagation(); picker.hidden = !picker.hidden; if (!picker.hidden) { await loadVoices(); renderPicker(); pickerSearch.focus(); } });
    picker.addEventListener('click', e => e.stopPropagation());
    document.addEventListener('click', () => { picker.hidden = true; });
    pickerSearch.addEventListener('input', renderPicker);
    pickerSearch.addEventListener('keydown', e => { if (e.key === 'Escape') picker.hidden = true; if (e.key === 'Enter') pickerList.querySelector('button')?.click(); });
  }
  async function loadVoices() {
    try {
      const r = await L.call('voice_catalog', { provider_id: 'luna_voice', availability: 'all', collection: 'all' });
      if (r?.ok) voices = (r.allVoices || r.voices || []).filter(v => v.installed);
    } catch (_) {}
  }
  // Giọng mới (tải về hoặc vừa clone xong) xuất hiện ngay trong ô chọn giọng.
  window.addEventListener('luna:voice-catalog', e => { const list = (e.detail?.allVoices || e.detail?.voices || []).filter(v => v.installed); if (e.detail?.provider?.provider_id === 'luna_voice' && list.length) voices = list; });
  function renderPicker() {
    const q = (pickerSearch.value || '').toLowerCase();
    const current = ($('voiceSelectedName')?.textContent || '').trim();
    pickerList.replaceChildren();
    const rows = voices.filter(v => !q || `${v.name} ${v.locale} ${v.language} ${v.gender}`.toLowerCase().includes(q))
      .sort((a, b) => (b.favorite ? 1 : 0) - (a.favorite ? 1 : 0) || String(a.name).localeCompare(String(b.name), 'vi'));
    if (!rows.length) { pickerList.appendChild(el('div', 'lms-empty', voices.length ? 'Không thấy giọng phù hợp' : 'Chưa có giọng đã tải')); return; }
    rows.slice(0, 80).forEach(v => {
      const b = el('button', 'lms-voice' + (v.name === current ? ' on' : '')); b.type = 'button';
      b.append(el('span', 'lms-avatar', (v.name || 'V').trim().charAt(0).toUpperCase()));
      const t = el('span', 'lms-chip-text'); t.append(el('strong', '', v.name), el('small', '', [v.is_clone ? 'Giọng của tôi' : '', v.locale || v.language, v.gender].filter(Boolean).join(' · ')));
      b.appendChild(t);
      if (v.favorite) b.appendChild(el('span', 'lms-fav', '♥'));
      b.addEventListener('click', async () => { picker.hidden = true; const ok = await L.voiceSelectById?.(v.voice_id); if (!ok) L.toast?.('Không chọn được giọng này.', 'error'); syncAll(); });
      pickerList.appendChild(b);
    });
  }

  /* ---------------- Tạo audio ---------------- */
  function currentMode() { return MODES.find(m => $(m.id)?.classList.contains('active')) || MODES[0]; }
  function generate() {
    const mode = currentMode();
    const btn = mode.start && $(mode.start);
    const ta = $('voicePasteText');
    if (!btn) return;
    if (btn.disabled) {
      if (mode.id === 'voiceModeSingle' && ta && !ta.value.trim() && !document.querySelector('[data-voice-source="file"].active')) {
        ta.focus(); root.querySelector('#voiceSourceSection')?.classList.add('lms-shake');
        setTimeout(() => root.querySelector('#voiceSourceSection')?.classList.remove('lms-shake'), 500);
      }
      L.toast?.(hintText() || 'Chưa sẵn sàng để tạo audio.', 'info');
      return;
    }
    btn.click();
  }
  function hintText() {
    const mode = currentMode();
    if (mode.id === 'voiceModeSingle') return ($('voiceQuickReadyHint')?.textContent || '').trim();
    if (mode.id === 'voiceModeMulti') return ($('v015StartHint')?.textContent || '').trim();
    return '';
  }

  /* ---------------- Đồng bộ trạng thái ---------------- */
  function syncMode() {
    const mode = currentMode();
    root.querySelectorAll('.lms-tab').forEach(t => { const on = t.dataset.mode === mode.id; t.classList.toggle('on', on); t.setAttribute('aria-selected', on); });
    root.dataset.mode = mode.id.replace('voiceMode', '').toLowerCase();
    dock.hidden = mode.id === 'voiceModeClone';
  }
  let warmedKey = '';
  function warmSelected() {
    const ref = L.voiceSelectedRef?.();
    if (!ref || !ref.voice_id || !ref.installed) return;
    const key = ref.provider + '|' + ref.voice_id;
    if (key === warmedKey) return;
    warmedKey = key;
    L.call('voice_warm', ref.provider, ref.voice_id).catch(() => {});
  }
  function syncVoice() {
    warmSelected();
    const name = ($('voiceSelectedName')?.textContent || '').trim();
    const meta = ($('voiceSelectedMeta')?.textContent || '').trim();
    const none = !name || /chưa chọn/i.test(name);
    chipName.textContent = none ? 'Chọn giọng' : name;
    chipMeta.textContent = none ? 'Bấm để chọn' : meta.split('·').slice(0, 2).join('·').trim();
    dock.querySelector('.lms-avatar').textContent = none ? '+' : name.charAt(0).toUpperCase();
  }
  function syncStyle() {
    const o = $('voicePerformancePreset'); if (!o || !styleSel) return;
    const key = [...o.options].map(x => x.value + x.textContent).join('|');
    if (styleSel.dataset.key !== key) { styleSel.dataset.key = key; styleSel.replaceChildren(...[...o.options].map(x => { const n = document.createElement('option'); n.value = x.value; n.textContent = x.textContent; return n; })); }
    styleSel.value = o.value;
    styleSel.hidden = !o.options.length || currentMode().id !== 'voiceModeSingle';
  }
  const tx = s => (L.i18n ? L.i18n.t(s) : s);
  function syncProgress() {
    const mode = currentMode();
    const map = { voiceModeSingle: ['voiceQuickProgress', 'voiceQuickBar', 'voiceQuickText'], voiceModeMulti: ['voiceMultiProgress', 'voiceMultiBar', 'voiceMultiText'], voiceModeMultilingual: ['v24MultilingualProgress', 'v24MultilingualBar', 'v24MultilingualText'] }[mode.id];
    const btn = mode.start && $(mode.start);
    let busy = false, pct = 0, text = '';
    if (map) {
      const box = $(map[0]);
      busy = !!box && !box.hidden;
      pct = parseFloat(($(map[1])?.style.width || '0').replace('%', '')) || 0;
      text = ($(map[2])?.textContent || '').trim();
    }
    const status = ($('voiceQuickStatus')?.textContent || '').trim().toUpperCase();
    if (mode.id === 'voiceModeSingle' && /HOÀN THÀNH|LỖI|THẤT BẠI|FAILED|COMPLETED|ERROR/.test(status)) busy = false;
    genBtn.classList.toggle('busy', busy);
    document.body.classList.toggle('lm-generating', busy);
    genFill.style.width = busy ? `${Math.max(4, Math.min(100, pct))}%` : '0';
    { const lbl = busy ? (text || tx('Đang tạo…')) : tx('Tạo audio'); if (genLabel.textContent !== lbl) genLabel.textContent = lbl; }
    genBtn.classList.toggle('not-ready', !!btn?.disabled && !busy);
    { const h = (!busy && btn?.disabled) ? hintText() : ''; if (hint.textContent !== h) hint.textContent = h; }
    // Kết quả mới nhất
    const failed = mode.id === 'voiceModeSingle' && /THẤT BẠI|LỖI|FAILED|ERROR/.test(status);
    let resume = $('lmsResume');
    if (failed && !resume) {
      resume = el('button', 'lms-resume', '↻ Tạo tiếp phần còn thiếu'); resume.id = 'lmsResume'; resume.type = 'button';
      resume.addEventListener('click', async () => { resume.disabled = true; try { await L.voiceQuickResume?.(); } finally { resume.disabled = false; } });
      dock.insertBefore(resume, genBtn);
    }
    if (resume) resume.hidden = !failed || busy;
    const latest = $('lmsLatest');
    if (latest) latest.hidden = !(($('voiceQuickAudio') && !$('voiceQuickAudio').hidden) || ($('voiceQuickResult') && !$('voiceQuickResult').hidden));
  }
  /* Vừa khít vùng nhìn thấy: thanh Tạo audio luôn nằm trọn trong cửa sổ, không bị thanh trạng thái che. */
  let fitHost = null, fitRO = null;
  function fit() {
    if (!root || !root.isConnected || root.offsetParent === null) return;
    if (!fitHost) {
      // Lấy vùng cuộn NGOÀI CÙNG (vùng nội dung chính có chiều cao cố định), không lấy khối con tự giãn theo nội dung.
      let p = root.parentElement, found = null;
      while (p && p !== document.body) { if (/(auto|scroll|hidden)/.test(getComputedStyle(p).overflowY)) found = p; p = p.parentElement; }
      fitHost = found || document.documentElement;
      try { fitRO = new ResizeObserver(() => requestAnimationFrame(fit)); fitRO.observe(fitHost); } catch (_) {}
    }
    const wide = window.innerWidth > 1100;
    const hostRect = fitHost === document.documentElement ? { top: 0 } : fitHost.getBoundingClientRect();
    const top = root.getBoundingClientRect().top - hostRect.top + (fitHost.scrollTop || 0);
    // Trừ đệm dưới của mọi khung bao quanh để trang ngoài không còn cuộn thừa.
    let pad = 0; for (let p = root.parentElement; p; p = p.parentElement) { pad += parseFloat(getComputedStyle(p).paddingBottom) || 0; if (p === fitHost) break; }
    const h = Math.floor((fitHost.clientHeight || window.innerHeight) - top - pad - 2);
    const on = wide && h >= 480;
    root.classList.toggle('lms-fit', on);
    if (on) root.style.setProperty('--lms-h', h + 'px'); else root.style.removeProperty('--lms-h');
  }
  window.addEventListener('resize', () => requestAnimationFrame(fit));
  function syncAll() { if (!dock) return; syncMode(); syncVoice(); syncStyle(); syncProgress(); updateCounter(); fit(); }

  function observe() {
    let queued = false;
    const tick = () => { if (queued) return; queued = true; requestAnimationFrame(() => { queued = false; syncAll(); }); };
    const ids = ['voiceSelectedName', 'voiceSelectedMeta', 'voiceQuickStart', 'voiceQuickReadyHint', 'voiceQuickProgress', 'voiceQuickBar', 'voiceQuickText', 'voiceQuickStatus', 'voiceQuickAudio', 'voiceQuickResult',
      'voiceModeSingle', 'voiceModeMulti', 'voiceModeMultilingual', 'voiceModeClone', 'voiceMultiStart', 'voiceMultiProgress', 'voiceMultiBar', 'voiceMultiText', 'v015StartHint',
      'v24MultilingualStart', 'v24MultilingualProgress', 'v24MultilingualBar', 'v24MultilingualText', 'voicePerformancePreset'];
    const mo = new MutationObserver(tick);
    ids.forEach(id => { const n = $(id); if (n) mo.observe(n, { attributes: true, childList: true, characterData: true, subtree: true }); });
    $('voicePerformancePreset')?.addEventListener('change', tick);
    document.addEventListener('keydown', e => {
      if (!document.querySelector('[data-view-panel="voice"].active')) return;
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); generate(); }
    });
  }

  window.addEventListener('focus', () => { warmedKey = ''; });
  function init() {
    let tries = 0;
    const timer = setInterval(() => {
      tries++;
      // Chờ các module cũ dời khối xong (Voice Store, dải giọng đã chọn) rồi mới dựng Studio.
      const settled = $('v27VoiceSelectedStrip') || tries > 25;
      if (settled && build()) clearInterval(timer);
      if (tries > 200) clearInterval(timer);
    }, 120);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true }); else init();
})();
