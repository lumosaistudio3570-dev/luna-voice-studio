(() => {
  const LUNA = window.LUNA;
  const $ = id => document.getElementById(id);
  let latest = null;

  function statusClass(value){return String(value||'').toLowerCase().replace(/[^a-z_]+/g,'');}
  function when(ts){try{return new Date(Number(ts||0)*1000).toLocaleString('vi-VN');}catch(_){return '—';}}

  function render(snapshot){
    latest = snapshot;
    if (!snapshot || !snapshot.ok) return;
    const db = snapshot.database || {};
    $('safetyDbState').textContent = db.integrity ? 'INTEGRITY OK' : 'NEEDS REVIEW';
    const recovery = db.recovery || {};
    const recoveryText = snapshot.previous_unclean_shutdown ? 'RECOVERED RUN' : String(recovery.status||'none').toUpperCase();
    $('safetyRecoveryState').textContent = recoveryText;
    if (snapshot.file_scan) renderScan(snapshot.file_scan);
    renderHistory(snapshot.history || []);
    renderActions(snapshot.actions || []);
  }

  function renderScan(scan){
    const counts = scan.counts || {};
    const issues = Array.isArray(scan.issues) ? scan.issues : [];
    $('safetyFileState').textContent = issues.length ? `${issues.length} CẦN XỬ LÝ` : `${Number(scan.total||0)} READY`;
    const host = $('safetyIssueList'); host.innerHTML='';
    if(!issues.length){host.innerHTML='<div class="safety-empty">Không phát hiện transcript, Voice hoặc Production Asset bị Missing/Changed.</div>';return;}
    issues.forEach(issue=>{
      const row=document.createElement('article');row.className='safety-item';
      const copy=document.createElement('div');copy.className='safety-item-copy';
      const strong=document.createElement('strong');strong.textContent=`${issue.kind} · ${issue.owner_id}`;
      const small=document.createElement('small');small.textContent=issue.path||'';copy.append(strong,small);
      const actions=document.createElement('div');actions.className='safety-item-actions';
      const badge=document.createElement('span');badge.className=`safety-state ${statusClass(issue.status)}`;badge.textContent=issue.status||'UNKNOWN';actions.appendChild(badge);
      if(['MISSING','CHANGED'].includes(issue.status)){
        const button=document.createElement('button');button.type='button';button.className='ghost-button compact';button.textContent='Relink';
        button.addEventListener('click',async()=>{button.disabled=true;try{const projectId=String(issue.detail?.project_id||'');const r=await LUNA.call('safety_relink_file',issue.kind,issue.owner_id,projectId);if(r.cancelled)return;if(!r.ok)throw new Error(r.error||'Relink thất bại.');LUNA.toast('Relink thành công và hash đã được xác minh.','success');await refresh(true);}catch(e){LUNA.toast(e.message||'Relink thất bại.','error',5000);}finally{button.disabled=false;}});actions.appendChild(button);
      }
      row.append(copy,actions);host.appendChild(row);
    });
  }

  function renderHistory(items){
    const host=$('safetyHistoryList');host.innerHTML='';
    if(!items.length){host.innerHTML='<div class="safety-empty">Chưa có Activity History.</div>';return;}
    items.slice(0,40).forEach(item=>{const row=document.createElement('article');row.className='safety-item';const copy=document.createElement('div');copy.className='safety-item-copy';const strong=document.createElement('strong');strong.textContent=`${item.category} · ${item.event}`;const small=document.createElement('small');small.textContent=item.summary||'';copy.append(strong,small);const time=document.createElement('span');time.className='safety-history-time';time.textContent=when(item.created_at);row.append(copy,time);host.appendChild(row);});
  }

  function renderActions(items){
    const host=$('safetyActionList');host.innerHTML='';
    if(!items.length){host.innerHTML='<div class="safety-empty">Chưa có destructive action.</div>';return;}
    items.slice(0,25).forEach(item=>{const row=document.createElement('article');row.className='safety-item';const copy=document.createElement('div');copy.className='safety-item-copy';const strong=document.createElement('strong');strong.textContent=`${item.action_type} · ${item.status}`;const small=document.createElement('small');small.textContent=item.summary||'';copy.append(strong,small);const actions=document.createElement('div');actions.className='safety-item-actions';if(item.undoable&&item.status==='COMPLETED'){const b=document.createElement('button');b.type='button';b.className='ghost-button compact';b.textContent='Undo';b.addEventListener('click',async()=>{if(!confirm('Khôi phục thao tác này từ Recovery Vault?'))return;b.disabled=true;try{const r=await LUNA.call('safety_undo_action',item.action_id);if(!r.ok)throw new Error(r.error||'Undo thất bại.');LUNA.toast('Đã khôi phục dữ liệu từ Recovery Vault.','success');await refresh(true);}catch(e){LUNA.toast(e.message||'Undo thất bại.','error',5000);}finally{b.disabled=false;}});actions.appendChild(b);}else{const badge=document.createElement('span');badge.className='safety-state ready';badge.textContent=item.status;actions.appendChild(badge);}row.append(copy,actions);host.appendChild(row);});
  }

  async function refresh(scan=false){
    try{const r=await LUNA.call('safety_snapshot',Boolean(scan));if(!r.ok)throw new Error(r.error||'Không tải được Data Safety.');render(r);}catch(e){LUNA.toast(e.message||'Không tải được Data Safety.','error');}
  }

  async function scan(){
    const b=$('safetyScanButton');if(b)b.disabled=true;
    try{const r=await LUNA.call('safety_scan_files');if(!r.ok)throw new Error(r.error||'Không quét được dữ liệu.');renderScan(r);await refresh(false);LUNA.toast(r.issues?.length?`Phát hiện ${r.issues.length} file cần kiểm tra.`:'Dữ liệu đã kiểm tra, không phát hiện file Missing/Changed.',r.issues?.length?'info':'success',4200);}catch(e){LUNA.toast(e.message||'Không quét được dữ liệu.','error');}finally{if(b)b.disabled=false;}
  }

  document.addEventListener('DOMContentLoaded',()=>{
    $('safetyScanButton')?.addEventListener('click',scan);
    $('safetyRefreshHistory')?.addEventListener('click',()=>refresh(false));
    document.querySelector('[data-drawer="diagnostics"]')?.addEventListener('click',()=>setTimeout(()=>refresh(false),50));
  });
  window.addEventListener('luna:data-safety-refresh',()=>refresh(false));
})();
