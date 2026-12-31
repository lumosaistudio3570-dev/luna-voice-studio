(() => {
  const LUNA = window.LUNA;
  let state = null;
  let saveTimer = null;
  let initialized = false;
  let creatorRequired = false;
  let cleanupConfirmTimer = null;
  let collectorPollTimer = null;
  let collectorValidateTimer = null;
  let librarySearchTimer = null;
  let storySaveTimer = null;
  let storyRollbackTimer = null;
  let clockTimer = null;
  const collectorState = {scan: null, items: [], batch: null, selected: new Set(), filtered: [], rowHeight: 82};
  const libraryState = {items: [], selected: new Set(), total: 0, page: 1, pages: 0, pageSize: 80, view: 'grid', detail: null, transcriptText: '', transcriptNext: 0};
  const storyState = {projects: [], current: null, activeTab: 'configuration'};

  const $ = id => document.getElementById(id);
  const ranges = {
    darkness: ['darknessRange', 'darknessValue', '%'],
    blur: ['blurRange', 'blurValue', 'px'],
    transparency: ['transparencyRange', 'transparencyValue', '%'],
    glow: ['glowRange', 'glowValue', '%'],
    motion: ['motionRange', 'motionValue', '%']
  };

  function formatBytes(value) {
    let bytes = Number(value || 0);
    if (!Number.isFinite(bytes) || bytes < 0) bytes = 0;
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let index = 0;
    while (bytes >= 1024 && index < units.length - 1) { bytes /= 1024; index += 1; }
    const decimals = index === 0 ? 0 : bytes >= 100 ? 0 : bytes >= 10 ? 1 : 2;
    return `${bytes.toFixed(decimals)} ${units[index]}`;
  }

  function shortPath(value) {
    const parts = String(value || '').replace(/\\/g, '/').split('/').filter(Boolean);
    return parts.slice(-2).join(' / ') || String(value || '');
  }

  function safeRemoteImageUrl(value) {
    try {
      const url = new URL(String(value || ''));
      return url.protocol === 'https:' ? url.href : '';
    } catch (_) { return ''; }
  }

  function applyAppearance(a) {
    const root = document.documentElement;
    const darkness = Number(a.darkness ?? 68);
    const blur = Number(a.blur ?? 8);
    const transparency = Number(a.transparency ?? 82);
    const glow = Number(a.glow ?? 72);
    const motion = Number(a.motion ?? 70);
    root.style.setProperty('--background-darkness', (darkness / 100).toFixed(2));
    root.style.setProperty('--background-blur', `${blur}px`);
    root.style.setProperty('--ui-blur', `${Math.min(18, Math.max(0, blur))}px`);
    root.style.setProperty('--glass-opacity', (transparency / 100).toFixed(2));
    root.style.setProperty('--glow-strength', (glow / 100).toFixed(2));
    root.style.setProperty('--motion-scale', (motion / 100).toFixed(2));
    document.body.classList.toggle('reduced-effects', Boolean(a.reduced_effects));

    Object.entries(ranges).forEach(([key, [rangeId, outputId, suffix]]) => {
      const input = $(rangeId); const output = $(outputId);
      if (input) input.value = Number(a[key] ?? input.value);
      if (output) output.value = `${Number(a[key] ?? 0)}${suffix}`;
    });
    if ($('reducedEffects')) $('reducedEffects').checked = Boolean(a.reduced_effects);
    if ($('welcomeEnabled')) $('welcomeEnabled').checked = a.welcome_enabled !== false;

    const image = $('backgroundImage');
    const video = $('backgroundVideo');
    image.style.opacity = '0';
    video.style.opacity = '0';
    if (a.background_media_type === 'image' && a.background_uri) {
      image.style.backgroundImage = `url("${String(a.background_uri).replace(/"/g, '%22')}")`;
      image.style.opacity = '1';
      video.pause(); video.removeAttribute('src');
    } else if (a.background_media_type === 'video' && a.background_uri && !document.body.classList.contains('luna-focused')) {
      image.style.backgroundImage = 'none';
      if (video.src !== a.background_uri) video.src = a.background_uri;
      video.style.opacity = '1';
      if (!document.body.classList.contains('luna-focused') && !document.hidden && !Boolean(a.reduced_effects)) video.play().catch(() => {});
      else video.pause();
    } else {
      image.style.backgroundImage = 'none';
      video.pause(); video.removeAttribute('src');
    }
    $('backgroundFile').textContent = a.background_path || 'Nền LUNA mặc định';
  }

  function renderQueue(jobs) {
    const host = $('queueList');
    $('queueCount').textContent = String(jobs.length);
    if (!jobs.length) {
      host.innerHTML = '<div class="queue-empty"><strong>Queue đang trống</strong><p>Voice Studio sử dụng Persistent Job Engine; tác vụ đang chạy sẽ xuất hiện tại đây.</p></div>';
      if ($('jobSummary')) $('jobSummary').textContent = 'Không có tác vụ'; if ($('jobBadge')) $('jobBadge').textContent = 'IDLE'; if ($('jobProgress')) $('jobProgress').style.width = '0%';
      return;
    }
    host.innerHTML = '';
    jobs.forEach(job => {
      const total = Number(job.total || 0); const current = Number(job.current || 0);
      const pct = total > 0 ? Math.max(0, Math.min(100, Math.round(current / total * 100))) : 0;
      const item = document.createElement('article');
      item.className = 'queue-item';
      item.innerHTML = '<div class="queue-item-top"><strong></strong><small></small></div><p></p><div class="queue-bar"><span></span></div>';
      item.querySelector('strong').textContent = job.type;
      item.querySelector('small').textContent = job.status;
      item.querySelector('p').textContent = job.message || job.id;
      item.querySelector('.queue-bar span').style.width = `${pct}%`;
      host.appendChild(item);
    });
    const first = jobs[0];
    const total = Number(first.total || 0); const current = Number(first.current || 0); const pct = total > 0 ? Math.round(current / total * 100) : 0;
    if ($('jobSummary')) $('jobSummary').textContent = first.type; if ($('jobBadge')) $('jobBadge').textContent = first.status; if ($('jobProgress')) $('jobProgress').style.width = `${pct}%`;
  }

  function setWorkspaceHeader(current) {
    if (!current) {
      $('workspaceName').textContent = 'Chưa tạo Workspace';
      $('statusWorkspace').textContent = 'Cần tạo Workspace đầu tiên';
      $('workspaceCurrentName').textContent = 'Chưa có Workspace';
      $('workspaceCurrentPath').textContent = 'Tạo Workspace đầu tiên để LUNA có nơi lưu References, Projects, Voice, Assets và Exports.';
      $('workspaceCurrentStatus').textContent = 'NONE';
      $('workspaceCurrentStatus').className = 'metric-badge neutral';
      return;
    }
    $('workspaceName').textContent = current.name || shortPath(current.path);
    $('statusWorkspace').textContent = current.exists ? current.path : `MISSING · ${current.path}`;
    $('workspaceCurrentName').textContent = current.name;
    $('workspaceCurrentPath').textContent = current.path;
    $('workspaceCurrentStatus').textContent = current.exists ? 'READY' : 'MISSING';
    $('workspaceCurrentStatus').className = `metric-badge ${current.exists ? 'ready' : 'neutral'}`;
  }

  function beginInlineRename(item, workspace) {
    const copy = item.querySelector('.workspace-list-copy');
    const currentStrong = copy.querySelector('strong');
    if (copy.querySelector('input')) return;
    const input = document.createElement('input');
    input.className = 'workspace-inline-input';
    input.maxLength = 80;
    input.value = workspace.name || '';
    currentStrong.replaceWith(input);
    input.focus(); input.select();

    const actions = item.querySelector('.workspace-list-actions');
    actions.innerHTML = '';
    const save = document.createElement('button'); save.className = 'workspace-mini-button primary'; save.textContent = 'Lưu';
    const cancel = document.createElement('button'); cancel.className = 'workspace-mini-button'; cancel.textContent = 'Hủy';
    actions.append(save, cancel);
    cancel.addEventListener('click', () => renderWorkspace(state.workspace));
    save.addEventListener('click', async () => {
      const name = input.value.trim();
      if (!name) { LUNA.toast('Tên Workspace không được để trống.', 'error'); return; }
      save.disabled = true;
      try {
        const result = await LUNA.call('workspace_rename', workspace.workspace_id, name);
        if (!result.ok) throw new Error(result.error || 'Không đổi tên được Workspace.');
        state.workspace = result.snapshot;
        renderWorkspace(state.workspace);
        LUNA.toast('Đã đổi tên Workspace.', 'success');
      } catch (error) { LUNA.toast(error.message || 'Không đổi tên được Workspace.', 'error'); save.disabled = false; }
    });
  }

  function renderWorkspace(snapshot) {
    snapshot = snapshot || {workspaces: [], current: null, recent_projects: [], last_view: 'collect'};
    state.workspace = snapshot;
    const current = snapshot.current || null;
    setWorkspaceHeader(current);

    const host = $('workspaceList');
    host.innerHTML = '';
    const items = Array.isArray(snapshot.workspaces) ? snapshot.workspaces : [];
    if (!items.length) {
      const empty = document.createElement('div'); empty.className = 'workspace-empty'; empty.textContent = 'Chưa có Workspace. Nhấn “Tạo mới” để bắt đầu.'; host.appendChild(empty);
    }
    items.forEach(workspace => {
      const item = document.createElement('article');
      const isCurrent = current && current.workspace_id === workspace.workspace_id;
      item.className = `workspace-list-item${isCurrent ? ' current' : ''}`;
      const main = document.createElement('div'); main.className = 'workspace-list-main';
      const copy = document.createElement('div'); copy.className = 'workspace-list-copy';
      const strong = document.createElement('strong'); strong.textContent = workspace.name;
      if (!workspace.exists) {
        const marker = document.createElement('span'); marker.className = 'workspace-missing-banner'; marker.textContent = 'MISSING'; strong.appendChild(marker);
      }
      const small = document.createElement('small'); small.textContent = workspace.path;
      copy.append(strong, small);
      const actions = document.createElement('div'); actions.className = 'workspace-list-actions';

      if (!isCurrent && workspace.exists) {
        const open = document.createElement('button'); open.className = 'workspace-mini-button primary'; open.textContent = 'Chuyển';
        open.addEventListener('click', async () => {
          open.disabled = true;
          try {
            const result = await LUNA.call('workspace_switch', workspace.workspace_id);
            if (!result.ok) throw new Error(result.error || 'Không chuyển được Workspace.');
            state.workspace = result.snapshot; renderWorkspace(state.workspace); await refreshStorage();
            LUNA.toast(`Đã chuyển sang ${result.workspace.name}.`, 'success');
          } catch (error) { LUNA.toast(error.message || 'Không chuyển được Workspace.', 'error'); open.disabled = false; }
        });
        actions.appendChild(open);
      }
      if (!workspace.exists) {
        const relink = document.createElement('button'); relink.className = 'workspace-mini-button warning'; relink.textContent = 'Relink';
        relink.addEventListener('click', async () => {
          try {
            const result = await LUNA.call('workspace_relink', workspace.workspace_id, null);
            if (result.cancelled) return;
            if (!result.ok) throw new Error(result.error || 'Relink thất bại.');
            state.workspace = result.snapshot; renderWorkspace(state.workspace); await refreshStorage();
            LUNA.toast('Relink Workspace thành công.', 'success');
          } catch (error) { LUNA.toast(error.message || 'Relink thất bại.', 'error'); }
        });
        actions.appendChild(relink);
      }
      const rename = document.createElement('button'); rename.className = 'workspace-mini-button'; rename.textContent = 'Đổi tên';
      rename.addEventListener('click', () => beginInlineRename(item, workspace)); actions.appendChild(rename);
      main.append(copy, actions); item.appendChild(main); host.appendChild(item);
    });

    const recentHost = $('recentProjects'); recentHost.innerHTML = '';
    const projects = Array.isArray(snapshot.recent_projects) ? snapshot.recent_projects : [];
    if (!projects.length) {
      const empty = document.createElement('div'); empty.className = 'workspace-empty'; empty.textContent = 'Chưa có dự án gần đây.'; recentHost.appendChild(empty);
    } else {
      projects.forEach(project => {
        const row = document.createElement('div'); row.className = 'recent-project-item';
        const copy = document.createElement('div'); const strong = document.createElement('strong'); strong.textContent = project.name || project.project_id;
        const small = document.createElement('small'); small.textContent = project.path || ''; copy.append(strong, small);
        const badge = document.createElement('span'); badge.className = `metric-badge ${project.exists ? 'ready' : 'neutral'}`; badge.textContent = project.exists ? 'READY' : 'MISSING';
        row.append(copy, badge); recentHost.appendChild(row);
      });
    }
  }

  function renderStorage(result) {
    const categories = result && result.categories ? result.categories : {};
    const value = key => formatBytes(categories[key] ? categories[key].bytes : 0);
    $('storageReferences').textContent = value('references');
    $('storageProjects').textContent = value('projects');
    $('storageVoice').textContent = value('voice');
    $('storageAssets').textContent = value('assets');
    $('storageExports').textContent = value('exports');
    $('storageCleanable').textContent = formatBytes(result ? result.cleanable_bytes : 0);
    $('safeCleanupHint').textContent = result && result.truncated
      ? 'Dung lượng được ước tính do Workspace rất lớn; Safe Cleanup vẫn chỉ chạm Cache/Temp/Logs.'
      : 'Không xóa Reference, Project, Prompt, Voice, Asset hoặc Export.';
  }

  async function refreshStorage() {
    try { const result = await LUNA.call('workspace_storage'); if (result && result.ok) renderStorage(result); }
    catch (error) { LUNA.toast(error.message || 'Không đọc được dung lượng.', 'error'); }
  }

  function showWorkspaceCreator(required) {
    creatorRequired = Boolean(required);
    const overlay = $('firstRunOverlay');
    overlay.classList.toggle('required', creatorRequired);
    overlay.classList.add('open'); overlay.setAttribute('aria-hidden', 'false');
    $('firstRunTitle').textContent = creatorRequired ? 'Tạo Workspace đầu tiên' : 'Tạo Workspace mới';
    $('firstRunName').value = creatorRequired ? 'LUNA Voice Workspace' : 'Workspace mới';
    $('firstRunPath').value = '';
    $('firstRunState').textContent = creatorRequired
      ? 'Bạn có thể dùng vị trí mặc định hoặc chọn thư mục riêng.'
      : 'Workspace mới độc lập với dữ liệu của Workspace hiện tại.';
    $('firstRunCreate').classList.remove('busy');
  }

  function hideWorkspaceCreator() {
    if (creatorRequired) return;
    const overlay = $('firstRunOverlay'); overlay.classList.remove('open'); overlay.setAttribute('aria-hidden', 'true');
  }

  function formatDuration(seconds) {
    const value = Number(seconds || 0);
    if (!Number.isFinite(value) || value <= 0) return '—';
    const whole = Math.round(value); const h = Math.floor(whole / 3600); const m = Math.floor((whole % 3600) / 60); const sec = whole % 60;
    return h > 0 ? `${h}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}` : `${m}:${String(sec).padStart(2,'0')}`;
  }

  function collectorStatusLabel(status) {
    return ({WAITING:'Chờ thu thập',PROCESSING:'Đang lấy',COMPLETED:'Hoàn thành',NO_SUBTITLE:'Không phụ đề',FAILED:'Lỗi',CANCELLED:'Đã hủy',PAUSED:'Tạm dừng'})[status] || status || 'Chờ';
  }

  function collectorStatusClass(status) {
    return ({COMPLETED:'completed',PROCESSING:'processing',NO_SUBTITLE:'no-subtitle',FAILED:'failed',CANCELLED:'cancelled',PAUSED:'processing'})[status] || '';
  }

  function renderCollectorRows() {
    const viewport = $('collectorViewport'); const rowsHost = $('collectorRows'); const spacer = $('collectorVirtualSpacer'); const empty = $('collectorEmpty');
    if (!viewport || !rowsHost || !spacer || !empty) return;
    const items = collectorState.filtered;
    empty.classList.toggle('hidden', items.length > 0);
    spacer.style.height = `${items.length * collectorState.rowHeight}px`;
    if (!items.length) { rowsHost.innerHTML = ''; rowsHost.style.transform = 'translateY(0)'; return; }
    const top = viewport.scrollTop; const height = viewport.clientHeight || 330; const overscan = 5;
    const start = Math.max(0, Math.floor(top / collectorState.rowHeight) - overscan);
    const end = Math.min(items.length, Math.ceil((top + height) / collectorState.rowHeight) + overscan);
    rowsHost.innerHTML = ''; rowsHost.style.transform = `translateY(${start * collectorState.rowHeight}px)`;
    for (let index = start; index < end; index += 1) {
      const item = items[index]; const row = document.createElement('article');
      const selectable = item.status !== 'COMPLETED';
      row.className = `collector-row${collectorState.selected.has(item.item_id) ? ' selected' : ''}`;
      const checkCell = document.createElement('label'); checkCell.className = 'collector-check';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = collectorState.selected.has(item.item_id); checkbox.disabled = !selectable;
      checkbox.addEventListener('change', () => { if (checkbox.checked) collectorState.selected.add(item.item_id); else collectorState.selected.delete(item.item_id); renderCollector(); });
      checkCell.appendChild(checkbox);
      const videoCell = document.createElement('div'); videoCell.className = 'collector-video-cell';
      const thumb = document.createElement('img'); thumb.className = 'collector-thumb'; thumb.alt = ''; thumb.loading = 'lazy'; thumb.referrerPolicy = 'no-referrer';
      const safeThumb = safeRemoteImageUrl(item.thumbnail); if (safeThumb) { thumb.src = safeThumb; thumb.addEventListener('error', () => { thumb.removeAttribute('src'); }, {once:true}); }
      const copy = document.createElement('div'); copy.className = 'collector-video-copy'; const title = document.createElement('strong'); title.textContent = item.title || item.video_id;
      const small = document.createElement('small'); small.textContent = item.video_id; copy.append(title, small); videoCell.append(thumb, copy);
      const channel = document.createElement('div'); channel.className = 'collector-channel'; channel.textContent = item.channel || '—';
      const duration = document.createElement('div'); duration.className = 'collector-duration'; duration.textContent = formatDuration(item.duration);
      const status = document.createElement('span'); status.className = `collector-status ${collectorStatusClass(item.status)}`; status.textContent = collectorStatusLabel(item.status); status.title = item.error || '';
      row.append(checkCell, videoCell, channel, duration, status); rowsHost.appendChild(row);
    }
  }

  function renderCollector() {
    const search = String($('collectorSearch')?.value || '').trim().toLocaleLowerCase();
    const filter = $('collectorStatusFilter')?.value || 'all'; const sort = $('collectorSort')?.value || 'default';
    let items = collectorState.items.filter(item => {
      const matchesText = !search || `${item.title || ''} ${item.channel || ''} ${item.video_id || ''}`.toLocaleLowerCase().includes(search);
      const matchesStatus = filter === 'all' || item.status === filter;
      return matchesText && matchesStatus;
    });
    if (sort === 'title') items = [...items].sort((a,b) => String(a.title||'').localeCompare(String(b.title||''), 'vi'));
    else if (sort === 'channel') items = [...items].sort((a,b) => String(a.channel||'').localeCompare(String(b.channel||''), 'vi'));
    else if (sort === 'duration_desc') items = [...items].sort((a,b) => Number(b.duration||0)-Number(a.duration||0));
    collectorState.filtered = items;
    const validIds = new Set(collectorState.items.map(item => item.item_id));
    for (const id of [...collectorState.selected]) if (!validIds.has(id)) collectorState.selected.delete(id);
    $('collectorVideoCount').textContent = String(collectorState.items.length);
    $('collectorSelectedCount').textContent = String(collectorState.selected.size);
    $('collectorReadyCount').textContent = String(collectorState.items.filter(item => item.status === 'COMPLETED').length);
    $('collectorCollectButton').disabled = collectorState.selected.size === 0;
    const scan = collectorState.scan;
    $('collectorScanSummary').textContent = scan ? `${scan.video_count || collectorState.items.length} video · ${scan.source_count || 0} nguồn · ${scan.status}` : 'Chưa có phiên quét.';
    const errors = scan && Array.isArray(scan.errors) ? scan.errors : [];
    $('collectorScanErrors').textContent = errors.length ? `${errors.length} nguồn có cảnh báo · ${errors[0].error || ''}` : '';
    renderCollectorRows(); renderCollectorBatch();
  }

  function renderCollectorBatch() {
    const batch = collectorState.batch; const statusEl = $('collectorBatchStatus');
    if (!batch) {
      $('collectorBatchTitle').textContent = 'Chưa có batch đang chạy'; statusEl.textContent = 'IDLE'; statusEl.className = 'metric-badge neutral';
      $('collectorBatchProgress').textContent = '0 / 0'; $('collectorBatchEta').textContent = 'ETA —'; $('collectorBatchPercent').textContent = '0%'; $('collectorBatchBar').style.width = '0%';
      $('collectorDoneCount').textContent = '0'; $('collectorNoSubtitleCount').textContent = '0'; $('collectorFailedCount').textContent = '0';
      $('collectorPauseButton').disabled = true; $('collectorResumeButton').disabled = true; $('collectorCancelButton').disabled = true; return;
    }
    const total = Number(batch.total || 0); const completed = Number(batch.completed || 0); const pct = total ? Math.round(completed / total * 100) : 0; const counts = batch.counts || {};
    $('collectorBatchTitle').textContent = `Batch transcript · ${total} video`; statusEl.textContent = batch.status || 'RUNNING'; statusEl.className = `metric-badge ${batch.status === 'COMPLETED' ? 'ready' : 'neutral'}`;
    $('collectorBatchProgress').textContent = `${completed} / ${total}`; $('collectorBatchPercent').textContent = `${pct}%`; $('collectorBatchBar').style.width = `${pct}%`;
    let etaText = 'ETA đang tính';
    if (batch.status === 'PAUSED') etaText = 'ETA tạm dừng';
    else if (batch.status === 'COMPLETED') etaText = 'ETA hoàn tất';
    else if (completed > 0 && total > completed && batch.created_at) {
      const elapsed = Math.max(1, Date.now()/1000 - Number(batch.created_at)); const remain = Math.max(0, Math.round((elapsed/completed) * (total-completed)));
      const minutes = Math.floor(remain/60); const seconds = remain%60; etaText = `ETA ~${minutes ? `${minutes}m ` : ''}${seconds}s`;
    }
    $('collectorBatchEta').textContent = etaText;
    $('collectorDoneCount').textContent = String(counts.COMPLETED || 0); $('collectorNoSubtitleCount').textContent = String(counts.NO_SUBTITLE || 0); $('collectorFailedCount').textContent = String((counts.FAILED || 0) + (counts.CANCELLED || 0));
    const running = batch.status === 'RUNNING'; const paused = batch.status === 'PAUSED'; const terminal = ['COMPLETED','CANCELLED'].includes(batch.status);
    $('collectorPauseButton').disabled = !running; $('collectorResumeButton').disabled = !paused; $('collectorCancelButton').disabled = terminal;
    $('collectorBatchDetail').textContent = batch.status === 'COMPLETED' ? 'Batch đã hoàn thành. Transcript thành công đã được lưu bền vững trong Workspace.' : 'Pipeline: Cache → Direct Transcript → yt-dlp Caption Fallback → No Subtitle.';
  }

  function scheduleCollectorPoll() {
    clearTimeout(collectorPollTimer);
    const scanActive = collectorState.scan && ['QUEUED','RUNNING'].includes(collectorState.scan.status);
    const batchActive = collectorState.batch && ['RUNNING','PAUSED'].includes(collectorState.batch.status);
    if (!scanActive && !batchActive) return;
    const delay = document.hidden ? 4000 : (batchActive && collectorState.batch.status === 'PAUSED' ? 1400 : 650);
    collectorPollTimer = setTimeout(async () => { await refreshCollector(true); scheduleCollectorPoll(); }, delay);
  }

  async function refreshCollector(preserveSelection = true) {
    if (!state?.workspace?.current?.exists) return;
    try {
      const result = await LUNA.call('collector_snapshot', collectorState.scan?.scan_id || null);
      if (!result.ok) throw new Error(result.error || 'Không đọc được trạng thái Collector.');
      collectorState.scan = result.scan || null; collectorState.items = Array.isArray(result.items) ? result.items : []; collectorState.batch = result.batch || null;
      if (!preserveSelection) collectorState.selected.clear();
      renderCollector(); scheduleCollectorPoll();
    } catch (error) { LUNA.toast(error.message || 'Không đọc được trạng thái Collector.', 'error'); }
  }

  async function validateCollectorInput() {
    const text = $('collectorInput').value.trim(); const host = $('collectorValidation');
    clearTimeout(collectorValidateTimer);
    if (!text) { host.innerHTML = '<span class="status-dot planned"></span><span>Chưa có nguồn.</span>'; return; }
    collectorValidateTimer = setTimeout(async () => {
      try {
        const result = await LUNA.call('collector_validate_input', text);
        host.innerHTML = '';
        const dot = document.createElement('span'); dot.className = `status-dot ${result.ok ? 'ready' : 'planned'}`;
        const copy = document.createElement('span'); copy.textContent = result.ok ? `${result.sources.length} nguồn hợp lệ${result.errors?.length ? ` · ${result.errors.length} URL bỏ qua` : ''}` : (result.error || 'Nguồn chưa hợp lệ');
        host.append(dot, copy);
      } catch (error) { host.textContent = error.message || 'Không kiểm tra được nguồn.'; }
    }, 220);
  }


  function formatDurationCompact(value) {
    const seconds = Math.max(0, Number(value || 0));
    if (!seconds) return '—';
    const h = Math.floor(seconds / 3600); const m = Math.floor((seconds % 3600) / 60); const s = Math.floor(seconds % 60);
    return h ? `${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}` : `${m}:${String(s).padStart(2,'0')}`;
  }

  function libraryQuery() {
    const stateFilter = $('libraryStateFilter')?.value || 'active';
    return {
      search: $('librarySearch')?.value.trim() || '', sort: $('librarySort')?.value || 'newest',
      channel: $('libraryChannelFilter')?.value || '', language: $('libraryLanguageFilter')?.value || '',
      tag: $('libraryTagFilter')?.value || '', collection_id: $('libraryCollectionFilter')?.value || '',
      favorite: stateFilter === 'favorite', archived: stateFilter === 'archived',
      page: libraryState.page, page_size: libraryState.pageSize
    };
  }

  function updateSelectOptions(id, values, firstLabel, valueKey=null, labelKey=null) {
    const select = $(id); if (!select) return;
    const current = select.value; select.innerHTML = '';
    const first = document.createElement('option'); first.value=''; first.textContent=firstLabel; select.appendChild(first);
    (values || []).forEach(item => {
      const option = document.createElement('option');
      if (valueKey) { option.value = item[valueKey]; option.textContent = labelKey ? item[labelKey] : item[valueKey]; }
      else { option.value = item; option.textContent = item; }
      select.appendChild(option);
    });
    if ([...select.options].some(opt => opt.value === current)) select.value = current;
  }

  function renderLibraryOptions(snapshot) {
    updateSelectOptions('libraryChannelFilter', snapshot.channels || [], 'Tất cả channel');
    updateSelectOptions('libraryLanguageFilter', snapshot.languages || [], 'Tất cả ngôn ngữ');
    updateSelectOptions('libraryTagFilter', snapshot.tags || [], 'Tất cả tag');
    updateSelectOptions('libraryCollectionFilter', snapshot.collections || [], 'Tất cả collection', 'collection_id', 'name');
    updateSelectOptions('libraryBatchCollectionSelect', snapshot.collections || [], 'Collection...', 'collection_id', 'name');
    updateSelectOptions('librarySavedFilterSelect', snapshot.saved_filters || [], 'Saved filters...', 'filter_id', 'name');
    if ($('librarySavedFilterSelect')) $('librarySavedFilterSelect')._savedFilters = snapshot.saved_filters || [];
    const badge = $('libraryFtsBadge'); if (badge) { badge.textContent = snapshot.fts_available ? 'FTS READY' : 'SEARCH FALLBACK'; badge.className = `metric-badge ${snapshot.fts_available ? 'ready' : 'neutral'}`; }
    if ($('librarySearchMode')) $('librarySearchMode').textContent = snapshot.fts_available ? 'FTS' : 'LIKE';
  }

  function libraryCardThumb(item, className) {
    const img = document.createElement('img'); img.className = className; img.alt = ''; img.loading='lazy'; img.referrerPolicy='no-referrer';
    { const safeThumb = safeRemoteImageUrl(item.thumbnail); if (safeThumb) img.src = safeThumb; }
    img.addEventListener('error', () => { img.removeAttribute('src'); img.classList.add('thumb-missing'); });
    return img;
  }

  function toggleLibrarySelection(id, checked) {
    if (checked) libraryState.selected.add(id); else libraryState.selected.delete(id);
    renderLibraryMetrics();
  }

  function renderLibraryMetrics() {
    if ($('libraryTotal')) $('libraryTotal').textContent = String(libraryState.total || 0);
    if ($('librarySelected')) $('librarySelected').textContent = String(libraryState.selected.size);
    if ($('libraryPageMetric')) $('libraryPageMetric').textContent = `${libraryState.pages ? libraryState.page : 0} / ${libraryState.pages || 0}`;
    if ($('libraryPaginationLabel')) $('libraryPaginationLabel').textContent = `Trang ${libraryState.pages ? libraryState.page : 0} / ${libraryState.pages || 0}`;
    if ($('libraryPrevPage')) $('libraryPrevPage').disabled = libraryState.page <= 1;
    if ($('libraryNextPage')) $('libraryNextPage').disabled = !libraryState.pages || libraryState.page >= libraryState.pages;
    if ($('libraryResultSummary')) $('libraryResultSummary').textContent = `${libraryState.total || 0} Reference · ${libraryState.selected.size} đang chọn`;
  }

  function renderLibrary() {
    const host = $('libraryContent'); const empty = $('libraryEmpty'); if (!host || !empty) return;
    host.querySelectorAll('.library-grid,.library-list').forEach(node => node.remove());
    empty.classList.toggle('hidden', libraryState.items.length > 0);
    renderLibraryMetrics();
    if (!libraryState.items.length) return;
    const wrapper = document.createElement('div'); wrapper.className = libraryState.view === 'list' ? 'library-list' : 'library-grid';
    libraryState.items.forEach(item => {
      if (libraryState.view === 'list') {
        const row = document.createElement('article'); row.className = `library-row${libraryState.selected.has(item.reference_id) ? ' selected' : ''}`;
        const check = document.createElement('input'); check.type='checkbox'; check.checked=libraryState.selected.has(item.reference_id); check.addEventListener('click',e=>e.stopPropagation()); check.addEventListener('change',()=>{toggleLibrarySelection(item.reference_id,check.checked); row.classList.toggle('selected',check.checked);});
        const thumb = libraryCardThumb(item,'library-row-thumb');
        const copy = document.createElement('div'); copy.className='library-row-copy'; const title=document.createElement('strong'); title.textContent=item.title||'Untitled'; const meta=document.createElement('small'); meta.textContent=`${item.channel||'—'} · ${item.video_id||''}`; copy.append(title,meta);
        const channel=document.createElement('span'); channel.textContent=item.channel||'—'; const duration=document.createElement('span'); duration.textContent=formatDurationCompact(item.duration); const words=document.createElement('span'); words.textContent=`${Number(item.word_count||0).toLocaleString('vi-VN')} từ`; const lang=document.createElement('span'); lang.textContent=item.language||'—';
        row.append(check,thumb,copy,channel,duration,words,lang); row.addEventListener('click',()=>openLibraryDetail(item.reference_id)); wrapper.appendChild(row);
      } else {
        const card = document.createElement('article'); card.className=`library-card${libraryState.selected.has(item.reference_id)?' selected':''}`;
        const check=document.createElement('input'); check.type='checkbox'; check.className='library-card-check'; check.checked=libraryState.selected.has(item.reference_id); check.addEventListener('click',e=>e.stopPropagation()); check.addEventListener('change',()=>{toggleLibrarySelection(item.reference_id,check.checked);card.classList.toggle('selected',check.checked);});
        const media=document.createElement('div');media.className='library-card-thumb'; const fallback=document.createElement('span');fallback.className='library-card-thumb-fallback';fallback.textContent='LUNA';media.append(fallback,libraryCardThumb(item,'')); if(item.favorite){const star=document.createElement('span');star.className='library-card-favorite';star.textContent='★';media.appendChild(star);}
        const copy=document.createElement('div');copy.className='library-card-copy';const title=document.createElement('strong');title.textContent=item.title||'Untitled';const channel=document.createElement('small');channel.textContent=item.channel||'—';const metas=document.createElement('div');metas.className='library-card-meta';['language','words','duration'].forEach(kind=>{const span=document.createElement('span'); if(kind==='language')span.textContent=item.language||'AUTO';if(kind==='words')span.textContent=`${Number(item.word_count||0).toLocaleString('vi-VN')} từ`;if(kind==='duration')span.textContent=formatDurationCompact(item.duration);metas.appendChild(span);});copy.append(title,channel,metas);card.append(check,media,copy);card.addEventListener('click',()=>openLibraryDetail(item.reference_id));wrapper.appendChild(card);
      }
    });
    host.appendChild(wrapper);
  }

  async function refreshLibrary(preserveSelection=true) {
    if (!state?.workspace?.current?.exists) return;
    try {
      const result = await LUNA.call('library_snapshot', libraryQuery());
      if (!result.ok) throw new Error(result.error || 'Không tải được Reference Library.');
      libraryState.items = Array.isArray(result.items) ? result.items : []; libraryState.total=Number(result.total||0); libraryState.pages=Number(result.pages||0); libraryState.page=Number(result.page||1);
      if (!preserveSelection) libraryState.selected.clear();
      const known = new Set(libraryState.items.map(item=>item.reference_id)); if (!preserveSelection) libraryState.selected.clear();
      renderLibraryOptions(result); renderLibrary();
    } catch (error) { LUNA.toast(error.message || 'Không tải được Reference Library.', 'error'); }
  }

  async function openLibraryDetail(referenceId, offset=0, append=false) {
    try {
      const result = await LUNA.call('library_detail', referenceId, offset, 12000); if (!result.ok) throw new Error(result.error || 'Không mở được Reference.');
      const ref=result.reference; libraryState.detail=ref; const t=ref.transcript||{}; if(append) libraryState.transcriptText += t.text||''; else libraryState.transcriptText=t.text||''; libraryState.transcriptNext=Number(t.next_offset||0);
      $('libraryDetailEmpty').hidden=true; $('libraryDetailContent').hidden=false; $('libraryDetailTitle').textContent=ref.title||'Reference'; $('libraryDetailChannel').textContent=ref.channel||'UNKNOWN CHANNEL'; $('libraryDetailMeta').textContent=`${ref.language||'—'} · ${Number(ref.word_count||0).toLocaleString('vi-VN')} từ · ${formatDurationCompact(ref.duration)}`;
      const img=$('libraryDetailThumb'); img.removeAttribute('src'); {const safeThumb=safeRemoteImageUrl(ref.thumbnail);if(safeThumb)img.src=safeThumb;} img.onerror=()=>img.removeAttribute('src'); $('libraryTagsInput').value=(ref.tags||[]).join(', '); $('libraryNotesInput').value=ref.notes||'';
      $('libraryFavoriteButton').textContent=ref.favorite?'★ Đã yêu thích':'☆ Yêu thích'; $('libraryArchiveButton').textContent=ref.archived?'Khôi phục':'Lưu trữ'; $('libraryAiStatus').textContent=ref.ai_status||'NOT_STARTED'; $('libraryStoryStatus').textContent=ref.story_status||'NOT_STARTED'; $('libraryStoryCount').textContent=String(ref.story_count||0);
      $('libraryTranscript').textContent=t.missing?'[Transcript file đang MISSING — dùng Reindex/Rebuild hoặc Relink Workspace.]':libraryState.transcriptText; $('libraryTranscriptProgress').textContent=`${Math.min(libraryState.transcriptNext,Number(t.total_chars||0)).toLocaleString('vi-VN')} / ${Number(t.total_chars||0).toLocaleString('vi-VN')} ký tự`; $('libraryLoadMoreTranscript').hidden=!t.has_more; $('librarySourceUrl').textContent=ref.canonical_url||ref.source_url||'';
    } catch(error){LUNA.toast(error.message||'Không mở được Reference.','error');}
  }

  async function saveLibraryMetadata() {
    const ref=libraryState.detail;if(!ref)return; const tags=$('libraryTagsInput').value.split(',').map(x=>x.trim()).filter(Boolean); const notes=$('libraryNotesInput').value;
    $('librarySaveMetaButton').disabled=true; $('libraryDetailSaveState').textContent='Đang lưu...';
    try{const r=await LUNA.call('library_update',ref.reference_id,{tags,notes});if(!r.ok)throw new Error(r.error||'Không lưu được metadata.');libraryState.detail={...ref,...r.reference};$('libraryDetailSaveState').textContent='Đã lưu metadata; transcript nguồn không thay đổi.';await refreshLibrary(true);LUNA.toast('Đã lưu metadata Reference.','success');}catch(e){$('libraryDetailSaveState').textContent='Không lưu được.';LUNA.toast(e.message||'Không lưu được metadata.','error');}finally{$('librarySaveMetaButton').disabled=false;}
  }

  async function libraryBatch(action,payload={}) {
    const ids=[...libraryState.selected];if(!ids.length){LUNA.toast('Hãy chọn ít nhất một Reference.','error');return;}
    try{const r=await LUNA.call('library_batch_action',ids,action,payload);if(!r.ok)throw new Error(r.error||'Batch action thất bại.');await refreshLibrary(true);LUNA.toast(`Đã cập nhật ${r.updated||0} Reference.`,'success');}catch(e){LUNA.toast(e.message||'Batch action thất bại.','error');}
  }

  function openLibraryDeleteConfirm(){if(!libraryState.detail)return;$('libraryConfirmOverlay').classList.add('open');$('libraryConfirmOverlay').setAttribute('aria-hidden','false');}
  function closeLibraryDeleteConfirm(){$('libraryConfirmOverlay').classList.remove('open');$('libraryConfirmOverlay').setAttribute('aria-hidden','true');}
  async function deleteCurrentReference(deleteFiles){const ref=libraryState.detail;if(!ref)return;try{const r=await LUNA.call('library_delete',ref.reference_id,deleteFiles);if(!r.ok)throw new Error(r.error||'Không xóa được Reference.');libraryState.selected.delete(ref.reference_id);libraryState.detail=null;$('libraryDetailContent').hidden=true;$('libraryDetailEmpty').hidden=false;closeLibraryDeleteConfirm();await refreshLibrary(true);LUNA.toast(deleteFiles?'Đã đưa Reference và file nguồn vào Recovery Vault.':'Đã xóa Reference khỏi Library; file nguồn được giữ lại và có thể Undo.','success');window.dispatchEvent(new CustomEvent('luna:data-safety-refresh'));}catch(e){LUNA.toast(e.message||'Không xóa được Reference.','error');}}

  const storySectionLabels = {
    sources:['READ-ONLY SOURCES','Reference nguồn'], configuration:['STORY CONFIGURATION','Cấu hình sản xuất'], analysis:['AI ANALYSIS','Story Analysis'],
    character_bible:['STORY BIBLE','Character Bible'], setting_bible:['STORY BIBLE','Setting Bible'], outline:['STORY PLAN','Outline'], parts:['SEQUENTIAL WRITER','Story Parts'],
    story_memory:['CONTINUITY','Story Memory'], validation:['QUALITY CONTROL','Validation'], final_story:['FINAL OUTPUT','Final Story'], voice:['VOICE PIPELINE','Voice'],
    scenes:['VISUAL PLANNING','Scenes'], production:['PRODUCTION','Production'], export_history:['EXPORT','Export History']
  };

  function storyConfigFromUi() {
    return {
      part_count:Number($('storyPartCount')?.value||21), total_words:Number($('storyTotalWords')?.value||6300), total_minutes:Number($('storyTotalMinutes')?.value||42),
      words_per_minute:Number($('storyWpm')?.value||150), language:$('storyLanguage')?.value.trim()||'American English', style:$('storyStyle')?.value.trim()||'Cinematic',
      tone:$('storyTone')?.value.trim()||'Emotional', cinematic_intensity:Number($('storyCinematic')?.value||70), emotion:Number($('storyEmotion')?.value||70), tension:Number($('storyTension')?.value||65),
      normal_part_words:Number($('storyNormalWords')?.value||300), climax_part_words:Number($('storyClimaxWords')?.value||500), ending_part_words:Number($('storyEndingWords')?.value||350),
      custom_instructions:$('storyInstructions')?.value||''
    };
  }

  function storySetConfig(config) {
    const map={storyPartCount:'part_count',storyTotalWords:'total_words',storyTotalMinutes:'total_minutes',storyWpm:'words_per_minute',storyLanguage:'language',storyStyle:'style',storyTone:'tone',storyNormalWords:'normal_part_words',storyClimaxWords:'climax_part_words',storyEndingWords:'ending_part_words',storyCinematic:'cinematic_intensity',storyEmotion:'emotion',storyTension:'tension',storyInstructions:'custom_instructions'};
    Object.entries(map).forEach(([id,key])=>{const el=$(id);if(el)el.value=config?.[key]??'';});
    if($('storyCinematicValue'))$('storyCinematicValue').value=String(config?.cinematic_intensity??70);
    if($('storyEmotionValue'))$('storyEmotionValue').value=String(config?.emotion??70);
    if($('storyTensionValue'))$('storyTensionValue').value=String(config?.tension??65);
  }

  function storyPopulateProjects(projects,currentId='') {
    const select=$('storyProjectSelect'); if(!select)return; const previous=currentId||select.value; select.innerHTML='';
    if(!projects.length){const option=document.createElement('option');option.value='';option.textContent='Chưa có Story Project';select.appendChild(option);select.disabled=true;return;}
    select.disabled=false; projects.forEach(project=>{const option=document.createElement('option');option.value=project.project_id;option.textContent=project.name;select.appendChild(option);});
    if(projects.some(project=>project.project_id===previous))select.value=previous; else select.value=projects[0].project_id;
  }

  function renderStorySources(sources) {
    const host=$('storySourceList'); if(!host)return; host.innerHTML='';
    (sources||[]).forEach(source=>{const row=document.createElement('article');row.className='story-source-item';const img=document.createElement('img');img.className='story-source-thumb';img.alt='';{const safeThumb=safeRemoteImageUrl(source.thumbnail);if(safeThumb)img.src=safeThumb;}img.onerror=()=>img.removeAttribute('src');const copy=document.createElement('div');copy.className='story-source-copy';const title=document.createElement('strong');title.textContent=source.title||source.reference_id;const meta=document.createElement('small');meta.textContent=`${source.channel||'—'} · ${Number(source.word_count||0).toLocaleString('vi-VN')} từ · ${source.language||'—'}`;copy.append(title,meta);const lock=document.createElement('span');lock.className='story-source-lock';lock.textContent='READ ONLY';row.append(img,copy,lock);host.appendChild(row);});
    if(!(sources||[]).length){host.innerHTML='<div class="workspace-empty">Project chưa có Reference nguồn.</div>';}
  }

  function showStoryTab(tab) {
    storyState.activeTab=tab||'configuration';
    document.querySelectorAll('[data-story-tab]').forEach(button=>button.classList.toggle('active',button.dataset.storyTab===storyState.activeTab));
    document.querySelectorAll('[data-story-panel]').forEach(panel=>panel.classList.remove('active'));
    const directPanel=document.querySelector(`[data-story-panel="${storyState.activeTab}"]`);
    if(directPanel && storyState.activeTab!=='placeholder') directPanel.classList.add('active');
    else {
      const panel=document.querySelector('[data-story-panel="placeholder"]'); panel?.classList.add('active');
      const [eyebrow,title]=storySectionLabels[storyState.activeTab]||['STORY MODULE','Module']; const doc=storyState.current?.documents?.[storyState.activeTab]||{};
      if($('storyPlaceholderEyebrow'))$('storyPlaceholderEyebrow').textContent=eyebrow;if($('storyPlaceholderTitle'))$('storyPlaceholderTitle').textContent=title;
      if($('storyPlaceholderState')){$('storyPlaceholderState').textContent=String(doc.state||'NOT_STARTED').replaceAll('_',' ');$('storyPlaceholderState').className=`metric-badge ${['COMPLETED','APPROVED','READY'].includes(doc.state)?'ready':'neutral'}`;}
      if($('storyPlaceholderText'))$('storyPlaceholderText').textContent=`${title} đã có persistent state riêng trong Story Project. Module chuyên trách ở lệnh sau sẽ ghi dữ liệu qua public Story Project service mà không sửa Reference nguồn.`;
    }
    if(storyState.current) LUNA.call('story_update',storyState.current.project_id,{current_stage:storyState.activeTab}).catch(()=>{});
  }

  function renderStoryProject(project) {
    storyState.current=project||null; const has=Boolean(project); $('storyEmpty').hidden=has; $('storyProjectContent').hidden=!has;
    ['storyDuplicateButton','storySaveVersionButton'].forEach(id=>{if($(id))$(id).disabled=!has;});
    if(!has){$('storyProjectName').disabled=true;$('storyProjectName').value='';$('storySourceCount').textContent='0';$('storyPartCountMetric').textContent='—';$('storyProgressMetric').textContent='0%';$('storyProjectStatus').textContent='NO PROJECT';$('storyVersionSelect').disabled=true;return;}
    $('storyProjectName').disabled=false;$('storyProjectName').value=project.name||'';$('storySourceCount').textContent=String(project.source_count||project.sources?.length||0);$('storyPartCountMetric').textContent=String(project.configuration?.part_count||'—');$('storyProgressMetric').textContent=`${project.progress?.percent||0}%`;$('storyProjectStatus').textContent=project.status||'DRAFT';$('storyProjectStatus').className='metric-badge ready';
    storySetConfig(project.configuration||{});renderStorySources(project.sources||[]);
    Object.entries(project.documents||{}).forEach(([key,doc])=>{const id='storyState'+key[0].toUpperCase()+key.slice(1);const el=$(id);if(el)el.textContent=String(doc.state||'NOT_STARTED').replaceAll('_',' ');});
    if($('storyStateSources'))$('storyStateSources').textContent='READY';if($('storyStateConfiguration'))$('storyStateConfiguration').textContent='READY';
    const versions=project.versions||[];const select=$('storyVersionSelect');select.innerHTML='';if(!versions.length){const o=document.createElement('option');o.value='';o.textContent='Chưa có version';select.appendChild(o);select.disabled=true;}else{select.disabled=false;versions.forEach(v=>{const o=document.createElement('option');o.value=v.version_id;o.textContent=`v${v.revision} · ${v.label}`;select.appendChild(o);});}
    $('storyCompareVersionButton').disabled=!versions.length;$('storyRollbackButton').disabled=!versions.length;$('storyVersionInfo').textContent=versions.length?`${versions.length} version · bản mới nhất: ${versions[0].label}`:'Chưa có version.';
    showStoryTab(project.current_stage&&storySectionLabels[project.current_stage]?project.current_stage:(storyState.activeTab||'configuration'));
  }

  async function refreshStories(openProjectId=null) {
    try{const list=await LUNA.call('story_list');if(!list.ok)throw new Error(list.error||'Không tải được Story Projects.');storyState.projects=Array.isArray(list.projects)?list.projects:[];const target=openProjectId||storyState.current?.project_id||list.current_project_id||storyState.projects[0]?.project_id||'';storyPopulateProjects(storyState.projects,target);if(!target){renderStoryProject(null);return;}const detail=await LUNA.call('story_detail',target);if(!detail.ok)throw new Error(detail.error||'Không mở được Story Project.');renderStoryProject(detail.project);if($('storyProjectSelect'))$('storyProjectSelect').value=detail.project.project_id;}
    catch(error){renderStoryProject(null);LUNA.toast(error.message||'Không tải được Story Projects.','error');}
  }

  LUNA.openStoryProject = async projectId => { if(!projectId)return; await refreshStories(projectId); LUNA.navigate('story'); LUNA.call('workspace_save_last_view','story').catch(()=>{}); };

  async function createStoryFromReferences(referenceIds) {
    const ids=[...new Set((referenceIds||[]).filter(Boolean))];if(!ids.length){LUNA.toast('Hãy chọn ít nhất một Reference.','error');return;}
    try{const result=await LUNA.call('story_create',ids,{});if(!result.ok)throw new Error(result.error||'Không tạo được Story Project.');libraryState.selected.clear();await refreshLibrary(true);await refreshStories(result.project.project_id);LUNA.navigate('story');LUNA.call('workspace_save_last_view','story').catch(()=>{});LUNA.toast(`Đã tạo Story “${result.project.name}”.`,'success',3600);}
    catch(error){LUNA.toast(error.message||'Không tạo được Story Project.','error',5000);}
  }

  function scheduleStoryAutosave() {
    if(!storyState.current)return;clearTimeout(storySaveTimer);$('storyAutosaveState').textContent='Có thay đổi chưa lưu...';
    storySaveTimer=setTimeout(async()=>{if(!storyState.current)return;$('storyAutosaveState').textContent='Đang autosave...';try{const result=await LUNA.call('story_update',storyState.current.project_id,{name:$('storyProjectName').value.trim()||storyState.current.name,configuration:storyConfigFromUi()});if(!result.ok)throw new Error(result.error||'Autosave thất bại.');storyState.current=result.project;$('storyPartCountMetric').textContent=String(result.project.configuration.part_count);$('storyAutosaveState').textContent='Đã autosave';storyState.projects=storyState.projects.map(p=>p.project_id===result.project.project_id?{...p,name:result.project.name,configuration:result.project.configuration}:p);storyPopulateProjects(storyState.projects,result.project.project_id);}catch(error){$('storyAutosaveState').textContent='Autosave lỗi';LUNA.toast(error.message||'Không autosave được Story.','error');}},360);
  }

  async function saveStoryVersion() {
    if(!storyState.current)return;try{const result=await LUNA.call('story_create_version',storyState.current.project_id,`Manual ${new Date().toLocaleString('vi-VN')}`);if(!result.ok)throw new Error(result.error||'Không lưu được Version.');await refreshStories(storyState.current.project_id);LUNA.toast(`Đã lưu Version ${result.version.revision}.`,'success');}catch(error){LUNA.toast(error.message||'Không lưu được Version.','error');}
  }

  async function loadState() {
    await LUNA.waitForBridge();
    window.LUNA_WELCOME?.stage(2);
    state = await LUNA.call('get_bootstrap_state');
    if (!state || !state.ok) throw new Error('Core không trả trạng thái hợp lệ.');
    const app = state.app;
    $('versionLabel').textContent = `v${app.version}`;
    $('coreVersion').textContent = `Core ${app.version}`;
    $('diagApp').textContent = `${app.name} ${app.version}`;
    $('diagState').textContent = String(app.state || 'ready').toUpperCase();
    $('diagRecovery').textContent = app.recovered_unclean ? 'RECOVERED' : 'CLEAN';
    applyAppearance(state.appearance || {});
    renderQueue(state.jobs || []);
    renderWorkspace(state.workspace || {});

    const lastView = (state.workspace && state.workspace.last_view) || 'overview';
    if (!state.workspace?.first_run && state.workspace?.current?.exists) LUNA.navigate(lastView);
    if (state.workspace?.first_run) showWorkspaceCreator(true);
    else if (state.workspace?.current && !state.workspace.current.exists) {
      LUNA.openDrawer('workspace');
      LUNA.toast('Workspace hiện tại đã bị di chuyển hoặc không còn tồn tại. Hãy Relink.', 'error', 6500);
    }
    if (app.recovered_unclean) LUNA.toast('LUNA đã phục hồi sau phiên đóng chưa hoàn tất.', 'success', 4200);
    // Storage scan is requested when opening the Workspace drawer, not at startup.
  }

  function scheduleAppearanceSave() {
    clearTimeout(saveTimer);
    $('appearanceSaveState').textContent = 'Đang lưu thay đổi...';
    $('appearanceSaveState').className = 'save-state saving';
    saveTimer = setTimeout(async () => {
      const payload = {
        darkness: Number($('darknessRange').value), blur: Number($('blurRange').value),
        transparency: Number($('transparencyRange').value), glow: Number($('glowRange').value),
        motion: Number($('motionRange').value), reduced_effects: $('reducedEffects').checked,
        ...($('welcomeSettings') && !$('welcomeSettings').hidden ? {welcome_enabled: $('welcomeEnabled').checked} : {})
      };
      applyAppearance({...state.appearance, ...payload});
      try {
        const result = await LUNA.call('save_appearance', payload);
        if (result.ok) { state.appearance = result.appearance; applyAppearance(result.appearance); }
        $('appearanceSaveState').textContent = 'Đã lưu.'; $('appearanceSaveState').className = 'save-state saved';
      } catch (error) {
        $('appearanceSaveState').textContent = 'Không lưu được.'; $('appearanceSaveState').className = 'save-state';
        LUNA.toast(error.message || 'Không lưu được Appearance.', 'error');
      }
    }, 180);
  }

  function bindEvents() {
    document.querySelectorAll('[data-view]').forEach(button => button.addEventListener('click', () => {
      const view = button.dataset.view; LUNA.navigate(view); LUNA.call('workspace_save_last_view', view).catch(() => {}); if (view === 'library') refreshLibrary(true); if (view === 'story') refreshStories();
    }));
    document.querySelectorAll('[data-route]').forEach(card => card.addEventListener('click', () => {
      const view = card.dataset.route; LUNA.navigate(view); LUNA.call('workspace_save_last_view', view).catch(() => {}); if(view==='story') refreshStories();
    }));
    document.querySelectorAll('[data-drawer]').forEach(button => button.addEventListener('click', () => LUNA.openDrawer(button.dataset.drawer)));
    document.querySelectorAll('.drawer-close').forEach(button => button.addEventListener('click', LUNA.closeDrawers));
    $('drawerBackdrop').addEventListener('click', LUNA.closeDrawers);
    $('notificationButton').addEventListener('click', () => LUNA.openDrawer('notifications'));
    $('workspaceButton').addEventListener('click', () => { LUNA.openDrawer('workspace'); refreshStorage(); });
    $('startFlowButton')?.addEventListener('click', () => { LUNA.navigate('collect'); $('collectorInput')?.focus(); });

    $('collectorInput')?.addEventListener('input', validateCollectorInput);
    $('collectorSearch')?.addEventListener('input', renderCollector);
    $('collectorStatusFilter')?.addEventListener('change', renderCollector);
    $('collectorSort')?.addEventListener('change', renderCollector);
    $('collectorViewport')?.addEventListener('scroll', renderCollectorRows, {passive:true});
    $('collectorSelectAll')?.addEventListener('click', () => { collectorState.filtered.filter(item => item.status !== 'COMPLETED').forEach(item => collectorState.selected.add(item.item_id)); renderCollector(); });
    $('collectorClearSelection')?.addEventListener('click', () => { collectorState.selected.clear(); renderCollector(); });
    $('collectorScanButton')?.addEventListener('click', async () => {
      const button = $('collectorScanButton'); const text = $('collectorInput').value.trim();
      if (!state?.workspace?.current?.exists) { LUNA.toast('Hãy tạo hoặc Relink Workspace trước.', 'error'); return; }
      if (!text) { LUNA.toast('Hãy dán URL YouTube trước khi quét.', 'error'); $('collectorInput').focus(); return; }
      button.disabled = true; button.querySelector('span').textContent = 'Đang tạo phiên quét...'; collectorState.selected.clear();
      try {
        const result = await LUNA.call('collector_scan', {input:text});
        if (!result.ok) throw new Error(result.error || 'Không bắt đầu được phiên quét.');
        collectorState.scan = {scan_id:result.scan_id,status:'QUEUED',source_count:result.source_count,video_count:0,errors:result.input_errors||[]}; collectorState.items = [];
        renderCollector(); scheduleCollectorPoll(); LUNA.toast(`Đang quét ${result.source_count} nguồn YouTube.`, 'success');
      } catch (error) { LUNA.toast(error.message || 'Không quét được nguồn.', 'error'); }
      finally { button.disabled = false; button.querySelector('span').textContent = 'Quét nguồn'; }
    });
    $('collectorCollectButton')?.addEventListener('click', async () => {
      const button = $('collectorCollectButton'); if (!collectorState.selected.size) return;
      button.disabled = true;
      try {
        const result = await LUNA.call('collector_collect', {item_ids:[...collectorState.selected], preferred_language:$('collectorLanguage').value});
        if (!result.ok) throw new Error(result.error || 'Không tạo được batch transcript.');
        collectorState.batch = result.batch; collectorState.selected.clear(); renderCollector(); scheduleCollectorPoll(); LUNA.toast('Batch transcript đã bắt đầu.', 'success');
      } catch (error) { LUNA.toast(error.message || 'Không bắt đầu được transcript.', 'error'); renderCollector(); }
    });
    $('collectorPauseButton')?.addEventListener('click', async () => { const id=collectorState.batch?.batch_id; if(!id)return; const r=await LUNA.call('collector_pause',id); if(r.ok){collectorState.batch=r.batch;renderCollectorBatch();} else LUNA.toast(r.error||'Không Pause được batch.','error'); });
    $('collectorResumeButton')?.addEventListener('click', async () => { const id=collectorState.batch?.batch_id; if(!id)return; const r=await LUNA.call('collector_resume',id); if(r.ok){collectorState.batch=r.batch;renderCollectorBatch();scheduleCollectorPoll();} else LUNA.toast(r.error||'Không Resume được batch.','error'); });
    $('collectorCancelButton')?.addEventListener('click', async () => { const id=collectorState.batch?.batch_id; if(!id)return; const r=await LUNA.call('collector_cancel',id); if(r.ok){collectorState.batch=r.batch;renderCollectorBatch();LUNA.toast('Đã yêu cầu hủy batch.','info');} else LUNA.toast(r.error||'Không Cancel được batch.','error'); });

    $('librarySearch')?.addEventListener('input',()=>{clearTimeout(librarySearchTimer);librarySearchTimer=setTimeout(()=>{libraryState.page=1;refreshLibrary(false);},220);});
    ['librarySort','libraryChannelFilter','libraryLanguageFilter','libraryTagFilter','libraryCollectionFilter','libraryStateFilter'].forEach(id=>$(id)?.addEventListener('change',()=>{libraryState.page=1;refreshLibrary(false);}));
    $('libraryGridButton')?.addEventListener('click',()=>{libraryState.view='grid';$('libraryGridButton').classList.add('active');$('libraryListButton').classList.remove('active');renderLibrary();});
    $('libraryListButton')?.addEventListener('click',()=>{libraryState.view='list';$('libraryListButton').classList.add('active');$('libraryGridButton').classList.remove('active');renderLibrary();});
    $('librarySelectPage')?.addEventListener('click',()=>{libraryState.items.forEach(item=>libraryState.selected.add(item.reference_id));renderLibrary();});
    $('libraryClearSelection')?.addEventListener('click',()=>{libraryState.selected.clear();renderLibrary();});
    $('libraryPrevPage')?.addEventListener('click',()=>{if(libraryState.page>1){libraryState.page-=1;refreshLibrary(true);}});
    $('libraryNextPage')?.addEventListener('click',()=>{if(libraryState.page<libraryState.pages){libraryState.page+=1;refreshLibrary(true);}});
    $('libraryCreateStorySelected')?.addEventListener('click',()=>createStoryFromReferences([...libraryState.selected]));
    $('libraryCreateBatchStory')?.addEventListener('click',()=>{const ids=[...libraryState.selected];if(!ids.length){LUNA.toast('Hãy chọn ít nhất một Reference để tạo Batch Story.','error');return;}window.dispatchEvent(new CustomEvent('luna:open-batch-story',{detail:{referenceIds:ids}}));});
    $('libraryCreateStoryButton')?.addEventListener('click',()=>{if(libraryState.detail)createStoryFromReferences([libraryState.detail.reference_id]);});
    $('libraryFavoriteSelected')?.addEventListener('click',()=>libraryBatch('favorite'));
    $('libraryArchiveSelected')?.addEventListener('click',()=>libraryBatch('archive'));
    $('libraryTagSelected')?.addEventListener('click',()=>{const tags=$('libraryBatchTagInput').value.split(',').map(x=>x.trim()).filter(Boolean);if(!tags.length){LUNA.toast('Nhập tag trước khi gắn.','error');return;}libraryBatch('tags',{tags});});
    $('libraryCollectionSelected')?.addEventListener('click',()=>{const cid=$('libraryBatchCollectionSelect').value;if(!cid){LUNA.toast('Hãy chọn Collection.','error');return;}libraryBatch('collection_add',{collection_id:cid});});
    $('libraryCreateCollectionButton')?.addEventListener('click',async()=>{const name=$('libraryNewCollectionName').value.trim();if(!name){LUNA.toast('Nhập tên Collection.','error');return;}try{const r=await LUNA.call('library_create_collection',name);if(!r.ok)throw new Error(r.error||'Không tạo được Collection.');$('libraryNewCollectionName').value='';await refreshLibrary(true);LUNA.toast('Đã tạo Collection.','success');}catch(e){LUNA.toast(e.message||'Không tạo được Collection.','error');}});
    $('librarySaveFilterButton')?.addEventListener('click',async()=>{const q=libraryQuery();const label=q.search?`Tìm: ${q.search.slice(0,28)}`:`Bộ lọc ${new Date().toLocaleTimeString('vi-VN',{hour:'2-digit',minute:'2-digit'})}`;try{const r=await LUNA.call('library_save_filter',label,q);if(!r.ok)throw new Error(r.error||'Không lưu được bộ lọc.');LUNA.toast(`Đã lưu “${label}”.`,'success');}catch(e){LUNA.toast(e.message||'Không lưu được bộ lọc.','error');}});
    $('librarySavedFilterSelect')?.addEventListener('change',()=>{const select=$('librarySavedFilterSelect');const saved=(select._savedFilters||[]).find(item=>item.filter_id===select.value);if(!saved)return;const q=saved.query||{};$('librarySearch').value=q.search||'';$('librarySort').value=q.sort||'newest';$('libraryChannelFilter').value=q.channel||'';$('libraryLanguageFilter').value=q.language||'';$('libraryTagFilter').value=q.tag||'';$('libraryCollectionFilter').value=q.collection_id||'';$('libraryStateFilter').value=q.archived?'archived':q.favorite?'favorite':'active';libraryState.page=1;refreshLibrary(false);});
    $('libraryRebuildButton')?.addEventListener('click',async()=>{const b=$('libraryRebuildButton');b.disabled=true;b.textContent='Đang rebuild...';try{const r=await LUNA.call('library_rebuild',false);if(!r.ok)throw new Error(r.error||'Rebuild thất bại.');await refreshLibrary(false);LUNA.toast(`Rebuild xong · ${r.ingested||0} artifact · ${(r.errors||[]).length} cảnh báo.`,'success',4200);}catch(e){LUNA.toast(e.message||'Rebuild thất bại.','error');}finally{b.disabled=false;b.textContent='Reindex / Rebuild';}});
    $('librarySaveMetaButton')?.addEventListener('click',saveLibraryMetadata);
    $('libraryFavoriteButton')?.addEventListener('click',async()=>{const ref=libraryState.detail;if(!ref)return;const r=await LUNA.call('library_update',ref.reference_id,{favorite:!ref.favorite});if(r.ok){await openLibraryDetail(ref.reference_id);await refreshLibrary(true);}});
    $('libraryArchiveButton')?.addEventListener('click',async()=>{const ref=libraryState.detail;if(!ref)return;const r=await LUNA.call('library_update',ref.reference_id,{archived:!ref.archived});if(r.ok){await openLibraryDetail(ref.reference_id);await refreshLibrary(true);}});
    $('libraryLoadMoreTranscript')?.addEventListener('click',()=>{if(libraryState.detail)openLibraryDetail(libraryState.detail.reference_id,libraryState.transcriptNext,true);});
    $('libraryDeleteButton')?.addEventListener('click',openLibraryDeleteConfirm);
    $('libraryConfirmCancel')?.addEventListener('click',closeLibraryDeleteConfirm);
    $('libraryDeleteMetadataOnly')?.addEventListener('click',()=>deleteCurrentReference(false));
    $('libraryDeleteWithFiles')?.addEventListener('click',()=>deleteCurrentReference(true));
    $('libraryConfirmOverlay')?.addEventListener('click',event=>{if(event.target===$('libraryConfirmOverlay'))closeLibraryDeleteConfirm();});

    $('batchStoryButton')?.addEventListener('click',()=>window.dispatchEvent(new CustomEvent('luna:open-batch-story',{detail:{referenceIds:[]}})));
    $('storyGoLibraryButton')?.addEventListener('click',()=>{LUNA.navigate('library');LUNA.call('workspace_save_last_view','library').catch(()=>{});refreshLibrary(true);});
    $('storyProjectSelect')?.addEventListener('change',()=>{const id=$('storyProjectSelect').value;if(id)refreshStories(id);});
    $('storyProjectName')?.addEventListener('input',scheduleStoryAutosave);
    ['storyPartCount','storyTotalWords','storyTotalMinutes','storyWpm','storyLanguage','storyStyle','storyTone','storyNormalWords','storyClimaxWords','storyEndingWords','storyInstructions'].forEach(id=>$(id)?.addEventListener('input',scheduleStoryAutosave));
    ['storyCinematic','storyEmotion','storyTension'].forEach(id=>$(id)?.addEventListener('input',()=>{const out=$(id+'Value');if(out)out.value=$(id).value;scheduleStoryAutosave();}));
    document.querySelectorAll('[data-story-tab]').forEach(button=>button.addEventListener('click',()=>showStoryTab(button.dataset.storyTab)));
    $('storySaveVersionButton')?.addEventListener('click',saveStoryVersion);
    $('storyDuplicateButton')?.addEventListener('click',async()=>{if(!storyState.current)return;try{const r=await LUNA.call('story_duplicate',storyState.current.project_id,`${storyState.current.name} · Copy`);if(!r.ok)throw new Error(r.error||'Không nhân bản được Story.');await refreshStories(r.project.project_id);LUNA.toast('Đã nhân bản Story Project.','success');}catch(e){LUNA.toast(e.message||'Không nhân bản được Story.','error');}});
    $('storyCompareVersionButton')?.addEventListener('click',async()=>{if(!storyState.current||!$('storyVersionSelect').value)return;try{const r=await LUNA.call('story_compare_versions',storyState.current.project_id,$('storyVersionSelect').value,null);if(!r.ok)throw new Error(r.error||'Không so sánh được Version.');const c=r.comparison;const configCount=Object.keys(c.configuration_changes||{}).length;const sectionCount=(c.section_changes||[]).length;$('storyVersionInfo').textContent=`So với hiện tại: ${configCount} thay đổi cấu hình · ${sectionCount} section thay đổi${c.name_changed?' · tên Project khác':''}.`;}catch(e){LUNA.toast(e.message||'Không so sánh được Version.','error');}});
    $('storyRollbackButton')?.addEventListener('click',async()=>{const button=$('storyRollbackButton');if(!storyState.current||!$('storyVersionSelect').value)return;if(button.dataset.confirm!=='yes'){button.dataset.confirm='yes';button.textContent='Nhấn lại để Rollback';clearTimeout(storyRollbackTimer);storyRollbackTimer=setTimeout(()=>{button.dataset.confirm='';button.textContent='Rollback';},4500);return;}button.dataset.confirm='';button.textContent='Rollback';clearTimeout(storyRollbackTimer);try{const r=await LUNA.call('story_rollback',storyState.current.project_id,$('storyVersionSelect').value);if(!r.ok)throw new Error(r.error||'Rollback thất bại.');renderStoryProject(r.project);await refreshStories(r.project.project_id);LUNA.toast('Đã rollback Story Project và giữ backup trước rollback.','success',4200);}catch(e){LUNA.toast(e.message||'Rollback thất bại.','error');}});

    $('newWorkspaceButton').addEventListener('click', () => showWorkspaceCreator(false));
    $('firstRunCancel').addEventListener('click', hideWorkspaceCreator);
    $('firstRunChooseFolder').addEventListener('click', async () => {
      try {
        const result = await LUNA.call('workspace_choose_folder');
        if (result.ok) { $('firstRunPath').value = result.path; $('firstRunState').textContent = 'LUNA sẽ dùng chính thư mục này làm Workspace.'; }
      } catch (error) { LUNA.toast(error.message || 'Không mở được trình chọn thư mục.', 'error'); }
    });
    $('firstRunCreate').addEventListener('click', async () => {
      const button = $('firstRunCreate');
      const name = $('firstRunName').value.trim();
      if (!name) { $('firstRunState').textContent = 'Hãy nhập tên Workspace.'; $('firstRunName').focus(); return; }
      button.classList.add('busy'); $('firstRunState').textContent = 'Đang tạo cấu trúc Workspace an toàn...';
      try {
        const result = await LUNA.call('workspace_create', {name, path: $('firstRunPath').value.trim()});
        if (!result.ok) throw new Error(result.error || 'Không tạo được Workspace.');
        state.workspace = result.snapshot; creatorRequired = false;
        $('firstRunOverlay').classList.remove('open', 'required'); $('firstRunOverlay').setAttribute('aria-hidden', 'true');
        renderWorkspace(state.workspace); LUNA.navigate('overview'); await refreshStorage();
        LUNA.toast(`Workspace “${result.workspace.name}” đã sẵn sàng.`, 'success', 3800);
      } catch (error) {
        $('firstRunState').textContent = error.message || 'Không tạo được Workspace.'; LUNA.toast(error.message || 'Không tạo được Workspace.', 'error');
      } finally { button.classList.remove('busy'); }
    });

    $('refreshStorageButton').addEventListener('click', refreshStorage);
    // P004 compatibility contract: workspace_safe_cleanup remains available in the native bridge, while P021 routes UI cleanup through safety preview/confirm.
    $('safeCleanupButton').addEventListener('click', async () => {
      const button = $('safeCleanupButton');
      if (!button.dataset.actionId) {
        try {
          const preview = await LUNA.call('safety_prepare_action','SAFE_CLEANUP',{});
          if (!preview.ok) throw new Error(preview.error || 'Không Preview được Safe Cleanup.');
          button.dataset.actionId = preview.action.action_id; button.textContent = 'Xác nhận dọn Cache/Temp/Logs';
          $('safeCleanupHint').textContent = `${preview.action.summary} Ước tính ${formatBytes(preview.action.scope?.estimated_bytes||0)}.`;
          clearTimeout(cleanupConfirmTimer); cleanupConfirmTimer = setTimeout(() => { button.dataset.actionId=''; button.textContent='Dọn an toàn'; $('safeCleanupHint').textContent='Không xóa Reference, Project, Prompt, Voice, Asset hoặc Export.'; }, 10000);
        } catch(error){LUNA.toast(error.message||'Không Preview được Safe Cleanup.','error');}
        return;
      }
      const actionId=button.dataset.actionId; button.dataset.actionId=''; button.disabled=true; button.textContent='Đang dọn...'; clearTimeout(cleanupConfirmTimer);
      try {
        const result = await LUNA.call('safety_confirm_action',actionId);
        if (!result.ok) throw new Error(result.error || 'Safe Cleanup thất bại.');
        const detail=result.action?.result||{};
        LUNA.toast(`Đã dọn ${formatBytes(detail.removed_bytes)} dữ liệu tái tạo.`, 'success');
        if (detail.failed && detail.failed.length) LUNA.toast(`${detail.failed.length} mục đang được sử dụng nên được giữ lại.`, 'info');
        await refreshStorage(); window.dispatchEvent(new CustomEvent('luna:data-safety-refresh'));
      } catch (error) { LUNA.toast(error.message || 'Safe Cleanup thất bại.', 'error'); }
      finally { button.disabled = false; button.textContent = 'Dọn an toàn'; $('safeCleanupHint').textContent='Không xóa Reference, Project, Prompt, Voice, Asset hoặc Export.'; }
    });

    $('minimizeButton').addEventListener('click', () => LUNA.call('window_minimize').catch(() => {}));
    $('maximizeButton').addEventListener('click', () => LUNA.call('window_toggle_maximize').catch(() => {}));
    $('closeButton').addEventListener('click', () => LUNA.call('window_close').catch(() => {}));
    $('titlebar').addEventListener('dblclick', event => { if (!event.target.closest('.no-drag')) LUNA.call('window_toggle_maximize').catch(() => {}); });

    Object.values(ranges).forEach(([rangeId, outputId, suffix]) => {
      $(rangeId).addEventListener('input', event => { $(outputId).value = `${event.target.value}${suffix}`; scheduleAppearanceSave(); });
    });
    $('reducedEffects').addEventListener('change', scheduleAppearanceSave);
    $('welcomeEnabled')?.addEventListener('change', scheduleAppearanceSave);

    $('chooseBackground').addEventListener('click', async () => {
      try {
        const result = await LUNA.call('choose_background');
        if (result.ok) { state.appearance = result.appearance; applyAppearance(result.appearance); LUNA.toast('Đã áp dụng nền cá nhân.', 'success'); }
        else if (!result.cancelled) LUNA.toast(result.error || 'Không thể chọn nền.', 'error');
      } catch (error) { LUNA.toast(error.message || 'Không thể chọn nền.', 'error'); }
    });
    $('clearBackground').addEventListener('click', async () => {
      try {
        const result = await LUNA.call('clear_background');
        if (result.ok) { state.appearance = result.appearance; applyAppearance(result.appearance); LUNA.toast('Đã trở về nền LUNA mặc định.', 'success'); }
      } catch (error) { LUNA.toast(error.message || 'Không thể đặt lại nền.', 'error'); }
    });

    document.addEventListener('contextmenu', event => event.preventDefault());
    document.addEventListener('keydown', event => {
      const key = event.key.toLowerCase();
      if (event.key === 'Escape') { if (!creatorRequired) hideWorkspaceCreator(); LUNA.closeDrawers(); }
      if (event.key === 'F12' || (event.ctrlKey && event.shiftKey && ['i','j','c'].includes(key)) || (event.ctrlKey && key === 'l')) event.preventDefault();
    });
  }

  LUNA.storyUi = {
    refresh: refreshStories,
    showTab: showStoryTab,
    current: () => storyState.current,
    saveConfig: async (projectId, configuration) => {
      const result = await LUNA.call('story_update', projectId, {configuration});
      if (result?.ok) { renderStoryProject(result.project); await refreshStories(projectId); }
      return result;
    }
  };


  function applyAppMode(){
    const mode=new URLSearchParams(window.location.search||'').get('mode')||'';
    if(mode!=='voice')return false;
    document.body.classList.add('voice-standalone');
    document.title='LUNA Voice Studio';
    document.querySelectorAll('[data-view]').forEach(b=>b.classList.toggle('active',b.dataset.view==='voice'));
    document.querySelectorAll('[data-view-panel]').forEach(p=>p.classList.toggle('active',p.dataset.viewPanel==='voice'));
    return true;
  }

  function applyVisibilityPerformancePolicy() {
    const hidden = Boolean(document.hidden);
    document.body.classList.toggle('app-inactive', hidden);
    const video = $('backgroundVideo');
    if (video) {
      if (hidden || document.body.classList.contains('reduced-effects') || document.body.classList.contains('luna-focused')) video.pause();
      else if (video.src && Number(getComputedStyle(video).opacity || 0) > 0) video.play().catch(() => {});
    }
    if (!hidden) {
      updateClock();
    }
  }

  function scheduleClock() {
    clearTimeout(clockTimer);
    clockTimer = setTimeout(() => { updateClock(); scheduleClock(); }, document.hidden ? 15000 : 1000);
  }

  const clockFormat = new Intl.DateTimeFormat('vi-VN', {hour:'2-digit', minute:'2-digit', second:'2-digit', hour12:false});
  function updateClock() {
    if(!document.hidden) $('clock').textContent = clockFormat.format(new Date());
  }

  async function init() {
    if (initialized) return; initialized = true;
    try {
      bindEvents(); updateClock(); scheduleClock();
      document.addEventListener('visibilitychange', applyVisibilityPerformancePolicy, {passive:true});
      applyVisibilityPerformancePolicy();
      await loadState();
      try { await window.pywebview?.api?.startup_ready?.(true); } catch (_) {}
      window.LUNA_WELCOME?.finish('ready');
    } catch (error) {
      try { await window.pywebview?.api?.startup_ready?.(false); } catch (_) {}
      window.LUNA_WELCOME?.finish('error');
      LUNA.toast(error.message || 'Không thể kết nối LUNA Core.', 'error', 6000);
    }
  }

  window.addEventListener('pywebviewready', init, {once:true});
  setTimeout(() => { if (window.pywebview) init(); }, 600);
})();

/* LUNA V28.11 · APPEARANCE THEMES
   Adds color themes to the existing Appearance drawer without changing
   Darkness / Blur / Glass / Glow / Motion behavior. */
(() => {
  const THEME_KEY = 'luna_appearance_theme_v1';
  const CSS_ID = 'luna-v2811-theme-css';
  const $ = id => document.getElementById(id);

  const THEMES = {
    galaxy: {
      name: 'LUNA Galaxy', note: 'Xanh thiên hà · Tím ánh kim',
      accent: '#839cff', strong: '#b7cbff', secondary: '#b18cf7', mint: '#79ffd7',
      bg0: '#090d26', bg1: '#10152c', bg2: '#141932',
      rgb: '131,156,255', secondaryRgb: '177,140,247'
    },
    original: {
      name: 'LUNA Original',
      note: 'Tím · Cyan',
      accent: '#9a8cff',
      strong: '#b9adff',
      secondary: '#68e8ff',
      mint: '#79ffd7',
      bg0: '#040510',
      bg1: '#080b19',
      bg2: '#10162a',
      rgb: '154,140,255',
      secondaryRgb: '104,232,255'
    },
    ocean: {
      name: 'Ocean',
      note: 'Blue · Cyan',
      accent: '#4d9cff',
      strong: '#8bc8ff',
      secondary: '#4fe1ff',
      mint: '#74f1d4',
      bg0: '#03101a',
      bg1: '#071827',
      bg2: '#0d2438',
      rgb: '77,156,255',
      secondaryRgb: '79,225,255'
    },
    aurora: {
      name: 'Aurora',
      note: 'Violet · Mint',
      accent: '#8174ff',
      strong: '#afa6ff',
      secondary: '#47e1c7',
      mint: '#8dffd8',
      bg0: '#050913',
      bg1: '#091526',
      bg2: '#10243a',
      rgb: '129,116,255',
      secondaryRgb: '71,225,199'
    },
    rose: {
      name: 'Rose',
      note: 'Rose · Orchid',
      accent: '#f36fa9',
      strong: '#ff9bc6',
      secondary: '#be8cff',
      mint: '#79e7d5',
      bg0: '#10060d',
      bg1: '#190b17',
      bg2: '#281126',
      rgb: '243,111,169',
      secondaryRgb: '190,140,255'
    },
    emerald: {
      name: 'Emerald',
      note: 'Emerald · Aqua',
      accent: '#39cda1',
      strong: '#83efcc',
      secondary: '#4bbcff',
      mint: '#75ffd1',
      bg0: '#03100d',
      bg1: '#071a17',
      bg2: '#0d2a25',
      rgb: '57,205,161',
      secondaryRgb: '75,188,255'
    },
    sunset: {
      name: 'Sunset',
      note: 'Orange · Coral',
      accent: '#ff8a57',
      strong: '#ffc06f',
      secondary: '#ff6594',
      mint: '#74e5d0',
      bg0: '#120905',
      bg1: '#1c0e0a',
      bg2: '#2b1712',
      rgb: '255,138,87',
      secondaryRgb: '255,101,148'
    },
    champagne: {
      name: 'Champagne',
      note: 'Gold · Teal',
      accent: '#d6b46d',
      strong: '#f1d99c',
      secondary: '#71c9c1',
      mint: '#96e2c6',
      bg0: '#0d0b07',
      bg1: '#17130c',
      bg2: '#272014',
      rgb: '214,180,109',
      secondaryRgb: '113,201,193'
    },
    midnight: {
      name: 'Midnight',
      note: 'Indigo · Ice',
      accent: '#6f82f5',
      strong: '#a7b4ff',
      secondary: '#8ecbdf',
      mint: '#9bdccf',
      bg0: '#02050b',
      bg1: '#060b15',
      bg2: '#0c1422',
      rgb: '111,130,245',
      secondaryRgb: '142,203,223'
    }
  };

  function injectCss() {
    if ($(CSS_ID)) return;
    const link = document.createElement('link');
    link.id = CSS_ID;
    link.rel = 'stylesheet';
    link.href = 'css/v28-11-appearance-themes.css';
    document.head.appendChild(link);
  }

  function validTheme(id) {
    return Object.prototype.hasOwnProperty.call(THEMES, id) ? id : 'galaxy';
  }

  function currentTheme() {
    try { return validTheme(localStorage.getItem(THEME_KEY) || 'galaxy'); }
    catch (_) { return 'galaxy'; }
  }

  function applyTheme(id, persist=true, announce=false) {
    id = validTheme(id);
    const t = THEMES[id];
    const root = document.documentElement;

    root.dataset.lunaTheme = id;
    root.style.setProperty('--accent', t.accent);
    root.style.setProperty('--accent-strong', t.strong);
    root.style.setProperty('--cyan', t.secondary);
    root.style.setProperty('--mint', t.mint);
    root.style.setProperty('--bg-0', t.bg0);
    root.style.setProperty('--bg-1', t.bg1);
    root.style.setProperty('--bg-2', t.bg2);
    root.style.setProperty('--luna-theme-accent', t.accent);
    root.style.setProperty('--luna-theme-accent-strong', t.strong);
    root.style.setProperty('--luna-theme-secondary', t.secondary);
    root.style.setProperty('--luna-theme-accent-rgb', t.rgb);
    root.style.setProperty('--luna-theme-secondary-rgb', t.secondaryRgb);
    root.style.setProperty('--luna-theme-bg0', t.bg0);
    root.style.setProperty('--luna-theme-bg1', t.bg1);
    root.style.setProperty('--luna-theme-bg2', t.bg2);

    if (persist) {
      try { localStorage.setItem(THEME_KEY, id); } catch (_) {}
    }

    document.querySelectorAll('.luna-theme-card').forEach(card => {
      const active = card.dataset.theme === id;
      card.classList.toggle('active', active);
      card.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    const selected = $('lunaThemeSelected');
    if (selected) selected.textContent = `${t.name} · ${t.note}`;

    const save = $('appearanceSaveState');
    if (save && announce) {
      save.textContent = `Đã lưu chủ đề ${t.name}.`;
      save.className = 'save-state saved';
    }

    window.dispatchEvent(new CustomEvent('luna:theme-change', {
      detail: {id, name:t.name}
    }));
  }

  function themeCard(id, t) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'luna-theme-card';
    b.dataset.theme = id;
    b.setAttribute('aria-pressed', 'false');
    b.innerHTML = `
      <span class="luna-theme-preview" style="
        --preview-a:${t.accent};
        --preview-b:${t.secondary};
        --preview-bg:${t.bg1};
        --preview-strong:${t.strong};
      ">
        <i></i><i></i><i></i>
        <em></em>
      </span>
      <span class="luna-theme-copy">
        <strong>${t.name}</strong>
        <small>${t.note}</small>
      </span>
      <span class="luna-theme-check">✓</span>`;
    b.addEventListener('click', () => applyTheme(id, true, true));
    return b;
  }

  function buildThemeSection() {
    const drawer = $('settingsDrawer');
    if (!drawer || $('lunaThemeSection')) return false;
    const content = drawer.querySelector('.drawer-content');
    if (!content) return false;

    const firstSection = content.querySelector('.settings-section');
    const section = document.createElement('section');
    section.id = 'lunaThemeSection';
    section.className = 'settings-section luna-theme-section';
    section.innerHTML = `
      <div class="section-heading luna-theme-heading">
        <div>
          <strong>Chủ đề LUNA</strong>
          <small>Chọn màu yêu thích.</small>
        </div>
        <button class="ghost-button compact" id="lunaThemeReset" type="button">Mặc định</button>
      </div>
      <div class="luna-theme-grid" id="lunaThemeGrid" aria-label="Các chủ đề màu LUNA"></div>
      <div class="luna-theme-selected">
        <span>Đang dùng</span>
        <strong id="lunaThemeSelected">LUNA Galaxy</strong>
      </div>`;

    if (firstSection && firstSection.nextSibling) {
      content.insertBefore(section, firstSection.nextSibling);
    } else {
      content.appendChild(section);
    }

    const grid = $('lunaThemeGrid');
    Object.entries(THEMES).forEach(([id,t]) => grid.appendChild(themeCard(id,t)));

    $('lunaThemeReset')?.addEventListener('click', () => applyTheme('galaxy', true, true));
    applyTheme(currentTheme(), false, false);
    return true;
  }

  function boot() {
    injectCss();
    applyTheme(currentTheme(), false, false);
    if (buildThemeSection()) return true;
    return Boolean($('lunaThemeSection'));
  }

  injectCss();
  // The main app.js is loaded at the bottom of index.html, so theme can be applied
  // immediately and then retried briefly for robustness on alternate shells.
  boot();
  let tries = 0;
  const timer = setInterval(() => {
    tries += 1;
    if (boot() || tries > 40) clearInterval(timer);
  }, 100);

  window.LUNA_APPEARANCE_THEMES = {
    list: () => Object.keys(THEMES).map(id => ({id, ...THEMES[id]})),
    get: currentTheme,
    set: id => applyTheme(id, true, true)
  };
})();
