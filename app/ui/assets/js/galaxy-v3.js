(() => {
  'use strict';
  const key='luna_galaxy_effects_v1', modes=['auto','premium','light'];
  const media=window.matchMedia('(prefers-reduced-motion: reduce)');
  let mode='auto';
  try { const saved=localStorage.getItem(key); if(modes.includes(saved))mode=saved; } catch (_) {}
  const body=document.body, select=document.getElementById('galaxyEffects'), status=document.getElementById('galaxyEffectsStatus');
  if(!body||!select||!status)return;
  function apply(){
    const mem=Number(navigator.deviceMemory||0), cores=Number(navigator.hardwareConcurrency||0);
    const reduced=media.matches||body.classList.contains('reduced-effects');
    const low=body.classList.contains('ux-low-power')||(mem>0&&mem<=4)||(cores>0&&cores<=4);
    // Unknown hardware defaults to a low-cost mode. User may explicitly opt in.
    const effective=reduced||mode==='light'||document.hidden||(mode==='auto'&&(low||!mem||!cores))?'light':'premium';
    if(body.dataset.galaxyEffective!==effective)body.dataset.galaxyEffective=effective;
    if(body.dataset.galaxyMode!==mode)body.dataset.galaxyMode=mode;
    const label=effective==='light'?'Đang dùng hiệu ứng tiết kiệm.':'Đang dùng hiệu ứng cao cấp.';
    if(status.textContent!==label)status.textContent=label;
  }
  select.value=mode;
  select.addEventListener('change',()=>{mode=modes.includes(select.value)?select.value:'auto';try{localStorage.setItem(key,mode)}catch(_){}apply();});
  if(media.addEventListener)media.addEventListener('change',apply);else if(media.addListener)media.addListener(apply);
  document.addEventListener('visibilitychange',apply);
  // Existing device policy and accessibility switches change body classes.
  new MutationObserver(apply).observe(body,{attributes:true,attributeFilter:['class']});
  apply();
})();
