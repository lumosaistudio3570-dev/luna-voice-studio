/* LUNA Ocean Blue: local-only, no additional startup work or simulated percent. */
(() => {
  'use strict';
  const args = new URLSearchParams(location.hash.slice(1));
  if (args.get('luna-voice') !== '1') return;
  const root = document.documentElement;
  const enabled = args.get('welcome') !== '0';
  const english = args.get('lang') === 'en';
  const reduced = args.get('motion') === '0' || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const version = /^(?:\d+\.\d+\.\d+|V3)$/.test(args.get('version') || '') ? args.get('version') : 'V3';
  const text = english ? {
    greetings:['Welcome to LUNA!','Good morning!','Enjoy your midday!','Good afternoon!','Good evening!'],
    wishes:['Wishing you a peaceful and inspiring creative session.','Wishing you a day filled with energy and inspiration.','Wishing you a refreshing and productive midday.','May your ideas find their perfect voice today.','Wishing you a relaxing evening filled with inspiration.'],
    stages:['Preparing your studio…','Connecting to LUNA Core…','Your studio is ready.'], skip:'Skip intro'
  } : {
    greetings:['Chào mừng bạn đến với LUNA!','Chào buổi sáng!','Chào buổi trưa!','Chào buổi chiều!','Chào buổi tối!'],
    wishes:['Chúc bạn những phút giây sáng tạo thật tuyệt vời.','Chúc bạn một ngày tràn đầy năng lượng và cảm hứng.','Chúc bạn một buổi trưa vui vẻ và làm việc hiệu quả.','Chúc bạn biến những ý tưởng tuyệt vời thành giọng nói.','Chúc bạn một buổi tối thư giãn và đầy cảm hứng.'],
    stages:['Đang chuẩn bị giao diện…','Đang kết nối LUNA Core…','Không gian sáng tạo đã sẵn sàng.'], skip:'Bỏ qua'
  };
  let done = !enabled, current = 1, timer, finishTimer, restore = [], bound = false, mountedAt = 0, readyPending = false;
  const byId = id => document.getElementById(id);
  if (enabled) {
    root.dataset.oceanWelcome = 'active';
    root.dataset.oceanMotion = reduced ? 'reduced' : 'full';
    root.dataset.oceanStage = '1';
  }
  function stage(value) {
    if (done || ![1,2,3].includes(value) || value < current) return;
    current = value;
    root.dataset.oceanStage = String(value);
    const label = byId('welcomeStatus');
    if (label) label.textContent = text.stages[value - 1];
  }
  function cleanup() {
    clearTimeout(finishTimer);
    delete root.dataset.oceanWelcome;
    delete root.dataset.oceanMotion;
    delete root.dataset.oceanStage;
    const splash = byId('lunaWelcome');
    if (splash) splash.hidden = true;
    restore.forEach(el => { el.inert = false; }); restore = [];
    document.removeEventListener('keydown', onKey, true);
  }
  function finish(reason) {
    if (done) return;
    if (reason === 'ready') stage(3);
    clearTimeout(timer);
    // Errors, skip and watchdog must never hold the UI hostage.
    if (reason !== 'ready' || reduced || !bound) { done = true; cleanup(); return; }
    if (readyPending) return;
    readyPending = true;
    // A very fast Core gets a short, readable brand reveal, not a fixed loading delay.
    const remaining = Math.max(0, 550 - (performance.now() - mountedAt));
    finishTimer = setTimeout(() => {
      done = true;
      root.dataset.oceanWelcome = 'leaving';
      finishTimer = setTimeout(cleanup, 300);
    }, remaining);
  }
  function onKey(event) {
    if (event.key === 'Escape') { event.preventDefault(); finish('skip'); }
    if (event.key === 'Tab' && !done) { event.preventDefault(); byId('welcomeSkip')?.focus(); }
  }
  function mount() {
    const settings = byId('welcomeSettings'); if (settings) settings.hidden = false;
    if (done) return;
    const splash = byId('lunaWelcome');
    if (!splash) { finish('error'); return; }
    splash.hidden = false;
    const hour = new Date().getHours();
    const slot = hour < 5 ? 0 : hour < 12 ? 1 : hour < 14 ? 2 : hour < 18 ? 3 : 4;
    byId('welcomeGreeting').textContent = text.greetings[slot];
    byId('welcomeWish').textContent = text.wishes[slot];
    byId('welcomeVersion').textContent = version === 'V3' ? version : `V${version}`;
    byId('welcomeSkip').textContent = text.skip + ' →';
    byId('welcomeSkip').addEventListener('click', () => finish('skip'));
    stage(current);
    for (const el of document.body.children) {
      if (el !== splash && el.tagName !== 'SCRIPT' && !el.inert) { el.inert = true; restore.push(el); }
    }
    document.addEventListener('keydown', onKey, true);
    byId('welcomeSkip').focus({preventScroll:true});
    bound = true;
    mountedAt = performance.now();
  }
  // The watchdog releases the overlay, not the underlying application's startup.
  if (enabled) timer = setTimeout(() => finish('timeout'), 15000);
  window.LUNA_WELCOME = Object.freeze({stage, finish});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount, {once:true});
  else mount();
})();
