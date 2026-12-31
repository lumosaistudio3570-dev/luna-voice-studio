(() => {
  const LUNA = window.LUNA = window.LUNA || {};

  // WKWebView (macOS) applies this page's CSP to scripts injected by pywebview, and pywebview builds
  // its API with new Function(). Build the same API with closures there, so the CSP stays strict.
  let native = window.pywebview;
  const withoutEval = p => {
    if (!p || p.platform !== 'cocoa') return p;
    p._createApi = list => list.forEach(({ func }) => {
      const path = func.split('.'), name = path.pop();
      const owner = path.reduce((o, k) => (o[k] = o[k] || {}), p.api);
      p._returnValuesCallbacks[func] = {};
      owner[name] = (...args) => {
        const id = String(Math.random()).substring(2);
        const promise = new Promise((resolve, reject) => p._checkValue(func, resolve, reject, id));
        p._jsApiCallback(func, args, id);
        return promise;
      };
    });
    return p;
  };
  Object.defineProperty(window, 'pywebview', { configurable: true, get: () => native, set: value => { native = withoutEval(value); } });

  function api() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  // pywebview gắn các hàm vào window.pywebview.api dần dần và báo xong bằng sự kiện 'pywebviewready'.
  let ready = false;
  window.addEventListener('pywebviewready', () => { ready = true; }, { once: true });
  const hasMethod = name => { const b = api(); return !!(b && typeof b[name] === 'function'); };

  // Security boundary: keep the native webview on LUNA's trusted local document.
  // File/network access is mediated by explicit native bridge methods.
  window.addEventListener('dragover', event => event.preventDefault(), {capture:true});
  window.addEventListener('drop', event => event.preventDefault(), {capture:true});
  document.addEventListener('click', event => {
    const anchor = event.target && event.target.closest ? event.target.closest('a[href]') : null;
    if (anchor) event.preventDefault();
  }, {capture:true});

  LUNA.bridgeReady = () => Boolean(api()) && (ready || hasMethod('get_bootstrap_state'));

  // Chờ đúng hàm cần gọi xuất hiện (tối đa 20 giây) thay vì thất bại ngay khi bridge chưa gắn xong.
  LUNA.call = async function(method, ...args) {
    const deadline = Date.now() + 20000;
    while (!hasMethod(method)) {
      if (Date.now() > deadline) throw new Error('Native bridge chưa sẵn sàng.');
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    return api()[method](...args);
  };

  LUNA.waitForBridge = function(timeoutMs = 20000) {
    return new Promise((resolve, reject) => {
      const started = Date.now();
      const probe = () => {
        if (LUNA.bridgeReady()) return resolve(true);
        if (Date.now() - started > timeoutMs) return reject(new Error('Không kết nối được Native Bridge.'));
        setTimeout(probe, 40);
      };
      probe();
    });
  };
})();
