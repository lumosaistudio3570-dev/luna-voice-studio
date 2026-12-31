(() => {
  'use strict';
  const $=id=>document.getElementById(id), L=window.LUNA;
  let busy=false, metricsAt=0;
  function text(id,value){$(id).textContent=String(value);}
  async function refresh(){
    if(busy||document.hidden||!document.querySelector('[data-view-panel="overview"]').classList.contains('active'))return;busy=true; text('proStatus','Đang cập nhật…');
    try{
      await L.waitForBridge();
      const needMetrics=Date.now()-metricsAt>60000;const results=await Promise.allSettled([L.call('get_bootstrap_state'),...(needMetrics?[L.call('voice_core_storage'),L.call('voice_dashboard_providers')]:[])]);
      const get=i=>results[i]?.status==='fulfilled'&&results[i].value?.ok?results[i].value:null;
      const state=get(0), storage=get(1), voice=get(2);
      if(needMetrics){if(storage)text('proVoices',storage.installed_voices??'—');if(voice)text('proProviders',voice.available);if(storage&&voice)metricsAt=Date.now();}
      const jobs=Array.isArray(state?.jobs)?state.jobs:null;
      text('proRunning',jobs?jobs.filter(j=>['RUNNING','RETRYING'].includes(j.status)).length:'—');text('proDone',jobs?jobs.filter(j=>j.status==='COMPLETED').length:'—');
      const host=$('proJobs');host.replaceChildren();
      if(!jobs?.length)host.textContent=jobs?'Chưa có tác vụ gần đây.':'Không đọc được danh sách tác vụ.';
      for(const j of jobs||[]){const row=document.createElement('article');row.className='pro-job';const head=document.createElement('div'), name=document.createElement('strong'), status=document.createElement('span'), bar=document.createElement('progress');name.textContent=j.message||j.type||'Tác vụ';status.textContent=({RUNNING:'Đang xử lý',COMPLETED:'Hoàn thành',QUEUED:'Đang chờ',FAILED:'Lỗi',PAUSED:'Tạm dừng',CANCELLED:'Đã hủy',RETRYING:'Thử lại'})[j.status]||j.status;head.append(name,status);bar.max=100;bar.value=j.status==='COMPLETED'?100:j.total>0?Math.max(0,Math.min(100,100*j.current/j.total)):0;row.append(head,bar);host.append(row);}
      text('proStatus',results.every((_,i)=>get(i))?'Đã cập nhật · tối đa 8 tác vụ gần đây':'Một số dữ liệu chưa khả dụng.');
    }catch(e){text('proStatus','Chưa kết nối được Core. Hãy thử làm mới.');}finally{busy=false;}
  }
  function go(view){L.navigate(view);L.call('workspace_save_last_view',view).catch(()=>{});}
  function init(){
    $('proLibrary').onclick=()=>go('voice-store');$('proVoice').onclick=()=>go('voice');$('proQueue').onclick=()=>L.openDrawer('queue');$('proRefresh').onclick=()=>{metricsAt=0;refresh();};
    $('proOutputs').onclick=()=>{go('voice');requestAnimationFrame(()=>document.getElementById('projectAudioPanel')?.scrollIntoView({block:'start',behavior:'auto'}));};
    $('proEngines').onclick=()=>{go('voice-store');};
    const nav=document.querySelector('.main-nav');const order=()=>{const store=nav.querySelector('[data-view="voice-store"]'),voice=nav.querySelector('[data-view="voice"]');if(store&&voice&&store.nextElementSibling!==voice)nav.insertBefore(store,voice);};order();new MutationObserver(order).observe(nav,{childList:true});
    const original=L.navigate.bind(L);L.navigate=view=>{original(view);if(document.querySelector('[data-view-panel="overview"]').classList.contains('active'))refresh();};
    document.querySelector('[data-view="overview"]').addEventListener('click',refresh); 
    refresh();setInterval(()=>{if(!document.hidden&&document.querySelector('[data-view-panel="overview"]').classList.contains('active'))refresh();},30000);
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
