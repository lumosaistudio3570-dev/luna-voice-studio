(() => {
  'use strict';
  const LUNA = window.LUNA = window.LUNA || {};
  const VIEW_FLOW = {
    overview: {steps:[8], label:'Tổng quan', hint:'Không gian sản xuất giọng nói.'},
    'voice-store': {steps:[8], label:'03 · Kho giọng', hint:'Tìm, nghe thử và tải giọng.'},
    collect: {steps:[1,2,3], label:'01–03 · Nguồn → Video → Transcript', hint:'Dán URL, quét metadata, chọn video rồi Thu thập. Transcript PASS sẽ tự vào Library.'},
    library: {steps:[4], label:'04 · Reference Library', hint:'Chọn một hoặc nhiều Reference. Tạo Story khi bạn đã sẵn sàng; dữ liệu nguồn luôn read-only.'},
    story: {steps:[5,6,7], label:'05–07 · Story → Số phần → GPT viết', hint:'Cấu hình số Part, duyệt Outline rồi Writer sẽ viết tuần tự và lưu từng Part ngay khi PASS.'},
    voice: {steps:[8], label:'08 · Voice Studio', hint:'Nghe preview, chọn Voice Profile rồi tạo Voice Parts tuần tự từ Final Story.'},
    production: {steps:[9], label:'09 · Production', hint:'Lập Scene, kiểm tra continuity/timing, quản lý Assets và Subtitle trước khi xuất.'},
    export: {steps:[10], label:'10 · Export', hint:'Kiểm tra version nguồn và Export Readiness rồi tạo Production Package sạch cho công cụ dựng.'}
  };
  const ROUTE_ORDER = ['overview','voice-store','voice'];
  let currentView = 'overview';
  let resizeTimer = null;

  function setDevicePolicy() {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      const body = document.body;
      if (!body) return;
      const dpr = Number(window.devicePixelRatio || 1);
      const memory = Number(navigator.deviceMemory || 0);
      const cores = Number(navigator.hardwareConcurrency || 0);
      const lowPower = (memory > 0 && memory <= 4) || (cores > 0 && cores <= 4);
      body.classList.toggle('ux-high-dpi', dpr >= 1.5);
      body.classList.toggle('ux-low-power', lowPower);
      body.dataset.uxViewport = `${Math.round(innerWidth)}x${Math.round(innerHeight)}`;
      body.dataset.uxDpi = dpr.toFixed(2);
    }, 80);
  }

  function updateJourney(view) {
    currentView = VIEW_FLOW[view] ? view : currentView;
    const info = VIEW_FLOW[currentView];
    const currentStep = Math.min(...info.steps);
    const maxStep = Math.max(...info.steps);
    document.querySelectorAll('.journey-step').forEach(button => {
      const step = Number(button.dataset.journeyStep || 0);
      const active = info.steps.includes(step);
      button.classList.toggle('active', active);
      button.classList.toggle('done', step < currentStep);
      button.setAttribute('aria-current', active ? 'step' : 'false');
    });
    document.querySelectorAll('[data-view]').forEach(button => {
      const active = button.dataset.view === currentView;
      button.setAttribute('aria-current', active ? 'page' : 'false');
    });
    const label = document.getElementById('journeyCurrentLabel');
    const hint = document.getElementById('journeyNextHint');
    if (label) label.textContent = info.label;
    if (hint) hint.textContent = info.hint;
    const activeStep = document.querySelector(`.journey-step[data-journey-step="${maxStep}"]`);
    if (!document.body.classList.contains('luna-focused')) activeStep?.scrollIntoView({block:'nearest', inline:'nearest', behavior:document.body.classList.contains('reduced-effects') ? 'auto' : 'smooth'});
  }

  function focusJourneyTarget(button) {
    const tab = button.dataset.journeyStoryTab;
    if (tab) document.querySelector(`[data-story-tab="${CSS.escape(tab)}"]`)?.click();
    const targetId = button.dataset.journeyFocus;
    if (!targetId) return;
    window.setTimeout(() => {
      const target = document.getElementById(targetId);
      if (!target) return;
      target.scrollIntoView({block:'center', behavior:document.body.classList.contains('reduced-effects') ? 'auto' : 'smooth'});
      if (typeof target.focus === 'function') target.focus({preventScroll:true});
    }, 80);
  }

  function bindJourney() {
    document.querySelectorAll('.journey-step').forEach(button => {
      button.addEventListener('click', () => {
        const route = button.dataset.journeyRoute;
        if (!VIEW_FLOW[route]) return;
        LUNA.navigate?.(route);
        if (typeof LUNA.call === 'function') LUNA.call('workspace_save_last_view', route).catch(() => {});
        focusJourneyTarget(button);
      });
    });
  }

  function patchNavigation() {
    if (typeof LUNA.navigate !== 'function' || LUNA.navigate.__p024Wrapped) return;
    const original = LUNA.navigate.bind(LUNA);
    const wrapped = function(view) {
      const result = original(view);
      if (VIEW_FLOW[view]) updateJourney(view);
      window.dispatchEvent(new CustomEvent('luna:product-view-change', {detail:{view}}));
      return result;
    };
    wrapped.__p024Wrapped = true;
    LUNA.navigate = wrapped;
  }

  function syncControlState(root = document) {
    root.querySelectorAll?.('button,input,select,textarea').forEach(control => {
      if (control.disabled) control.setAttribute('aria-disabled','true');
      else control.removeAttribute('aria-disabled');
      const busy = control.classList?.contains('busy') || control.getAttribute('data-busy') === 'true';
      if (busy) control.setAttribute('aria-busy','true');
      else control.removeAttribute('aria-busy');
    });
  }

  function bindStateObserver() {
    const pending=new Set();let raf=0;
    const selector='button,input,select,textarea';
    const enqueue=node=>{if(!(node instanceof HTMLElement))return;if(node.matches(selector))pending.add(node);};
    const observer=new MutationObserver(records=>{
      for(const record of records){if(record.type==='attributes')enqueue(record.target);else for(const node of record.addedNodes){if(!(node instanceof HTMLElement))continue;enqueue(node);node.querySelectorAll(selector).forEach(enqueue);}}
      if(pending.size&&!raf)raf=requestAnimationFrame(()=>{raf=0;for(const el of pending){if(!el.isConnected)continue;if(el.disabled)el.setAttribute('aria-disabled','true');else el.removeAttribute('aria-disabled');if(el.classList.contains('busy')||el.dataset.busy==='true')el.setAttribute('aria-busy','true');else el.removeAttribute('aria-busy');}pending.clear();});
    });
    observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['disabled','class','data-busy']});
    window.addEventListener('beforeunload',()=>{observer.disconnect();if(raf)cancelAnimationFrame(raf);},{once:true});
  }

  function bindKeyboardNavigation() {
    document.addEventListener('keydown', event => {
      if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const index = Number(event.key) - 1;
      if (index < 0 || index >= ROUTE_ORDER.length) return;
      event.preventDefault();
      LUNA.navigate?.(ROUTE_ORDER[index]);
    });
  }

  function labelMainNavigation() {
    document.querySelectorAll('.main-nav [data-view="overview"], .main-nav [data-view="voice"], .main-nav [data-view="voice-store"]').forEach((button, index) => {
      if (!button.getAttribute('aria-label')) {
        const strong = button.querySelector('strong')?.textContent?.trim() || button.dataset.view || 'View';
        button.setAttribute('aria-label', `${strong}${index < 6 ? ` · Alt+${index + 1}` : ''}`);
      }
    });
  }

  function init() {
    patchNavigation();
    bindJourney();
    bindKeyboardNavigation();
    labelMainNavigation();
    syncControlState();
    bindStateObserver();
    setDevicePolicy();
    updateJourney(document.querySelector('[data-view].active')?.dataset.view || 'collect');
    window.addEventListener('resize', setDevicePolicy, {passive:true});
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
})();
