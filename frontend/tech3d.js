/**
 * Server Partition Cloud — Theme Controller & Subtle Depth Parallax for Real Server-Room Backdrops
 */
(function () {
  const THEME_KEY = 'partition_ui_theme';

  function applyTheme(theme) {
    const t = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', t);
    try { localStorage.setItem(THEME_KEY, t); } catch (_) {}
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      const icon = btn.querySelector('.theme-icon');
      const label = btn.querySelector('.theme-label');
      if (icon) icon.textContent = t === 'dark' ? '☀️' : '🌙';
      if (label) label.textContent = t === 'dark' ? 'Light' : 'Dark';
    });
  }

  function initTheme() {
    let saved = 'light';
    try {
      const v = localStorage.getItem(THEME_KEY);
      if (v === 'dark' || v === 'light') saved = v;
    } catch (_) {}
    applyTheme(saved);
  }

  window.ServerTheme = {
    init: initTheme,
    toggle: function () {
      const cur = document.documentElement.getAttribute('data-theme') || 'light';
      applyTheme(cur === 'dark' ? 'light' : 'dark');
    },
    set: applyTheme,
  };

  initTheme();

  function initParallax() {
    const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (prefersReduced || window.matchMedia('(pointer: coarse)').matches) return;

    const layers = document.querySelectorAll('.backdrop-photo');
    if (!layers.length) return;

    let tx = 0, ty = 0, cx = 0, cy = 0;
    window.addEventListener('mousemove', (e) => {
      tx = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * -14;
      ty = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * -10;
    }, { passive: true });

    function tick() {
      cx += (tx - cx) * 0.06;
      cy += (ty - cy) * 0.06;
      const tr = `scale(1.04) translate3d(${cx.toFixed(2)}px, ${cy.toFixed(2)}px, 0)`;
      layers.forEach((el) => { el.style.transform = tr; });
      requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      initTheme();
      initParallax();
    });
  } else {
    initTheme();
    initParallax();
  }
})();
