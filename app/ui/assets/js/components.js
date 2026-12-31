(() => {
  const LUNA = window.LUNA = window.LUNA || {};

  LUNA.toast = function(message, type = 'info', timeout = 2600) {
    const host = document.getElementById('toastStack');
    if (!host) return;
    const node = document.createElement('div');
    node.className = `toast ${type}`;
    node.textContent = message;
    host.appendChild(node);
    window.setTimeout(() => {
      node.style.opacity = '0';
      node.style.transform = 'translateY(8px)';
      window.setTimeout(() => node.remove(), 220);
    }, timeout);
  };

  LUNA.openDrawer = function(name) {
    document.querySelectorAll('[data-drawer-panel]').forEach(el => el.classList.toggle('open', el.dataset.drawerPanel === name));
    document.getElementById('drawerBackdrop')?.classList.add('open');
  };

  LUNA.closeDrawers = function() {
    document.querySelectorAll('[data-drawer-panel]').forEach(el => el.classList.remove('open'));
    document.getElementById('drawerBackdrop')?.classList.remove('open');
  };

  LUNA.navigate = function(view) {
    document.querySelectorAll('[data-view]').forEach(el => el.classList.toggle('active', el.dataset.view === view));
    document.querySelectorAll('[data-view-panel]').forEach(el => el.classList.toggle('active', el.dataset.viewPanel === view));
  };
})();
