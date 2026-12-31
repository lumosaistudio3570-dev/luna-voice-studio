(() => {
  'use strict';
  const LUNA = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const fmt = n => { n=Number(n||0); const u=['B','KB','MB','GB','TB']; let i=0; while(n>=1024&&i<u.length-1){n/=1024;i++;} return `${n>=100||i===0?Math.round(n):n.toFixed(1)} ${u[i]}`; };
  const esc = v => String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const toast = (m,t='info') => LUNA.toast ? LUNA.toast(m,t) : console.log(m);

  const VI_EN = {
    'Thu thập':'Collect','Nguồn & transcript':'Sources & transcript','Nguồn tham khảo':'References','Phân tích · viết · duyệt':'Analyze · write · review',
    'Giọng đọc & audio':'Voice & audio','Đang phát triển':'Coming soon','Package dựng video':'Video package','Cài đặt':'Settings','Cộng đồng & Giới thiệu':'Community & About',
    'Dữ liệu':'Data','Tạo Story tự động':'Create Story automatically','Kịch bản tham khảo':'Reference script','Dán kịch bản':'Paste script','Thêm file':'Add file',
    'Tự lấy phụ đề':'Get subtitles','Kho kịch bản':'Script library','Dùng kịch bản này':'Use this script','Chọn file':'Choose file','Chưa chọn file':'No file selected',
    'Mở lấy phụ đề':'Open subtitle collector','Mở Kho kịch bản':'Open Script Library','Thiết lập':'Setup','Ngôn ngữ':'Language','Số phần':'Parts',
    'Thông tin YouTube':'YouTube info','Tạo 9 ảnh cuối':'Generate 9 final images','Chi tiết cách viết':'Writing details','File & thư mục':'Files & folders',
    'Lồng tiếng':'Voiceover','Độ dài từng Part':'Part length','Phong cách viết':'Writing style','Chọn phong cách':'Choose style','Mức sáng tạo':'Creativity',
    'Ngôi kể':'Narration','Kết thúc':'Ending','Thay đổi nhân vật / bối cảnh':'Change characters / setting','Đổi tên nhân vật':'Rename characters',
    'Đổi giới tính':'Change gender','Đổi thông tin nhân vật':'Change character details','Đổi quan hệ':'Change relationships','Đổi bối cảnh / địa điểm':'Change setting / location',
    'Yêu cầu riêng':'Custom request','Ghép thành FULL_STORY.txt':'Merge to FULL_STORY.txt','Thư mục TXT':'TXT folder','Chọn':'Choose','Mở':'Open','Mặc định':'Default',
    'Tự động lồng tiếng khi TXT tải về':'Auto voiceover when TXT arrives','Chọn giọng…':'Choose voice…','Thư mục Audio':'Audio folder','Ghép FULL_AUDIO.wav':'Merge FULL_AUDIO.wav',
    'BẮT ĐẦU':'START','Tiến độ':'Progress','Chưa bắt đầu':'Not started','Sẵn sàng.':'Ready.','Kịch bản':'Script','Ảnh':'Images','Audio':'Audio',
    'Bỏ qua':'Skipped','Xem chi tiết từng Part':'Show Part details','Các Part tải về sẽ hiện ở đây.':'Downloaded Parts will appear here.','Tạm dừng':'Pause','Tiếp tục':'Resume',
    'Làm lại':'Retry','Làm mới':'Refresh','Kết nối':'Connect','Công cụ nâng cao':'Advanced tools','Quay lại AUTO Story':'Back to Auto Story',
    'Dọn dữ liệu LUNA':'LUNA Data Cleanup','Code & runtime được bảo vệ':'Code & runtime protected','APP CORE · GIỮ':'APP CORE · KEEP',
    'Rác có thể xóa':'Cleanable junk','Cache / Temp / Logs':'Cache / Temp / Logs','File test / Python cache':'Tests / Python cache','Dọn sạch':'Clean now',
    'Quét lại':'Rescan','Dữ liệu dự án':'Project data','Xóa Project':'Delete Project','Xóa tất cả Project':'Delete all Projects','Xác nhận xóa tất cả':'Confirm delete all','Xác nhận xóa':'Confirm delete','Không có Project.':'No projects.',
    'Đang quét...':'Scanning...','Đang dọn...':'Cleaning...','Đã dọn xong':'Cleanup complete','Đóng':'Close','Tiếng Việt':'Vietnamese','English':'English',
    'Đơn giản':'Simple','Nâng cao':'Advanced','Đã lưu ✓':'Saved ✓','Đang tải...':'Downloading...','Đang viết...':'Writing...','Đang lồng tiếng...':'Creating voiceover...',
    'Voice Store':'Voice Store','Khám phá & tải giọng':'Discover & download voices','Khám phá giọng':'Discover voices','Mở Voice Studio':'Open Voice Studio',
    'Khám phá':'Discover','Giọng của tôi':'My Voices','Yêu thích':'Favorites','Review phim':'Movie Review','US Trầm ấm':'US Warm & Deep','Làm mới':'Refresh',
    'Giọng trong catalog':'Voices in catalog','Đã tải về máy':'Downloaded','Giọng Việt hiện có':'Vietnamese voices','Giọng yêu thích':'Favorites',
    'Mở Voice Store':'Open Voice Store','Chưa chọn giọng':'No voice selected','Mở Voice Store để nghe thử và chọn giọng.':'Open Voice Store to preview and choose a voice.',
    'Biến kịch bản thành':'Turn scripts into','giọng đọc tự nhiên.':'natural narration.','Chọn nội dung, giọng và phong cách. Studio Mode tự xử lý nhịp, khoảng nghỉ và độ rõ.':'Choose content, voice and style. Studio Mode handles pacing, pauses and clarity.',
    'Nghe nhanh':'Quick preview','Dùng giọng':'Use voice','Tải':'Download','Top Voice':'Top Voice','phong cách':'styles','Mặc định':'Default','Giọng này hay':'I like this voice','Không hợp / chất lượng thấp':'Not for me / low quality'
  };
  const EN_VI = Object.fromEntries(Object.entries(VI_EN).map(([a,b])=>[b,a]));
  let lang = localStorage.getItem('luna.ui.lang') === 'en' ? 'en' : 'vi';
  let mode = localStorage.getItem('luna.ui.mode') === 'advanced' ? 'advanced' : 'simple';
  let translating = false;

  LUNA.i18n?.extend(VI_EN);
  function translateTree(root=document.body){ LUNA.i18n?.apply(root,lang); }
  function applyLanguage(){
    document.documentElement.lang=lang==='en'?'en':'vi'; localStorage.setItem('luna.ui.lang',lang);
    $('lunaLangVi')?.classList.toggle('active',lang==='vi'); $('lunaLangEn')?.classList.toggle('active',lang==='en'); LUNA.i18n?.setLang(lang);
  }
  function applyMode(){
    document.documentElement.dataset.lunaUiMode=mode; localStorage.setItem('luna.ui.mode',mode);
    $('lunaModeSimple')?.classList.toggle('active',mode==='simple'); $('lunaModeAdvanced')?.classList.toggle('active',mode==='advanced');
  }
  function injectTopControls(){
    if($('lunaV255Controls'))return;
    const host=document.querySelector('.titlebar-actions'); if(!host)return;
    const wrap=document.createElement('div'); wrap.id='lunaV255Controls'; wrap.className='luna-v255-controls no-drag';
    wrap.innerHTML=`<div class="luna-v255-segment" title="Giao diện"><button id="lunaModeSimple" type="button">Đơn giản</button><button id="lunaModeAdvanced" type="button">Nâng cao</button></div><div class="luna-v255-segment" title="Ngôn ngữ"><button id="lunaLangVi" type="button">VI</button><button id="lunaLangEn" type="button">EN</button></div>`;
    host.insertBefore(wrap,host.firstChild);
    $('lunaModeSimple').onclick=()=>{mode='simple';applyMode();}; $('lunaModeAdvanced').onclick=()=>{mode='advanced';applyMode();};
    $('lunaLangVi').onclick=()=>{lang='vi';applyLanguage();}; $('lunaLangEn').onclick=()=>{lang='en';applyLanguage();};
  }

  function injectDataManager(){
    if($('dataManagerDrawer'))return;
    const tools=document.querySelector('.sidebar-tools');
    if(tools){
      const btn=document.createElement('button'); btn.className='tool-row shine-control'; btn.type='button'; btn.id='dataManagerButton';
      btn.innerHTML=`<span class="tool-icon">◫</span><span>Dữ liệu</span><span class="count-pill" id="dataManagerCount">0</span>`;
      const settings=tools.querySelector('[data-drawer="settings"]'); tools.insertBefore(btn,settings||tools.firstChild); btn.onclick=()=>{LUNA.openDrawer?.('maintenance'); refreshData();};
    }
    const drawer=document.createElement('aside'); drawer.className='drawer luna-data-drawer'; drawer.id='dataManagerDrawer'; drawer.dataset.drawerPanel='maintenance';
    drawer.innerHTML=`<div class="drawer-header"><div><span class="eyebrow">LUNA SMART STORAGE</span><h2>Quản lý dữ liệu</h2></div><button class="icon-button" id="dataManagerClose" aria-label="Đóng"><svg viewBox="0 0 24 24"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><div class="drawer-content">
      <section class="luna-data-hero"><div><strong id="dataTotalTitle">LUNA đang quản lý —</strong><small>Code, config, Bridge và runtime luôn được bảo vệ. Mỗi loại dữ liệu có thể dọn riêng.</small></div><span class="luna-data-lock">APP CORE · GIỮ</span></section>
      <section class="luna-data-section"><div class="luna-data-head"><div><strong>Dung lượng theo loại</strong><small>Chọn đúng loại cần dọn. Model giọng tách riêng khỏi Voice đã tạo.</small></div><button class="ghost-button compact" id="dataRefresh" type="button">Quét lại</button></div><div class="luna-storage-grid" id="dataCategoryGrid"><div class="luna-data-empty">Đang quét...</div></div></section>
      <section class="luna-data-section"><div class="luna-data-head"><div><strong>Rác hệ thống an toàn</strong><small>Cache, Temp, Logs, file test và Python cache; không xóa output người dùng.</small></div></div><div class="luna-data-metrics"><div class="luna-data-metric"><span>Cache / Temp / Logs</span><b id="dataRuntimeBytes">—</b></div><div class="luna-data-metric"><span>File test / Python cache</span><b id="dataDevBytes">—</b></div></div><div class="luna-data-actions"><button class="secondary-button shine-control" id="dataCleanJunk" type="button">Dọn an toàn</button></div><div class="luna-data-note" id="dataCleanHint">Chỉ xóa dữ liệu có thể tạo lại và file dành cho test/phát triển.</div></section>
      <section class="luna-data-section"><div class="luna-data-head"><div><strong>Dữ liệu dự án</strong><small>Project đang chạy phải được Hủy trước khi xóa. File nguồn Reference bên ngoài Project luôn được giữ.</small></div><button class="ghost-button compact luna-data-danger" id="dataDeleteAllProjects" type="button">Xóa tất cả Project</button></div><div class="luna-project-clean-list" id="dataProjectList"><div class="luna-data-empty">Đang quét...</div></div></section>
    </div>`;
    document.body.appendChild(drawer);
    $('dataManagerClose').onclick=()=>LUNA.closeDrawers?.(); $('dataRefresh').onclick=refreshData; $('dataCleanJunk').onclick=confirmCleanJunk;
    $('dataDeleteAllProjects').onclick=confirmDeleteAllProjects; $('dataProjectList').onclick=handleProjectDelete; $('dataCategoryGrid').onclick=handleCategoryAction;
  }

  let junkConfirmTimer=null;
  async function refreshData(){
    const list=$('dataProjectList'), grid=$('dataCategoryGrid'); if(list)list.innerHTML='<div class="luna-data-empty">Đang quét...</div>';if(grid)grid.innerHTML='<div class="luna-data-empty">Đang quét...</div>';
    try{
      const r=await LUNA.call('maintenance_snapshot'); if(!r?.ok)throw new Error(r?.error||'Không đọc được dữ liệu.');
      $('dataRuntimeBytes').textContent=fmt(r.runtime_cleanable_bytes); $('dataDevBytes').textContent=fmt(r.dev_cleanable_bytes); $('dataManagerCount').textContent=String((r.projects||[]).length);
      const cats=r.categories||{}; const order=['voice_outputs','voice_models','subtitles','images','txt_outputs','preview_temp'];
      const icon={voice_outputs:'🎙',voice_models:'🧠',subtitles:'💬',images:'🖼',txt_outputs:'📄',preview_temp:'⚡'};
      const hint={voice_outputs:'WAV/MP3 Voice đã tạo',voice_models:'Model tải từ Voice Store',subtitles:'SRT/VTT/transcript tham khảo',images:'Ảnh và tài nguyên Story',txt_outputs:'TXT Part / Story đã xuất',preview_temp:'Preview, output tạm và cache Voice'};
      const total=order.reduce((a,k)=>a+Number(cats[k]?.bytes||0),0)+Number(r.runtime_cleanable_bytes||0)+Number(r.dev_cleanable_bytes||0);$('dataTotalTitle').textContent=`LUNA đang quản lý ${fmt(total)}`;
      grid.innerHTML=order.map(k=>{const c=cats[k]||{label:k,bytes:0,files:0};return `<article class="luna-storage-card" data-storage-card="${k}"><div class="luna-storage-card-top"><span class="luna-storage-icon">${icon[k]}</span><div><strong>${esc(c.label||k)}</strong><small>${esc(hint[k]||'')}</small></div></div><div class="luna-storage-stat"><b>${fmt(c.bytes||0)}</b><span>${Number(c.files||0).toLocaleString('vi-VN')} file</span></div><div class="luna-storage-actions"><button class="ghost-button compact" data-storage-open="${k}" type="button">Mở thư mục</button><button class="ghost-button compact luna-data-danger" data-storage-clean="${k}" type="button">Dọn riêng</button></div></article>`}).join('');
      const projects=r.projects||[]; list.innerHTML=projects.length?projects.map(p=>`<div class="luna-project-clean-row"><div><strong>${esc(p.name)}</strong><small>${fmt(p.bytes)} · ${esc(p.status||'')}</small></div><button class="ghost-button compact luna-data-danger" data-delete-project="${esc(p.project_id)}" data-project-status="${esc(p.status||'')}" type="button">Xóa Project</button></div>`).join(''):'<div class="luna-data-empty">Không có Project.</div>';
      translateTree(drawerRoot());
    }catch(e){if(list)list.innerHTML=`<div class="luna-data-empty">${esc(e.message||'Không đọc được dữ liệu.')}</div>`;if(grid)grid.innerHTML='<div class="luna-data-empty">Không quét được dung lượng.</div>';}
  }
  function drawerRoot(){return $('dataManagerDrawer')||document.body;}
  async function handleCategoryAction(e){
    const open=e.target.closest?.('[data-storage-open]'), clean=e.target.closest?.('[data-storage-clean]');
    const key=open?.dataset.storageOpen||clean?.dataset.storageClean; if(!key)return;
    if(open){const r=await LUNA.call('maintenance_open_category',key);if(!r?.ok)toast(r?.error||'Không mở được thư mục.','error');return;}
    const labels={voice_outputs:'Voice đã tạo',voice_models:'model giọng đã tải',subtitles:'phụ đề & transcript tham khảo',images:'ảnh Story',txt_outputs:'TXT đã xuất',preview_temp:'preview & dữ liệu tạm'};
    if(!window.confirm(`Dọn ${labels[key]||key}?\n\nChỉ dữ liệu thuộc nhóm này bị xóa. Project và APP CORE được giữ.`))return;
    clean.disabled=true;const old=clean.textContent;clean.textContent='Đang dọn...';
    try{const r=await LUNA.call('maintenance_clean_category',key,`CLEAN_CATEGORY:${key}`);if(!r?.ok&&!(r?.removed_items>=0))throw new Error(r?.error||'Dọn thất bại.');toast(`Đã dọn ${labels[key]||key} · ${fmt(r.removed_bytes||0)}`,'success');await refreshData();}
    catch(err){toast(err.message||'Dọn dữ liệu thất bại.','error');}finally{clean.disabled=false;clean.textContent=old;}
  }

  async function confirmCleanJunk(){
    const b=$('dataCleanJunk'); if(!b)return;
    if(b.dataset.confirm!=='1'){
      b.dataset.confirm='1'; b.textContent=lang==='en'?'Confirm cleanup':'Xác nhận dọn'; $('dataCleanHint').textContent=lang==='en'?'Click again to remove only rebuildable junk and test files.':'Bấm lần nữa để xóa rác có thể tạo lại và file test.';
      clearTimeout(junkConfirmTimer); junkConfirmTimer=setTimeout(()=>{b.dataset.confirm='';b.textContent=lang==='en'?'Clean now':'Dọn sạch';},9000); return;
    }
    b.dataset.confirm=''; clearTimeout(junkConfirmTimer); b.disabled=true; b.textContent=lang==='en'?'Cleaning...':'Đang dọn...';
    try{const r=await LUNA.call('maintenance_clean_junk',true);if(!r?.ok)throw new Error(r?.error||'Dọn dữ liệu thất bại.');toast(`${lang==='en'?'Cleanup complete':'Đã dọn xong'} · ${fmt(r.removed_bytes)}`,'success');await refreshData();}
    catch(e){toast(e.message||'Dọn dữ liệu thất bại.','error');} finally{b.disabled=false;b.textContent=lang==='en'?'Clean now':'Dọn sạch';}
  }

  let deleteAllTimer=null;
  async function confirmDeleteAllProjects(){
    const b=$('dataDeleteAllProjects'); if(!b)return;
    if(b.dataset.confirm!=='1'){
      b.dataset.confirm='1'; b.textContent=lang==='en'?'Confirm delete all':'Xác nhận xóa tất cả';
      clearTimeout(deleteAllTimer); deleteAllTimer=setTimeout(()=>{if(b.isConnected&&b.dataset.confirm==='1'){b.dataset.confirm='';b.textContent=lang==='en'?'Delete all Projects':'Xóa tất cả Project';}},9000); return;
    }
    b.dataset.confirm=''; clearTimeout(deleteAllTimer); b.disabled=true;
    try{
      const r=await LUNA.call('maintenance_delete_all_projects','DELETE_ALL_PROJECTS');
      if(!r?.ok && !(r?.deleted?.length)) throw new Error(r?.error||'Không xóa được Project.');
      toast(lang==='en'?`Deleted ${r.deleted?.length||0} Projects.`:`Đã xóa ${r.deleted?.length||0} Project.`,'success');
      await refreshData(); window.dispatchEvent(new CustomEvent('luna:projects-changed'));
    }catch(err){toast(err.message||'Không xóa được Project.','error');}
    finally{b.disabled=false;b.textContent=lang==='en'?'Delete all Projects':'Xóa tất cả Project';}
  }

  async function handleProjectDelete(e){
    const b=e.target.closest?.('[data-delete-project]'); if(!b)return; const id=b.dataset.deleteProject;
    const running=['AUTO_STORY_RUNNING','RUNNING','WRITING','WAITING_GPT_SETUP','WAITING_DESCRIPTION','WAITING_IMAGES','FINALIZING','WAITING_VOICE'].includes(String(b.dataset.projectStatus||'').toUpperCase());
    if(running){toast('Project đang chạy. Hãy Hủy dự án trước khi xóa.','error');return;}
    if(b.dataset.confirm!=='1'){b.dataset.confirm='1';b.textContent=lang==='en'?'Confirm delete':'Xác nhận xóa';setTimeout(()=>{if(b.isConnected&&b.dataset.confirm==='1'){b.dataset.confirm='';b.textContent=lang==='en'?'Delete Project':'Xóa Project';}},9000);return;}
    b.disabled=true;
    try{const r=await LUNA.call('story_delete',id,id);if(!r?.ok)throw new Error(r?.error||'Không xóa được Project.');toast(lang==='en'?'Project deleted.':'Đã xóa Project.','success');await refreshData();window.dispatchEvent(new CustomEvent('luna:projects-changed'));}
    catch(err){toast(err.message||'Không xóa được Project.','error');b.disabled=false;}
  }

  function init(){
    document.documentElement.dataset.lunaUiMode=mode; injectTopControls(); injectDataManager(); applyMode(); applyLanguage();
    let pending=new Set(),queued=false;
    const flush=()=>{queued=false;const roots=[...pending];pending=new Set();roots.forEach(r=>{if(r.isConnected&&!roots.some(o=>o!==r&&o.nodeType===1&&o.contains(r)))translateTree(r);});};
    const observer=new MutationObserver(muts=>{if(lang!=='en'||LUNA.i18n?.busy)return;for(const m of muts){if(m.type==='characterData'){pending.add(m.target);}else if(m.type==='attributes'){pending.add(m.target);}else{m.addedNodes.forEach(n=>{if(n.nodeType===1||n.nodeType===3)pending.add(n);});}}if(pending.size&&!queued){queued=true;setTimeout(flush,30);}});
    observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['placeholder','title','aria-label','data-tip']});
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true}); else init();
})();
