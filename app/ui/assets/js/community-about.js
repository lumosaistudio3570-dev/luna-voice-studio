(() => {
  'use strict';
  const LUNA = window.LUNA = window.LUNA || {};
  const $ = id => document.getElementById(id);
  const api = window.LunaCommunity = window.LunaCommunity || {};
  let initialized = false;

  function showOverlay(el, show){if(!el)return;el.classList.toggle('open',!!show);el.setAttribute('aria-hidden',show?'false':'true');}
  function closeSupport(){showOverlay($('lunaSupportOverlay'),false);}
  function openQr(){showOverlay($('lunaQrOverlay'),true);}
  function closeQr(){showOverlay($('lunaQrOverlay'),false);}

  api.majorComplete = async function(kind, completionKey){
    try{
      const result = await LUNA.call('community_should_prompt',String(kind||'task'),String(completionKey||''));
      if(result?.ok && result.show) showOverlay($('lunaSupportOverlay'),true);
    }catch(_e){}
  };

  async function openCommunity(target){
    try{const result=await LUNA.call('community_open_link',target);if(!result?.ok)throw new Error(result?.error||'Không mở được liên kết.');}
    catch(e){LUNA.toast?.(e.message||'Không mở được liên kết cộng đồng.','error',4200);}
  }

  async function loadState(){
    try{const state=await LUNA.call('community_state');if(state?.ok&&$('communitySupportReminder'))$('communitySupportReminder').checked=state.reminder_enabled!==false;}
    catch(_e){}
  }

  function init(){
    if(initialized)return;initialized=true;
    document.querySelectorAll('[data-community-link]').forEach(btn=>btn.addEventListener('click',()=>openCommunity(btn.dataset.communityLink)));
    $('communityQrOpen')?.addEventListener('click',openQr);
    $('lunaSupportQrOpen')?.addEventListener('click',openQr);
    $('lunaSupportZoom')?.addEventListener('click',openQr);
    $('lunaSupportClose')?.addEventListener('click',closeSupport);
    $('lunaSupportLater')?.addEventListener('click',closeSupport);
    $('lunaQrClose')?.addEventListener('click',closeQr);
    $('lunaSupportOverlay')?.addEventListener('click',e=>{if(e.target===$('lunaSupportOverlay'))closeSupport();});
    $('lunaQrOverlay')?.addEventListener('click',e=>{if(e.target===$('lunaQrOverlay'))closeQr();});
    $('communitySupportReminder')?.addEventListener('change',async e=>{
      try{await LUNA.call('community_set_reminder',!!e.target.checked);LUNA.toast?.(e.target.checked?'Đã bật lời nhắc nhẹ sau tác vụ lớn.':'Đã tắt lời nhắc bánh mì.','success',2800);}
      catch(err){e.target.checked=!e.target.checked;LUNA.toast?.(err.message||'Không lưu được cài đặt.','error',3200);}
    });
    document.addEventListener('keydown',e=>{if(e.key==='Escape'){closeQr();closeSupport();}});
    loadState();
    // Source checkouts do not include the QR image: hide its card instead of showing a broken picture.
    const qr=document.querySelector('#communityQrOpen img');
    if(qr){const hide=()=>qr.closest('.bread-card')?.setAttribute('hidden','');if(qr.complete&&!qr.naturalWidth)hide();else qr.addEventListener('error',hide,{once:true});}
  }

  window.addEventListener('pywebviewready',init,{once:true});
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>setTimeout(init,50),{once:true});else setTimeout(init,50);
})();
