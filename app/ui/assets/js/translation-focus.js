// Voice-only navigation; legacy names retained for safe Smart Patch replacement.
(() => {
  const L=window.LUNA, allowed=new Set(['overview','voice','voice-store']);
  const original=L.navigate.bind(L);
  L.navigate=view=>original(allowed.has(view)&&document.querySelector(`[data-view-panel="${view}"]`)?view:'overview');
  const init=()=>{document.querySelectorAll('.main-nav > [data-view]').forEach(b=>{if(!allowed.has(b.dataset.view)){b.hidden=true;b.tabIndex=-1;}});L.navigate('overview');};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
