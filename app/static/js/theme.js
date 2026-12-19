(function () {
  const root = document.documentElement;
  const system = window.matchMedia('(prefers-color-scheme: dark)');
  function apply(theme) {
    if (theme !== 'dark' && theme !== 'light') theme = system.matches ? 'dark' : 'light';
    root.dataset.theme = theme;
    root.style.colorScheme = theme;
  }
  function restore() {
    let preference;
    try { preference = localStorage.getItem('theme'); } catch {}
    apply(preference);
  }
  restore();
  system.addEventListener('change', restore);
  window.addEventListener('storage', event => {
    if (event.key === 'theme' || event.key === null) restore();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) restore(); });
  window.toggleTheme = function () {
    apply(root.dataset.theme === 'dark' ? 'light' : 'dark');
    try { localStorage.setItem('theme', root.dataset.theme); } catch {}
  };
})();
