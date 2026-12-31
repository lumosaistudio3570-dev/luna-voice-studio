(() => {
  const $ = id => document.getElementById(id);
  let built = false;
  let raf = 0;

  function createNavItem() {
    const nav = document.querySelector('.main-nav');
    if (!nav || document.querySelector('[data-view="voice-store"]')) return;
    const voice = nav.querySelector('[data-view="voice"]');
    const btn = document.createElement('button');
    btn.className = 'nav-item shine-control';
    btn.dataset.view = 'voice-store';
    btn.type = 'button';
    btn.title = 'Voice Store · Kho giọng';
    btn.innerHTML = '<span class="nav-icon"><svg viewBox="0 0 24 24"><path d="M5 8h14l-1 12H6L5 8Zm3 0V6a4 4 0 0 1 8 0v2M9 13h6m-6 3h4"/></svg></span><span class="nav-copy"><strong>Kho giọng</strong><small>Khám phá & tải giọng</small></span><span class="nav-index">STORE</span>';
    if (voice?.nextSibling) nav.insertBefore(btn, voice.nextSibling); else nav.appendChild(btn);
    btn.addEventListener('click', () => {
      window.LUNA?.navigate?.('voice-store');
      window.LUNA?.call?.('workspace_save_last_view', 'voice-store').catch(() => {});
      syncStoreMetrics();
    });
  }

  function createStoreView() {
    const workspace = $('workspace');
    const voiceView = document.querySelector('[data-view-panel="voice"]');
    if (!workspace || !voiceView || document.querySelector('[data-view-panel="voice-store"]')) return null;
    const view = document.createElement('section');
    view.className = 'view voice-store-view';
    view.dataset.viewPanel = 'voice-store';
    view.innerHTML = `
      <section class="v27-store-hero">
        <div>
          <div class="v27-store-kicker"><i></i><span>LUNA VOICE MARKETPLACE</span></div>
          <h1>Tìm một giọng khiến câu chuyện <span>có linh hồn.</span></h1>
          <p>Nghe thử và chọn giọng phù hợp.</p>
          <div class="v27-store-toolbar-actions" style="margin-top:16px">
            <button class="primary-button compact" id="v27StoreBrowse" type="button">Khám phá giọng</button>
            <button class="secondary-button compact" id="v27StoreOpenStudio" type="button">Mở Voice Studio</button>
          </div>
        </div>
        <div class="v27-store-metrics">
          <div class="v27-store-metric"><strong id="v27StoreTotal">—</strong><small>Giọng trong catalog</small></div>
          <div class="v27-store-metric"><strong id="v27StoreInstalled">—</strong><small>Đạt kiểm định WAV</small></div>
          <div class="v27-store-metric"><strong id="v27StoreVietnamese">—</strong><small>Giọng Việt hiện có</small></div>
          <div class="v27-store-metric"><strong id="v27StoreFavorites">—</strong><small>Giọng yêu thích</small></div>
        </div>
      </section>
      <div class="v27-store-toolbar">
        <div class="v27-store-tabs" role="tablist" aria-label="Voice Store collections">
          <button class="v27-store-tab active" id="v27StoreDiscover" type="button">✦ Khám phá</button>
          <button class="v27-store-tab" id="v27StoreMyVoices" type="button">✓ Đã tải</button>
          <button class="v27-store-tab" id="v27StoreNotDownloaded" type="button">↓ Kho chưa tải</button>
          <button class="v27-store-tab" id="v27StoreFavoritesTab" type="button">♥ Yêu thích</button>
          <button class="v27-store-tab" id="v27StoreVietnameseTab" type="button">🇻🇳 Tiếng Việt</button>
          <button class="v27-store-tab" id="v27StoreMovieTab" type="button">🎬 Review phim</button>
          <button class="v27-store-tab" id="v27StoreUSTab" type="button">🇺🇸 US Trầm ấm</button>
        </div>
        <div class="v27-store-toolbar-actions">
          <button class="ghost-button compact" id="v27StoreRefresh" type="button">↻ Làm mới</button>
        </div>
      </div>
      <div class="v27-store-layout">
        <div class="v27-store-catalog-slot" id="v27StoreCatalogSlot"></div>
        <aside class="v27-store-preview-slot" id="v27StorePreviewSlot"></aside>
      </div>`;
    workspace.insertBefore(view, voiceView);
    return view;
  }

  function moveVoiceMarketplace() {
    const catalog = document.querySelector('#voiceMainLayout > .voice-catalog-card');
    const preview = document.querySelector('#voiceMainLayout .voice-preview-card');
    const catalogSlot = $('v27StoreCatalogSlot');
    const previewSlot = $('v27StorePreviewSlot');
    if (catalog && catalogSlot) catalogSlot.appendChild(catalog);
    if (preview && previewSlot) previewSlot.appendChild(preview);
  }

  function createStudioVoiceStrip() {
    const voiceView = document.querySelector('[data-view-panel="voice"]');
    const source = $('voiceSourceSection');
    if (!voiceView || !source || $('v27VoiceSelectedStrip')) return;
    const strip = document.createElement('section');
    strip.id = 'v27VoiceSelectedStrip';
    strip.className = 'v27-voice-selected-strip';
    strip.innerHTML = `
      <div class="v27-voice-selected-copy">
        <div class="v27-voice-avatar">V</div>
        <div><strong id="v27StudioVoiceName">Chưa chọn giọng</strong><small id="v27StudioVoiceMeta">Mở Voice Store để nghe thử và chọn giọng.</small></div>
      </div>
      <div class="v27-voice-selected-actions">
        <button class="secondary-button compact" id="v27OpenMyVoices" type="button">Giọng của tôi</button>
        <button class="primary-button compact" id="v27OpenVoiceStore" type="button">Mở Voice Store</button>
      </div>`;
    voiceView.insertBefore(strip, source);
    $('v27OpenVoiceStore')?.addEventListener('click', () => window.LUNA?.navigate?.('voice-store'));
    $('v27OpenMyVoices')?.addEventListener('click', () => { window.LUNA?.navigate?.('voice-store'); setTimeout(() => $('v27StoreMyVoices')?.click(), 20); });
  }

  function setStoreTab(activeId) {
    document.querySelectorAll('.v27-store-tab').forEach(el => el.classList.toggle('active', el.id === activeId));
  }
  function chooseCollection(buttonId, sourceId, availability) {
    setStoreTab(buttonId);
    const source = $(sourceId);
    if (availability != null && $('voiceAvailabilityFilter')) {
      $('voiceAvailabilityFilter').value = availability;
      $('voiceAvailabilityFilter').dispatchEvent(new Event('change', {bubbles:true}));
    }
    source?.click();
    syncStoreMetrics();
  }

  function bindStoreActions() {
    $('v27StoreBrowse')?.addEventListener('click', () => document.querySelector('.voice-catalog-card')?.scrollIntoView({behavior:'smooth',block:'start'}));
    $('v27StoreOpenStudio')?.addEventListener('click', () => window.LUNA?.navigate?.('voice'));
    $('v27StoreDiscover')?.addEventListener('click', () => chooseCollection('v27StoreDiscover','voiceAllVoices','available'));
    $('v27StoreMyVoices')?.addEventListener('click', () => chooseCollection('v27StoreMyVoices','voiceAllVoices','installed'));
    $('v27StoreNotDownloaded')?.addEventListener('click', () => chooseCollection('v27StoreNotDownloaded','voiceAllVoices','downloadable')); 
    $('v27StoreFavoritesTab')?.addEventListener('click', () => chooseCollection('v27StoreFavoritesTab','voiceFavorites',''));
    $('v27StoreVietnameseTab')?.addEventListener('click', () => { setStoreTab('v27StoreVietnameseTab'); $('voiceVietnamese')?.click(); });
    $('v27StoreMovieTab')?.addEventListener('click', () => { setStoreTab('v27StoreMovieTab'); $('voiceMovieReview')?.click(); });
    $('v27StoreUSTab')?.addEventListener('click', () => { setStoreTab('v27StoreUSTab'); $('voiceUSWarmDeep')?.click(); });
    $('v27StoreRefresh')?.addEventListener('click', () => $('voiceRefreshCatalog')?.click());
  }

  function decorateVoiceCards() {
    const grid = $('voiceCatalogGrid');
    if (!grid) return;
    grid.querySelectorAll('.voice-item').forEach(card => {
      if (card.querySelector('.v27-voice-card-actions')) return;
      const actions = document.createElement('div');
      actions.className = 'v27-voice-card-actions';
      const installed = card.classList.contains('is-installed');
      const downloadable = card.classList.contains('is-downloadable') && !installed;
      if (installed) {
        const preview = document.createElement('button');
        preview.type = 'button'; preview.className = 'v27-card-preview'; preview.textContent = '▶ Nghe nhanh';
        preview.addEventListener('click', ev => { ev.stopPropagation(); card.click(); const b=$('voicePreviewButton'); if (b && !b.disabled) b.click(); });
        const use = document.createElement('button');
        use.type = 'button'; use.className = 'v27-card-use'; use.textContent = 'Dùng giọng';
        use.addEventListener('click', ev => { ev.stopPropagation(); card.click(); window.LUNA?.navigate?.('voice'); });
        actions.append(preview,use);
      } else if (downloadable) {
        const download = document.createElement('button');
        download.type='button'; download.className='v27-card-download'; download.textContent=card.dataset.modelPresent==='1'?(card.dataset.qualityState==='FAIL'?'Kiểm định lại':'Kiểm định giọng'):'↓ Tải & kiểm định';download.title=card.dataset.downloadLabel||'Dung lượng chưa xác định';
        download.addEventListener('click', ev => { ev.stopPropagation(); card.click(); const b=$('voiceInstallButton'); if (b && !b.hidden && !b.disabled) b.click(); });
        actions.appendChild(download);
      }
      if (actions.childElementCount) card.appendChild(actions);
    });
  }

  function observeCatalogCards() {
    const grid = $('voiceCatalogGrid');
    if (!grid) return;
    const obs = new MutationObserver(() => requestAnimationFrame(() => { decorateVoiceCards(); syncStoreMetrics(); }));
    obs.observe(grid,{childList:true,subtree:false});
    decorateVoiceCards();
  }

  function syncStoreMetrics() {
    const summary = $('voiceCatalogSummary')?.textContent || '';
    const m = summary.match(/([\d,.]+)\s*\/\s*([\d,.]+)/);
    if ($('v27StoreTotal')) $('v27StoreTotal').textContent = m ? m[2] : (summary.match(/[\d,.]+/)?.[0] || '—');
    const vietnamese = $('voiceLanguageFilter')?.dataset.vietnameseCount; if ($('v27StoreVietnamese') && vietnamese!=null) $('v27StoreVietnamese').textContent=vietnamese;
    const installed = $('voiceCoreInstalled')?.textContent?.match(/[\d,.]+/)?.[0] || '—';
    if ($('v27StoreInstalled')) $('v27StoreInstalled').textContent = installed;
    const fav = summary.match(/♥\s*([\d,.]+)/)?.[1] || '—';
    if ($('v27StoreFavorites')) $('v27StoreFavorites').textContent = fav;
    const name = $('voiceSelectedName')?.textContent || 'Chưa chọn giọng';
    const meta = $('voiceSelectedMeta')?.textContent || 'Mở Voice Store để chọn giọng.';
    if ($('v27StudioVoiceName')) $('v27StudioVoiceName').textContent = name;
    if ($('v27StudioVoiceMeta')) $('v27StudioVoiceMeta').textContent = meta;
  }

  function observeVoiceState() {
    const targets = [$('voiceCatalogSummary'),$('voiceCoreInstalled'),$('voiceSelectedName'),$('voiceSelectedMeta')].filter(Boolean);
    if (!targets.length) return;
    const obs = new MutationObserver(syncStoreMetrics);
    targets.forEach(el => obs.observe(el,{childList:true,subtree:true,characterData:true}));
  }

  function bindTilt() {
    const host = document.querySelector('[data-view-panel="voice-store"]');
    if (!host) return;
    host.addEventListener('pointermove', event => {
      const card = event.target.closest('.voice-item');
      if (!card || document.body.classList.contains('reduced-effects')) return;
      if (raf) cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const r = card.getBoundingClientRect();
        const x = Math.max(0,Math.min(1,(event.clientX-r.left)/Math.max(1,r.width)));
        const y = Math.max(0,Math.min(1,(event.clientY-r.top)/Math.max(1,r.height)));
        card.style.setProperty('--mx', `${Math.round(x*100)}%`);
        card.style.setProperty('--my', `${Math.round(y*100)}%`);
        card.style.setProperty('--ry', `${((x-.5)*4).toFixed(2)}deg`);
        card.style.setProperty('--rx', `${((.5-y)*3).toFixed(2)}deg`);
      });
    }, {passive:true});
    host.addEventListener('pointerout', event => {
      const card = event.target.closest('.voice-item');
      if (card && !card.contains(event.relatedTarget)) { card.style.setProperty('--rx','0deg'); card.style.setProperty('--ry','0deg'); }
    });
  }

  function simplifyVoiceCopy() {
    const head = document.querySelector('.voice-view .voice-header');
    if (!head) return;
    const h1 = head.querySelector('h1');
    const p = head.querySelector('p');
    if (h1) h1.innerHTML = 'Biến kịch bản thành <span>giọng đọc tự nhiên.</span>';
    if (p) p.textContent = 'Chọn nội dung, giọng và phong cách. Studio Mode tự xử lý nhịp, khoảng nghỉ và độ rõ.';
  }

  function attachNavSaveFallback() {
    document.querySelectorAll('[data-view="voice-store"]').forEach(button => {
      if (button.dataset.v27Bound) return;
      button.dataset.v27Bound = '1';
      button.addEventListener('click', () => window.LUNA?.call?.('workspace_save_last_view','voice-store').catch(() => {}));
    });
  }

  function build() {
    if (built) return;
    built = true;
    document.body.classList.add('v27-commercial');
    createNavItem();
    createStoreView();
    moveVoiceMarketplace();
    createStudioVoiceStrip();
    bindStoreActions();
    // No pointer-follow 3D effects in the catalog.
    simplifyVoiceCopy();
    observeVoiceState();
    observeCatalogCards();
    attachNavSaveFallback();
    if ($('versionLabel')) $('versionLabel').textContent = 'UI V27 · Core V26';
    syncStoreMetrics();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build, {once:true}); else build();
  window.addEventListener('pywebviewready', () => { build(); setTimeout(syncStoreMetrics, 400); }, {once:true});
  setTimeout(build, 350);
})();

/* PATCH 005 · Smart catalog controls (all entries, real data, paginated). */
(() => {
  const $=id=>document.getElementById(id), q=(s,r=document)=>r.querySelector(s);
  const ids=['voiceSearch','voiceLanguageFilter','voiceCountryFilter','voiceLocaleFilter','voiceGenderFilter','voiceStyleFilter','voiceAvailabilityFilter','voiceSizeFilter'];
  const safePref=()=>{try{return localStorage.getItem('luna_voice_sort_005')||'recommended';}catch(_){return 'recommended';}};
  function boot(){
    const view=q('[data-view-panel="voice-store"]'), toolbar=q('.v27-store-toolbar');if(!view||!toolbar)return false;if($('v288SmartNav'))return true;
    view.classList.add('v288-smart-store','v288-advanced-open','luna-smart-library');
    // Styles loaded statically before rendering.
    const old=q('.v27-store-tabs',toolbar);if(old)old.hidden=true;
    // Old toolbar IDs must be unique; preserve hidden legacy elements under renamed IDs.
    old?.querySelectorAll('[id]').forEach(b=>{b.id+='Legacy';});
    const nav=document.createElement('div');nav.id='v288SmartNav';nav.className='v288-smart-nav';nav.innerHTML=`
      <button type="button" class="v288-main-tab active" id="v27StoreDiscover" data-mode="all">Tất cả giọng</button>
      <button type="button" class="v288-main-tab" id="v27StoreMyVoices" data-mode="installed">Đã tải</button>
      <button type="button" class="v288-main-tab" id="v27StoreFavoritesTab" data-mode="favorites">♡ Yêu thích</button>
      <button type="button" class="v288-main-tab" id="v288StoreCollections" data-mode="recent">Gần đây</button>
      <button type="button" class="v288-main-tab" id="voiceSweetTab" data-mode="sweet" title="Ứng viên theo metadata, nghe thử để chọn">Nữ dễ thương · gợi ý</button>
      <button type="button" class="v288-main-tab" id="voiceVieNeuTab" data-mode="vieneu">VieNeu</button>
      <button type="button" class="v288-main-tab" id="voiceCloneLibraryTab" data-mode="clone">Giọng clone</button>`;
    toolbar.insertBefore(nav,q('.v27-store-toolbar-actions',toolbar));
    const panel=document.createElement('section');panel.id='v288SmartPanel';panel.className='v288-smart-panel';panel.innerHTML=`<div class="v288-smart-line"><div class="v288-smart-summary"><span class="v288-smart-dot"></span><strong id="v288SmartSummary">Đang tải danh mục…</strong></div><div class="v288-smart-actions"><label class="v288-sort-label"><span>Sắp xếp</span><select id="v288Sort"><option value="recommended">Đề xuất thông minh</option><option value="installed">Sẵn sàng trước</option><option value="recent">Dùng gần đây</option><option value="used">Dùng nhiều</option><option value="lightest">Dung lượng thấp trước</option><option value="heaviest">Dung lượng cao trước</option><option value="quality">Hạng chất lượng có sẵn</option><option value="name">Tên A–Z</option></select></label><button type="button" class="ghost-button compact" id="voiceRefreshSizes">Cập nhật MB</button><button type="button" class="ghost-button compact" id="voiceClearFilters">Xóa bộ lọc</button></div></div><div id="voiceCatalogStates" class="voice-capability-note"></div><div id="voiceVieNeuActions" hidden><p>Chọn bộ giọng phù hợp. Model dùng chung, chỉ tải một lần.</p><details class="v011-legacy"><summary>Bộ VieNeu cũ</summary><div class="v010-actions"><button type="button" class="secondary-button compact" id="voiceVieNeuSize">Kiểm tra dung lượng</button> <button type="button" class="primary-button compact" id="voiceVieNeuSync">Đồng bộ giọng cũ</button> <button type="button" class="secondary-button compact" id="voiceVieNeuVerifyAll">Kiểm định giọng cũ</button></div></details><div class="v010-actions" style="margin-top:12px"><button type="button" class="primary-button compact" id="voiceExpandTurbo">Thêm Turbo 48 kHz</button><button type="button" class="secondary-button compact" id="voiceExpandNano">Thêm Nano nhẹ 24 kHz</button><button type="button" class="secondary-button compact" id="voiceExpandSizes">Cập nhật MB bộ mới</button></div><details style="margin-top:12px"><summary>Thêm giọng của bạn</summary><p>Mẫu WAV 3–8 giây, có quyền sử dụng.</p><div class="v010-actions"><input id="voiceNewRefName" maxlength="100" placeholder="Tên giọng mới" aria-label="Tên giọng mới"><button type="button" class="secondary-button compact" id="voiceNewRef">Chọn file WAV</button></div></details></div><button type="button" class="secondary-button compact" id="voiceSuggestLanguage" hidden></button>`;
    toolbar.insertAdjacentElement('afterend',panel);
    const pager=document.createElement('div');pager.className='voice-library-pager';pager.innerHTML=`<button type="button" class="secondary-button compact" id="voicePagePrev" disabled>‹ Trang trước</button><span id="voicePageInfo" aria-live="polite">Đang tải…</span><button type="button" class="secondary-button compact" id="voicePageNext" disabled>Trang sau ›</button>`;$('voiceCatalogGrid')?.insertAdjacentElement('afterend',pager);
    const sort=$('v288Sort');if([...sort.options].some(o=>o.value===safePref()))sort.value=safePref();sort.addEventListener('change',()=>{try{localStorage.setItem('luna_voice_sort_005',sort.value);}catch(_){}window.LUNA?.voiceLibraryFilter?.(currentCollection);});
    let currentCollection='all';
    function clear(){ids.forEach(id=>{if($(id))$(id).value='';});}
    async function selectMode(mode){clear();$('voiceVieNeuActions').hidden=mode!=='vieneu';currentCollection=['favorites','recent','vieneu','sweet'].includes(mode)?mode:'all';if(mode==='installed')$('voiceAvailabilityFilter').value='installed';nav.querySelectorAll('.v288-main-tab').forEach(b=>b.classList.toggle('active',b.dataset.mode===mode));const provider=mode==='clone'?'luna_clone_hq':'luna_voice';if($('voiceProviderSelect')?.value!==provider){const ok=await window.LUNA?.voiceLibrarySource?.(provider);if(ok===false)return;}currentCollection=['favorites','recent','vieneu','sweet'].includes(mode)?mode:'all';nav.querySelectorAll('.v288-main-tab').forEach(b=>b.classList.toggle('active',b.dataset.mode===mode));await window.LUNA?.voiceLibraryFilter?.(currentCollection);}
    nav.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>selectMode(b.dataset.mode)));
    $('voiceRefreshSizes').onclick=()=>window.LUNA?.voiceVieNeuAction?.('all_sizes');
    $('voiceVieNeuSize').onclick=()=>window.LUNA?.voiceVieNeuAction?.('size');$('voiceVieNeuSync').onclick=()=>window.LUNA?.voiceVieNeuAction?.('presets');$('voiceVieNeuVerifyAll').onclick=()=>window.LUNA?.voiceVieNeuAction?.('verify_all');
    $('voiceExpandTurbo').onclick=()=>window.LUNA?.voiceVieNeuAction?.('expand_turbo');$('voiceExpandNano').onclick=()=>window.LUNA?.voiceVieNeuAction?.('expand_nano');$('voiceExpandSizes').onclick=()=>window.LUNA?.voiceVieNeuAction?.('expand_sizes');$('voiceNewRef').onclick=()=>window.LUNA?.voiceVieNeuAddReference?.($('voiceNewRefName').value);
    $('voiceClearFilters').addEventListener('click',()=>selectMode('all'));
    $('voicePagePrev').onclick=()=>window.LUNA?.voiceLibraryPage?.(-1);$('voicePageNext').onclick=()=>window.LUNA?.voiceLibraryPage?.(1);const top=pager.cloneNode(true);top.querySelectorAll('[id]').forEach(e=>e.id+='Top');$('voiceCatalogGrid')?.insertAdjacentElement('beforebegin',top);$('voicePagePrevTop').onclick=()=>window.LUNA?.voiceLibraryPage?.(-1);$('voicePageNextTop').onclick=()=>window.LUNA?.voiceLibraryPage?.(1);
    $('voiceSuggestLanguage').onclick=()=>{const language=$('voiceSuggestLanguage').dataset.language;if(language){$('voiceLanguageFilter').value=language;window.LUNA?.voiceLibraryFilter?.(currentCollection);}};
    // Retain provider selector, install, preview, and online market controls.
    $('voiceProviderSelect')?.addEventListener('change',()=>{currentCollection='all';nav.querySelectorAll('button').forEach(b=>b.classList.toggle('active',b.dataset.mode===($('voiceProviderSelect').value==='luna_clone_hq'?'clone':'all')));});
    const search=$('voiceSearch');if(search)search.placeholder='Ví dụ: Trung Quốc, nữ Việt Nam, trầm ấm…';
    const quick=q('.voice-featured-row',view);if(quick)quick.classList.add('v288-native-quick-hidden');
    const head=q('.voice-catalog-head h2',view);if(head)head.textContent='Tìm giọng';
    $('voiceTestProvider')?.classList.add('voice-library-advanced');$('voiceSyncCatalog')?.classList.add('voice-library-advanced');
    // Update suggested language and actual use counters on returning from production, not every keystroke.
    let wasOpen=false,visited=false;window.addEventListener('luna:product-view-change',()=>{const open=view.classList.contains('active');if(open&&!wasOpen){if(visited)window.LUNA?.voiceLibraryRefresh?.();else window.LUNA?.voiceLibraryFilter?.(currentCollection);visited=true;}wasOpen=open;});
    return true;
  }
  let tries=0;const timer=setInterval(()=>{if(boot()||++tries>50)clearInterval(timer);},100);if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot,{once:true});else boot();
})();

/* LUNA V28.9 · Infinite Online Voice Market */
(() => {
  const $ = id => document.getElementById(id);
  const q = (sel, root=document) => root.querySelector(sel);
  const qa = (sel, root=document) => [...root.querySelectorAll(sel)];
  const S = {source:'all', category:'all', cursor:'', loading:false, opened:false, observer:null, pendingReset:false, installPolls:new Map()};

  function css(){
    if ($('luna-v289-online-market-css')) return;
    // CSS loaded statically in index.html.
  }
  function call(name,...args){ return window.LUNA?.call ? window.LUNA.call(name,...args) : Promise.reject(new Error('LUNA bridge chưa sẵn sàng.')); }
  function toast(msg,type='info',ms=3600){ if(window.LUNA?.toast) window.LUNA.toast(msg,type,ms); }
  function el(tag, cls='', text=''){ const x=document.createElement(tag); if(cls)x.className=cls; if(text)x.textContent=text; return x; }
  function metric(row){ const n=Number(row.downloads||0); const l=Number(row.likes||0); if(n>0)return `${n.toLocaleString('vi-VN')} lượt tải`; if(l>0)return `${l.toLocaleString('vi-VN')} ★`; return 'Nguồn công khai'; }

  function fixSortDropdown(){
    const select=$('v288Sort'); if(!select || $('v289SortButton')) return;
    select.classList.add('v289-native-sort-hidden');
    const wrap=select.closest('.v288-sort-label'); if(!wrap) return;
    const button=el('button','v289-sort-button'); button.id='v289SortButton'; button.type='button';
    const menu=el('div','v289-sort-menu'); menu.id='v289SortMenu';
    function sync(){ const o=select.selectedOptions?.[0]; button.textContent=(o?.textContent||'Đề xuất')+'  ▾'; qa('button',menu).forEach(b=>b.classList.toggle('active',b.dataset.value===select.value)); }
    [...select.options].forEach(o=>{ const b=el('button','',o.textContent); b.type='button'; b.dataset.value=o.value; b.addEventListener('click',()=>{select.value=o.value; select.dispatchEvent(new Event('change',{bubbles:true})); menu.classList.remove('open'); sync();}); menu.appendChild(b); });
    select.addEventListener('change',sync);button.addEventListener('click',ev=>{ev.stopPropagation();menu.classList.toggle('open');});
    document.addEventListener('click',()=>menu.classList.remove('open'));
    wrap.append(button,menu); sync();
  }

  function build(){
    const nav=$('v288SmartNav'); if(!nav || $('v289OnlineMarket')) return false;
    const online=el('button','v288-main-tab'); online.id='v289OnlineMarket'; online.type='button'; online.dataset.mode='online'; online.textContent='🌐 Online';
    const collections=$('v288StoreCollections'); nav.insertBefore(online,collections||null);
    online.addEventListener('click',openMarket);
    nav.addEventListener('click',ev=>{ const b=ev.target.closest('.v288-main-tab'); if(!b||b.id==='v289OnlineMarket')return; closeMarket(); },true);

    const panel=el('section','v289-market'); panel.id='v289Market'; panel.hidden=true;
    panel.innerHTML=`<div class="v289-market-head"><div><small>LUNA ONLINE VOICE MARKET</small><h2>Kho giọng từ Internet</h2></div><div class="v289-index"><span>Nguồn đã tìm</span><strong id="v289IndexSize">—</strong></div></div><div class="v289-search-row"><input id="v289Search" type="search" placeholder="Tìm: nữ Việt Nam dịu ngọt, nam Mỹ trầm ấm… hoặc dán link GitHub/Hugging Face"><button id="v289SearchButton" type="button" class="primary-button compact">Tìm Online</button></div><div class="v289-source-row" id="v289Sources"></div><div class="v289-category-row" id="v289Categories"></div><div class="v289-market-status" id="v289Status">Mở Online Market để bắt đầu.</div><div class="v289-results" id="v289Results"></div><div class="v289-sentinel" id="v289Sentinel"><button id="v289More" type="button" class="secondary-button compact" hidden>Xem thêm nguồn</button></div>`;
    const smart=$('v288SmartPanel'); smart?.insertAdjacentElement('afterend',panel);
    $('v289SearchButton')?.addEventListener('click',()=>search(true));
    $('v289Search')?.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();search(true);}});
    $('v289More')?.addEventListener('click',()=>search(false)); loadSources(); fixSortDropdown();
    return true;
  }

  function normalLayout(){ return q('.v27-store-layout'); }
  function openMarket(){
    S.opened=true; qa('.v288-main-tab').forEach(b=>b.classList.toggle('active',b.id==='v289OnlineMarket'));
    if($('v289Market'))$('v289Market').hidden=false; if($('v288SmartPanel'))$('v288SmartPanel').hidden=true; if(normalLayout())normalLayout().hidden=true;
    const nativeToolbar=q('.v27-store-catalog-slot'); if(nativeToolbar) nativeToolbar.classList.add('v289-market-hidden');
    if(!$('v289Results')?.children.length) search(true);
  }
  function closeMarket(){
    S.opened=false; if($('v289Market'))$('v289Market').hidden=true; if($('v288SmartPanel'))$('v288SmartPanel').hidden=false; if(normalLayout())normalLayout().hidden=false;
    q('.v27-store-catalog-slot')?.classList.remove('v289-market-hidden');
  }

  async function loadSources(){
    try{
      const r=await call('voice_online_sources'); if(!r.ok)throw new Error(r.error||'Không đọc được nguồn Online.');
      const src=$('v289Sources'), cats=$('v289Categories'); if(src){src.innerHTML=''; (r.sources||[]).forEach(x=>{const b=el('button','v289-chip'+(x.id===S.source?' active':''),x.label);b.type='button';b.dataset.id=x.id;b.addEventListener('click',()=>{S.source=x.id;qa('.v289-chip',src).forEach(c=>c.classList.toggle('active',c===b));search(true);});src.appendChild(b);});}
      if(cats){cats.innerHTML='';(r.categories||[]).forEach(x=>{const b=el('button','v289-category'+(x.id===S.category?' active':''),x.label);b.type='button';b.dataset.id=x.id;b.addEventListener('click',()=>{S.category=x.id;qa('.v289-category',cats).forEach(c=>c.classList.toggle('active',c===b));search(true);});cats.appendChild(b);});}
      if($('v289IndexSize'))$('v289IndexSize').textContent=Number(r.index_size||0).toLocaleString('vi-VN');
    }catch(e){ setStatus(e.message||String(e),'error'); }
  }

  function setStatus(msg,type=''){const s=$('v289Status');if(!s)return;s.textContent=msg||'';s.dataset.type=type;}
  function setupInfinite(){
    const target=$('v289Sentinel'); if(!target||!('IntersectionObserver'in window))return;
    S.observer=new IntersectionObserver(entries=>{if(entries.some(x=>x.isIntersecting)&&S.opened&&S.cursor&&!S.loading)search(false);},{rootMargin:'500px 0px'}); S.observer.observe(target);
  }

  async function search(reset){
    if(S.loading){if(reset)S.pendingReset=true;return;} S.loading=true; if($('v289More'))$('v289More').disabled=true;
    const query=($('v289Search')?.value||'').trim(); if(reset){S.cursor='';$('v289Results').innerHTML='';}
    setStatus(reset?'Đang tìm nguồn giọng công khai…':'Đang tìm thêm giọng…');
    try{
      const r=await call('voice_online_search',{query,source:S.source,category:S.category,cursor:S.cursor,limit:24}); if(!r.ok)throw new Error(r.error||'Tìm Online thất bại.');
      if(S.pendingReset)return; const rows=r.results||[]; if(!reset)$('v289Results').replaceChildren(); rows.forEach(renderRepo); S.cursor=r.next_cursor||''; if($('v289More'))$('v289More').hidden=!S.cursor;
      if($('v289IndexSize'))$('v289IndexSize').textContent=Number(r.index_size||0).toLocaleString('vi-VN');
      const errs=(r.source_errors||[]).map(x=>x.message).filter(Boolean);
      if(rows.length)setStatus(`${rows.length} nguồn mới · ${S.cursor?'bấm Xem thêm để tìm tiếp':'đã hết trang hiện tại'}${errs.length?' · một nguồn đang giới hạn':''}`,errs.length?'warn':'');
      else setStatus(errs[0]||'Chưa tìm thấy kết quả trong trang này. Hãy đổi danh mục hoặc từ khóa.',errs.length?'warn':'');
      if(r.inspect?.voices?.length) openVariants(r.inspect); else if(r.inspect) setStatus(r.inspect.unsupported_reason||'Nguồn chưa có giọng tương thích.','warn');
    }catch(e){setStatus(e.message||String(e),'error');}
    finally{S.loading=false;if($('v289More'))$('v289More').disabled=false;if(S.pendingReset){S.pendingReset=false;search(true);}}
  }

  function renderRepo(row,hostEl){
    const host=hostEl||$('v289Results'); if(!host)return; if(host.querySelector(`[data-candidate-id="${CSS.escape(row.candidate_id)}"]`))return;
    const card=el('article','v289-repo-card'); card.dataset.candidateId=row.candidate_id;
    const top=el('div','v289-repo-top'); const src=el('span','v289-source-badge',row.source_label||row.source||'Online'); const stat=el('span','v289-state'+(row.badge?' vml-badge vml-'+row.badge:''),row.badge==='new'?'✦ Mới':row.badge==='updated'?'↻ Vừa cập nhật':'☁ Online'); top.append(src,stat);
    const h=el('h3','',row.name||row.repo_id); const repo=el('small','v289-repo-id',row.repo_id||'');
    const p=el('p','',row.description||'Nguồn giọng công khai.');
    const meta=el('div','v289-meta'); [row.license?`License: ${row.license}`:'',metric(row)].filter(Boolean).forEach(t=>meta.appendChild(el('span','',t)));
    const tags=el('div','v289-tags'); (row.tags||[]).slice(0,5).forEach(t=>tags.appendChild(el('span','',t)));
    const actions=el('div','v289-card-actions'); const inspect=el('button','secondary-button compact','Kiểm tra & xem giọng'); inspect.type='button'; inspect.addEventListener('click',()=>inspectRepo(row.candidate_id,inspect)); actions.appendChild(inspect);
    card.append(top,h,repo,p,meta,tags,actions); host.appendChild(card);
  }

  async function inspectRepo(id,button){
    const old=button.textContent;button.disabled=true;button.textContent='LUNA đang nhận diện…';
    try{
      const r=await call('voice_online_inspect',id);
      if(!r.ok)throw new Error(r.error||'Không kiểm tra được nguồn.');
      const voices=r.voices||[];
      if(!voices.length){toast(r.unsupported_reason||'Engine này chưa có adapter tự cài an toàn.','info',6200);button.textContent='Chưa hỗ trợ';return;}
      openVariants(r);button.textContent=`Chọn 1 trong ${voices.length} giọng`;
    }catch(e){toast(e.message||String(e),'error',6000);button.textContent=old;}
    finally{if(!button.textContent.includes('Đang tự cài'))button.disabled=false;}
  }

  function ensureVariantModal(){
    if($('v289VariantModal'))return;
    const modal=el('div','v289-modal');modal.id='v289VariantModal'; modal.innerHTML=`<div class="v289-dialog v2810-dialog"><div class="v289-dialog-head"><div><small></small><strong id="v289VariantTitle">Chọn giọng để cài</strong></div><button id="v289VariantClose" type="button">×</button></div><div class="v289-variant-list" id="v289VariantList"></div></div>`;document.body.appendChild(modal);$('v289VariantClose').addEventListener('click',()=>modal.classList.remove('open'));modal.addEventListener('click',e=>{if(e.target===modal)modal.classList.remove('open');});
  }
  function openVariants(r){
    ensureVariantModal(); const list=$('v289VariantList');list.innerHTML='';$('v289VariantTitle').textContent=r.candidate?.repo_id||'Các giọng tìm thấy';
    (r.voices||[]).forEach(v=>{
      const row=el('div','v289-variant v2810-voice-product');
      const copy=el('div','v2810-voice-copy');
      const top=el('div','v2810-voice-title');top.append(el('strong','',v.name||'Voice'));
      const compat=el('span','v2810-ready',v.installed?'✓ Đã kiểm định':v.compatibility==='NEEDS_PREFLIGHT'?'Cần kiểm tra':'Có thể cài');top.append(compat);
      const meta=el('div','v2810-voice-meta');
      [v.engine||v.provider||'Auto',v.language||'',v.gender||'',v.quality||'',v.download_label||'',v.license?'License: '+v.license:''].filter(Boolean).forEach(x=>meta.append(el('span','',x)));
      const auto=el('small','v2810-auto-note',v.installed?'Đã có trong thư viện':'');
      copy.append(top,meta,auto);
      const action=el('button','primary-button compact shine-control',v.installed?'✓ Đã cài':'Cài vào LUNA');action.type='button';action.disabled=!!v.installed;if(!v.installed)action.addEventListener('click',()=>installVariant(v,action,row));
      row.append(copy,action);list.appendChild(row);
    });
    $('v289VariantModal').classList.add('open');
  }

  async function installVariant(v,button,row){
    button.disabled=true;button.textContent='LUNA đang chuẩn bị…';let job='';
    try{const r=await call('voice_online_install',v.variant_id);if(!r.ok)throw new Error(r.error||'Không bắt đầu cài được.');job=r.job_id||''; if(!job&&String(r.status||'').toUpperCase()==='COMPLETED'){if(!r.market_verified)throw new Error('Chưa xác minh được kết quả kiểm định.');button.textContent='✓ Đã có trong thư viện';window.LUNA?.voiceLibraryRefresh?.();return;}if(!job)throw new Error('Không nhận được mã tác vụ.');button.textContent='Đang tự cài…';pollInstall(job,button,row);}
    catch(e){button.disabled=false;button.textContent='Thử lại';toast(e.message||String(e),'error',6000);}
  }
  function pollInstall(job,button,row){
    const old=row.querySelector('.v289-progress');if(old)old.remove();
    const progress=el('div','v289-progress');row.appendChild(progress);
    if(S.installPolls.has(job)){button.textContent='Đang cài cùng tác vụ';button.disabled=false;return;}
    S.installPolls.set(job,true);
    let failures=0;
    const run=async()=>{
      try{
        const r=await call('voice_online_install_status',job);if(!r.ok)throw new Error(r.error||'Không đọc được tiến trình.');failures=0;
        progress.textContent=`${Number(r.progress||0)}% · ${r.message||'Đang kiểm tra'}`;
        const st=String(r.status||'').toUpperCase();
        if(st==='COMPLETED'&&r.market_verified===true){S.installPolls.delete(job);button.textContent='✓ Đã cài & kiểm định';button.disabled=true;progress.classList.add('pass');toast('Giọng đã đạt kiểm định kỹ thuật và vào Thư viện.','success',6000);window.LUNA?.voiceLibraryRefresh?.();return;}
        if(['FAILED','UNKNOWN','CANCELLED','COMPLETED'].includes(st)){S.installPolls.delete(job);button.disabled=false;button.textContent='Thử lại';progress.classList.add('fail');toast(r.error||r.message||'Giọng chưa đạt kiểm định.','error',6000);return;}
      }catch(e){if(++failures>=3){S.installPolls.delete(job);button.disabled=false;button.textContent='Kiểm tra lại';progress.textContent=e.message||String(e);progress.classList.add('fail');return;}}
      if(S.installPolls.has(job))setTimeout(run,1500);
    };run();
  }

  // Mở cho lớp cập nhật thời gian thực (voice-market-live.js) dùng lại cách hiển thị và theo dõi cài đặt.
  window.LUNA=window.LUNA||{}; window.LUNA.onlineMarket={renderRepo,inspectRepo,pollInstall,openMarket,isOpen:()=>S.opened};
  css(); let tries=0;const timer=setInterval(()=>{tries++;fixSortDropdown();if(build()||tries>100)clearInterval(timer);},100);
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>setTimeout(()=>{build();fixSortDropdown();},80),{once:true}); else setTimeout(()=>{build();fixSortDropdown();},80);
  window.addEventListener('pywebviewready',()=>setTimeout(()=>{build();fixSortDropdown();},180),{once:true});
})();
