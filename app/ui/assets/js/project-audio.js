(() => {
 const L=window.LUNA,$=id=>document.getElementById(id);let page=0,loading=false,queued=false;
 const active=()=>document.querySelector('[data-view-panel="voice"]')?.classList.contains('active')&&!document.hidden;
 const status=s=>$('projectAudioStatus').textContent=s;
 async function call(method,...args){const r=await L.call(method,...args);if(!r.ok)throw Error(r.error||'Không thực hiện được thao tác.');return r;}
 async function refresh(reset=false){
   if(!active()||!L.bridgeReady())return;if(reset)page=0;
   if(loading){queued=true;return;}loading=true;
   const requestedPage=page;$('projectAudioRefresh').disabled=true;$('projectAudioPrev').disabled=true;$('projectAudioNext').disabled=true;
   try{const r=await call('voice_final_audio',requestedPage);if(requestedPage!==page)return;
     $('voiceOutputPath').textContent=r.folder;
     const frag=document.createDocumentFragment();for(const item of r.items){const row=document.createElement('div'),copy=document.createElement('div'),name=document.createElement('strong'),meta=document.createElement('small'),play=document.createElement('button'),open=document.createElement('button');row.className='pro-audio-row';name.textContent=item.name;meta.textContent=`${(item.bytes/1048576).toFixed(1)} MB${item.folder!==r.folder?' · Thư mục lưu trước':''}`;copy.append(name,meta);play.className=open.className='secondary-button compact';play.textContent='Nghe';open.textContent='Thư mục';play.onclick=()=>{const a=$('projectAudioPlayer');a.hidden=false;if(a.getAttribute('src')!==item.audio_uri)a.src=item.audio_uri;a.play().catch(()=>L.toast('Không phát được audio. Hãy mở thư mục để kiểm tra.','error'));};open.onclick=()=>action('voice_open_final_audio_item',item.run_id);row.append(copy,play,open);frag.append(row);}
     $('projectAudioRows').replaceChildren(frag);status(r.items.length?`Trang ${page+1} · ${r.items.length} audio đã lưu`:'Chưa có audio đã lưu bằng phiên bản này.');$('projectAudioPrev').disabled=page===0;$('projectAudioNext').disabled=!r.has_next;
   }catch(e){status(e.message||'Không đọc được audio.');}finally{loading=false;$('projectAudioRefresh').disabled=false;if(queued){queued=false;refresh();}}
 }
 async function action(method,...args){try{return await call(method,...args);}catch(e){L.toast(e.message,'error');return null;}}
 function init(){ $('projectAudioRefresh').onclick=()=>refresh();$('projectAudioPrev').onclick=()=>{page=Math.max(0,page-1);refresh();};$('projectAudioNext').onclick=()=>{page++;refresh();};$('projectAudioFolder').onclick=$('voiceOpenSaveFolder').onclick=()=>action('voice_open_output_folder','');
   // voiceOpenOutputFolder already bound by the release-lock script; avoid opening twice.
   $('projectAudioLegacy').onclick=()=>action('voice_open_legacy_audio');
   $('voiceChooseOutputFolder').onclick=async()=>{const b=$('voiceChooseOutputFolder');b.disabled=true;try{const r=await action('voice_choose_output_folder');if(r?.path){$('voiceOutputPath').textContent=r.path;refresh(true);}}finally{b.disabled=false;}};
   window.addEventListener('luna:product-view-change',()=>refresh());window.addEventListener('luna:project-audio-refresh',()=>refresh(true));window.addEventListener('pywebviewready',()=>refresh());document.addEventListener('visibilitychange',()=>refresh());
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
