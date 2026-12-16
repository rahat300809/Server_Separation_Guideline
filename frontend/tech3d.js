/**
 * Server Partition Cloud — 3D Perspective Data Center Server Room Engine
 * Renders a realistic receding server-room aisle with left & right 42U racks,
 * tiled reflective floor, ceiling light bays, connected Ethernet patch ports,
 * and live blinking link/activity LEDs. Adapts instantly to Light & Dark themes.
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

  function initServerRoomCanvas() {
    const canvas = document.getElementById('techBgCanvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let W = 0, H = 0, dpr = Math.min(window.devicePixelRatio || 1, 2);
    function resize() {
      W = window.innerWidth;
      H = window.innerHeight;
      canvas.width = Math.floor(W * dpr);
      canvas.height = Math.floor(H * dpr);
      canvas.style.width = W + 'px';
      canvas.style.height = H + 'px';
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resize();
    window.addEventListener('resize', resize);

    let mx = 0, my = 0, tx = 0, ty = 0;
    window.addEventListener('mousemove', (e) => {
      tx = (e.clientX / Math.max(1, W) - 0.5) * 2;
      ty = (e.clientY / Math.max(1, H) - 0.5) * 2;
    }, { passive: true });

    // Pre-generate deterministic LED states for 2 sides x 9 racks x 14 blades x 6 ports
    const RACKS_PER_SIDE = 9;
    const BLADES_PER_RACK = 14;
    const PORTS_PER_BLADE = 6;

    const ledSpecs = [];
    let seed = 1337;
    function rand() {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      return seed / 4294967296;
    }

    for (let s = 0; s < 2; s++) {
      for (let r = 0; r < RACKS_PER_SIDE; r++) {
        for (let b = 0; b < BLADES_PER_RACK; b++) {
          const isSwitchBlade = (b === 2 || b === 7 || b === 11);
          for (let p = 0; p < PORTS_PER_BLADE; p++) {
            const rnd = rand();
            let kind = 'green';
            if (isSwitchBlade) {
              kind = rnd < 0.52 ? 'green' : (rnd < 0.84 ? 'amber' : 'cyan');
            } else {
              kind = rnd < 0.45 ? 'cyan' : (rnd < 0.78 ? 'green' : 'amber');
            }
            ledSpecs.push({
              kind,
              phase: rand() * Math.PI * 2,
              speed: 1.5 + rand() * 6.5,
              alwaysOn: rand() < 0.38,
              connected: rand() < 0.82,
            });
          }
        }
      }
    }

    function project3D(x, y, z, vpX, vpY, fov) {
      const scale = fov / Math.max(0.15, z);
      return {
        x: vpX + x * scale,
        y: vpY + y * scale,
        s: scale,
      };
    }

    function drawQuad(p1, p2, p3, p4, fill, stroke, lineW) {
      ctx.beginPath();
      ctx.moveTo(p1.x, p1.y);
      ctx.lineTo(p2.x, p2.y);
      ctx.lineTo(p3.x, p3.y);
      ctx.lineTo(p4.x, p4.y);
      ctx.closePath();
      if (fill) {
        ctx.fillStyle = fill;
        ctx.fill();
      }
      if (stroke) {
        ctx.strokeStyle = stroke;
        ctx.lineWidth = lineW || 1;
        ctx.stroke();
      }
    }

    function render(timeMs) {
      const t = prefersReduced ? 0 : timeMs * 0.001;
      mx += (tx - mx) * 0.05;
      my += (ty - my) * 0.05;

      const isDark = (document.documentElement.getAttribute('data-theme') || 'light') === 'dark';
      const vpX = W * 0.5 + mx * 24;
      const vpY = H * 0.44 + my * 14;
      const fov = Math.max(W, H) * 0.62;

      const corridorHalfW = 1.65;
      const floorY = 1.12;
      const ceilY = -1.05;
      const zNear = 0.52;
      const zFar = 7.4;

      // 1. Base Backdrop (Bright clean server-hall white vs Deep Midnight NOC)
      const bgGrad = ctx.createLinearGradient(0, 0, 0, H);
      if (isDark) {
        bgGrad.addColorStop(0, '#070b14');
        bgGrad.addColorStop(0.45, '#0b1220');
        bgGrad.addColorStop(1, '#090e1a');
      } else {
        bgGrad.addColorStop(0, '#dbeafe');
        bgGrad.addColorStop(0.38, '#f1f5f9');
        bgGrad.addColorStop(0.55, '#ffffff');
        bgGrad.addColorStop(1, '#e8eef5');
      }
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, W, H);

      // Soft vanishing corridor glow at end of hallway
      const glow = ctx.createRadialGradient(vpX, vpY, 8, vpX, vpY, Math.max(W, H) * 0.36);
      if (isDark) {
        glow.addColorStop(0, 'rgba(14, 165, 233, 0.20)');
        glow.addColorStop(0.5, 'rgba(13, 148, 136, 0.07)');
        glow.addColorStop(1, 'rgba(7, 11, 20, 0)');
      } else {
        glow.addColorStop(0, 'rgba(255, 255, 255, 0.95)');
        glow.addColorStop(0.42, 'rgba(224, 242, 254, 0.55)');
        glow.addColorStop(1, 'rgba(241, 245, 249, 0)');
      }
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, W, H);

      // 2. Ceiling with recessed data-center light fixtures
      const cFL = project3D(-corridorHalfW, ceilY, zNear, vpX, vpY, fov);
      const cFR = project3D(corridorHalfW, ceilY, zNear, vpX, vpY, fov);
      const cBL = project3D(-corridorHalfW, ceilY, zFar, vpX, vpY, fov);
      const cBR = project3D(corridorHalfW, ceilY, zFar, vpX, vpY, fov);
      const ceilGrad = ctx.createLinearGradient(0, 0, 0, vpY);
      if (isDark) {
        ceilGrad.addColorStop(0, '#0b1426');
        ceilGrad.addColorStop(1, '#0f1c33');
      } else {
        ceilGrad.addColorStop(0, '#bfdbfe');
        ceilGrad.addColorStop(1, '#eff6ff');
      }
      drawQuad(cFL, cFR, cBR, cBL, ceilGrad, null);

      // Ceiling light panels receding into depth
      for (let i = 0; i < 8; i++) {
        const z1 = 0.85 + i * 0.72;
        const z2 = z1 + 0.36;
        const l1 = project3D(-0.42, ceilY, z1, vpX, vpY, fov);
        const l2 = project3D(0.42, ceilY, z1, vpX, vpY, fov);
        const l3 = project3D(0.42, ceilY, z2, vpX, vpY, fov);
        const l4 = project3D(-0.42, ceilY, z2, vpX, vpY, fov);
        drawQuad(
          l1, l2, l3, l4,
          isDark ? 'rgba(56, 189, 248, 0.18)' : 'rgba(255, 255, 255, 0.92)',
          isDark ? 'rgba(56, 189, 248, 0.25)' : 'rgba(148, 163, 184, 0.35)',
          1
        );
      }

      // 3. Reflective Tiled Data-Center Floor
      const fFL = project3D(-corridorHalfW, floorY, zNear, vpX, vpY, fov);
      const fFR = project3D(corridorHalfW, floorY, zNear, vpX, vpY, fov);
      const fBL = project3D(-corridorHalfW, floorY, zFar, vpX, vpY, fov);
      const fBR = project3D(corridorHalfW, floorY, zFar, vpX, vpY, fov);
      const floorGrad = ctx.createLinearGradient(0, vpY, 0, H);
      if (isDark) {
        floorGrad.addColorStop(0, '#0c1524');
        floorGrad.addColorStop(1, '#09101d');
      } else {
        floorGrad.addColorStop(0, '#ffffff');
        floorGrad.addColorStop(0.55, '#f1f5f9');
        floorGrad.addColorStop(1, '#dde5ef');
      }
      drawQuad(fFL, fFR, fBR, fBL, floorGrad, null);

      // Floor tile lines (converging + horizontal)
      ctx.lineWidth = 1;
      ctx.strokeStyle = isDark ? 'rgba(148, 163, 184, 0.11)' : 'rgba(100, 116, 139, 0.18)';
      for (let gx = -3; gx <= 3; gx++) {
        const x = (gx / 3) * corridorHalfW;
        const p1 = project3D(x, floorY, zNear, vpX, vpY, fov);
        const p2 = project3D(x, floorY, zFar, vpX, vpY, fov);
        ctx.beginPath();
        ctx.moveTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.stroke();
      }
      for (let gz = 0; gz < 12; gz++) {
        const z = zNear + gz * 0.56;
        const p1 = project3D(-corridorHalfW, floorY, z, vpX, vpY, fov);
        const p2 = project3D(corridorHalfW, floorY, z, vpX, vpY, fov);
        ctx.beginPath();
        ctx.moveTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
        ctx.stroke();
      }

      // 4. Left & Right 3D Server Rack Rows (drawn back-to-front for accurate depth)
      let ledCursorBase = 0;
      const rackDepth = 0.68;
      const rackGap = 0.05;

      for (let sideIdx = 0; sideIdx < 2; sideIdx++) {
        const sign = sideIdx === 0 ? -1 : 1; // -1 = left wall, +1 = right wall
        const xWall = sign * corridorHalfW;

        for (let r = RACKS_PER_SIDE - 1; r >= 0; r--) {
          const z1 = zNear + r * (rackDepth + rackGap);
          const z2 = z1 + rackDepth;
          const depthFade = Math.max(0.18, 1 - r * 0.095);

          // Outer aluminum / dark steel cabinet frame
          const top1 = project3D(xWall, ceilY + 0.06, z1, vpX, vpY, fov);
          const top2 = project3D(xWall, ceilY + 0.06, z2, vpX, vpY, fov);
          const bot2 = project3D(xWall, floorY, z2, vpX, vpY, fov);
          const bot1 = project3D(xWall, floorY, z1, vpX, vpY, fov);

          const frameFill = isDark
            ? `rgba(22, 31, 48, ${(0.94 * depthFade + 0.06).toFixed(2)})`
            : `rgba(226, 232, 240, ${(0.95 * depthFade + 0.05).toFixed(2)})`;
          const frameStroke = isDark
            ? `rgba(71, 85, 105, ${(0.55 * depthFade).toFixed(2)})`
            : `rgba(100, 116, 139, ${(0.52 * depthFade).toFixed(2)})`;
          drawQuad(top1, top2, bot2, bot1, frameFill, frameStroke, 1.2);

          // Inner recessed dark server chassis bay
          const insetZ1 = z1 + 0.065;
          const insetZ2 = z2 - 0.065;
          const bayTop = ceilY + 0.14;
          const bayBot = floorY - 0.09;

          const iT1 = project3D(xWall, bayTop, insetZ1, vpX, vpY, fov);
          const iT2 = project3D(xWall, bayTop, insetZ2, vpX, vpY, fov);
          const iB2 = project3D(xWall, bayBot, insetZ2, vpX, vpY, fov);
          const iB1 = project3D(xWall, bayBot, insetZ1, vpX, vpY, fov);

          drawQuad(
            iT1, iT2, iB2, iB1,
            isDark ? '#060a12' : '#0f172a',
            isDark ? 'rgba(56, 189, 248, 0.22)' : 'rgba(15, 23, 42, 0.45)',
            1
          );

          // 1U Server Blades + Ethernet Switch Ports + Blinking LEDs
          const bayH = bayBot - bayTop;
          const bladeStep = bayH / BLADES_PER_RACK;

          for (let b = 0; b < BLADES_PER_RACK; b++) {
            const by1 = bayTop + b * bladeStep + bladeStep * 0.12;
            const by2 = bayTop + (b + 1) * bladeStep - bladeStep * 0.12;
            const bMidY = (by1 + by2) * 0.5;

            // Subtle horizontal blade separator on closer racks
            if (r < 6) {
              const s1 = project3D(xWall, by2, insetZ1, vpX, vpY, fov);
              const s2 = project3D(xWall, by2, insetZ2, vpX, vpY, fov);
              ctx.strokeStyle = 'rgba(148, 163, 184, 0.18)';
              ctx.lineWidth = 0.8;
              ctx.beginPath();
              ctx.moveTo(s1.x, s1.y);
              ctx.lineTo(s2.x, s2.y);
              ctx.stroke();
            }

            // Draw connected Ethernet port LEDs & disk activity lights
            const portCountToDraw = r < 4 ? PORTS_PER_BLADE : (r < 7 ? 4 : 2);
            for (let p = 0; p < portCountToDraw; p++) {
              const specIdx = ((sideIdx * RACKS_PER_SIDE + r) * BLADES_PER_RACK + b) * PORTS_PER_BLADE + p;
              const spec = ledSpecs[specIdx % ledSpecs.length];
              if (!spec.connected) continue;

              const frac = (p + 0.65) / (portCountToDraw + 0.4);
              const lz = insetZ1 + (insetZ2 - insetZ1) * frac;
              const lp = project3D(xWall, bMidY, lz, vpX, vpY, fov);

              const pulse = spec.alwaysOn
                ? 0.88
                : (Math.sin(t * spec.speed + spec.phase) > -0.15 ? 0.95 : 0.18);

              let color = `rgba(16, 185, 129, ${(pulse * depthFade).toFixed(2)})`; // Ethernet Link Green
              if (spec.kind === 'amber') {
                color = `rgba(245, 158, 11, ${(pulse * depthFade).toFixed(2)})`; // Activity Blink Orange/Amber
              } else if (spec.kind === 'cyan') {
                color = `rgba(56, 189, 248, ${(pulse * depthFade).toFixed(2)})`; // Rack Power/Fiber Blue
              }

              // Draw RJ45 port housing on nearest 3 racks
              const pw = Math.max(1.8, (lp.s * 0.017));
              const ph = Math.max(1.5, (lp.s * 0.014));
              if (r < 3) {
                ctx.fillStyle = 'rgba(30, 41, 59, 0.95)';
                ctx.fillRect(lp.x - pw * 0.9, lp.y - ph * 0.9, pw * 1.8, ph * 1.8);
              }

              // Glowing LED pip
              ctx.fillStyle = color;
              ctx.fillRect(lp.x - pw * 0.55, lp.y - ph * 0.55, pw * 1.1, ph * 1.1);
            }

            // Draw subtle Ethernet patch cables on the closest 2 racks for switch blades
            if (r < 2 && (b === 2 || b === 7)) {
              const cStart = project3D(xWall, bMidY, insetZ1 + 0.12, vpX, vpY, fov);
              const cEnd = project3D(xWall, bMidY + bladeStep * 2.2, insetZ1 + 0.02, vpX, vpY, fov);
              ctx.strokeStyle = b === 2 ? 'rgba(14, 165, 233, 0.42)' : 'rgba(20, 184, 166, 0.38)';
              ctx.lineWidth = r === 0 ? 1.8 : 1.1;
              ctx.beginPath();
              ctx.moveTo(cStart.x, cStart.y);
              ctx.quadraticCurveTo(cStart.x - sign * 12, (cStart.y + cEnd.y) * 0.5, cEnd.x, cEnd.y);
              ctx.stroke();
            }
          }

          // Subtle colored floor reflection directly beneath each rack
          if (r < 5) {
            const refGrad = ctx.createLinearGradient(bot1.x, bot1.y, bot1.x - sign * 70, bot1.y + 45);
            refGrad.addColorStop(0, isDark ? 'rgba(14, 165, 233, 0.12)' : 'rgba(14, 165, 233, 0.09)');
            refGrad.addColorStop(1, 'rgba(14, 165, 233, 0)');
            ctx.fillStyle = refGrad;
            ctx.fillRect(
              sign === -1 ? bot1.x : bot1.x - 70,
              bot1.y - 4,
              70,
              32
            );
          }
        }
      }

      // Soft veil over center so foreground Server Dashboard stays ultra-readable while racks shine along sides & depth
      const veil = ctx.createRadialGradient(W * 0.5, H * 0.5, Math.min(W, H) * 0.18, W * 0.5, H * 0.5, Math.max(W, H) * 0.65);
      if (isDark) {
        veil.addColorStop(0, 'rgba(9, 14, 26, 0.58)');
        veil.addColorStop(1, 'rgba(9, 14, 26, 0.14)');
      } else {
        veil.addColorStop(0, 'rgba(248, 250, 252, 0.62)');
        veil.addColorStop(1, 'rgba(248, 250, 252, 0.12)');
      }
      ctx.fillStyle = veil;
      ctx.fillRect(0, 0, W, H);

      if (!prefersReduced) {
        requestAnimationFrame(render);
      }
    }

    requestAnimationFrame(render);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      initTheme();
      initServerRoomCanvas();
    });
  } else {
    initTheme();
    initServerRoomCanvas();
  }
})();
