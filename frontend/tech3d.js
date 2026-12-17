/**
 * Server Partition Cloud — Theme Controller (crisp SVG icons, zero emojis) & Subtle Backdrop Parallax
 */
(function () {
  const THEME_KEY = 'partition_ui_theme';
  const ICON_SUN = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>';
  const ICON_MOON = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>';

  function applyTheme(theme) {
    const t = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', t);
    try { localStorage.setItem(THEME_KEY, t); } catch (_) {}
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      const icon = btn.querySelector('.theme-icon');
      const label = btn.querySelector('.theme-label');
      if (icon) icon.innerHTML = t === 'dark' ? ICON_SUN : ICON_MOON;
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
      tx = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * -10;
      ty = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * -7;
    }, { passive: true });

    function tick() {
      cx += (tx - cx) * 0.05;
      cy += (ty - cy) * 0.05;
      const tr = `scale(1.03) translate3d(${cx.toFixed(2)}px, ${cy.toFixed(2)}px, 0)`;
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
