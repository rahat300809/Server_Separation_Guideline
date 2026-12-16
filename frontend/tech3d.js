/**
 * Server Partition Cloud — 3D Interactive Technological Canvas & Spatial Tilt Engine
 * Renders a 3D perspective wireframe lattice, floating geometric prisms, and data pulses
 * on a porcelain-white architectural backdrop with smooth cursor parallax.
 */
(function () {
  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // 1. 3D Canvas Technological Mesh & Floating Wireframe Prisms
  function initTechCanvas() {
    const canvas = document.getElementById('techBgCanvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');

    let W = 0;
    let H = 0;
    let dpr = Math.min(window.devicePixelRatio || 1, 2);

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

    let mouseX = 0;
    let mouseY = 0;
    let targetX = 0;
    let targetY = 0;

    window.addEventListener('mousemove', (e) => {
      targetX = (e.clientX / Math.max(1, W) - 0.5) * 2;
      targetY = (e.clientY / Math.max(1, H) - 0.5) * 2;
    }, { passive: true });

    // Generate 3D spatial nodes
    const NODE_COUNT = 54;
    const nodes = [];
    for (let i = 0; i < NODE_COUNT; i++) {
      nodes.push({
        x: (Math.random() - 0.5) * 1400,
        y: (Math.random() - 0.5) * 900,
        z: (Math.random() - 0.5) * 900,
        vx: (Math.random() - 0.5) * 0.24,
        vy: (Math.random() - 0.5) * 0.22,
        vz: (Math.random() - 0.5) * 0.24,
        r: 2 + Math.random() * 2.2,
        accent: i % 4 === 0,
      });
    }

    // Floating 3D architectural wireframe cubes (representing isolated VM partitions!)
    const cubeVerts = [
      [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
      [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1],
    ];
    const cubeEdges = [
      [0, 1], [1, 2], [2, 3], [3, 0],
      [4, 5], [5, 6], [6, 7], [7, 4],
      [0, 4], [1, 5], [2, 6], [3, 7],
    ];

    const prisms = [
      { cx: -420, cy: -170, cz: 140, size: 78, rx: 0.4, ry: 0.2, sx: 0.0032, sy: 0.0048, color: 'rgba(13, 148, 136, 0.22)' },
      { cx: 450, cy: -140, cz: 80, size: 92, rx: 0.9, ry: 0.5, sx: -0.0028, sy: 0.0038, color: 'rgba(2, 132, 199, 0.20)' },
      { cx: 360, cy: 240, cz: 220, size: 64, rx: 0.2, ry: 1.1, sx: 0.004, sy: -0.003, color: 'rgba(13, 148, 136, 0.18)' },
      { cx: -380, cy: 230, cz: 260, size: 56, rx: 1.2, ry: 0.3, sx: -0.0035, sy: -0.0042, color: 'rgba(15, 23, 42, 0.12)' },
    ];

    function project(x, y, z) {
      const fov = 720;
      // Camera parallax rotation
      const ry = mouseX * 0.16;
      const rx = mouseY * 0.11;

      const cosY = Math.cos(ry), sinY = Math.sin(ry);
      let x1 = x * cosY - z * sinY;
      let z1 = z * cosY + x * sinY;

      const cosX = Math.cos(rx), sinX = Math.sin(rx);
      let y1 = y * cosX - z1 * sinX;
      let z2 = z1 * cosX + y * sinX;

      const depth = fov + z2 + 420;
      if (depth < 40) return null;
      const scale = fov / depth;
      return {
        sx: W / 2 + x1 * scale,
        sy: H / 2 + y1 * scale,
        scale,
        depth,
      };
    }

    function drawPerspectiveFloor(t) {
      ctx.save();
      ctx.lineWidth = 1;
      const gridY = 310;
      const spacing = 110;
      const zOffset = (t * 0.025) % spacing;

      for (let gx = -9; gx <= 9; gx++) {
        const p1 = project(gx * spacing, gridY, -350);
        const p2 = project(gx * spacing, gridY, 750);
        if (!p1 || !p2) continue;
        ctx.strokeStyle = 'rgba(15, 23, 42, 0.045)';
        ctx.beginPath();
        ctx.moveTo(p1.sx, p1.sy);
        ctx.lineTo(p2.sx, p2.sy);
        ctx.stroke();
      }
      for (let gz = -3; gz <= 7; gz++) {
        const z = gz * spacing - zOffset;
        const p1 = project(-9 * spacing, gridY, z);
        const p2 = project(9 * spacing, gridY, z);
        if (!p1 || !p2) continue;
        const alpha = Math.max(0.015, Math.min(0.065, 0.075 - gz * 0.007));
        ctx.strokeStyle = `rgba(13, 148, 136, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.moveTo(p1.sx, p1.sy);
        ctx.lineTo(p2.sx, p2.sy);
        ctx.stroke();
      }
      ctx.restore();
    }

    function drawPrisms() {
      for (const pr of prisms) {
        if (!prefersReduced) {
          pr.rx += pr.sx;
          pr.ry += pr.sy;
        }
        const cx = Math.cos(pr.rx), sx = Math.sin(pr.rx);
        const cy = Math.cos(pr.ry), sy = Math.sin(pr.ry);

        const pts = cubeVerts.map(([vx, vy, vz]) => {
          let x = vx * pr.size;
          let y = vy * pr.size;
          let z = vz * pr.size;
          // Rotate cube locally
          const y1 = y * cx - z * sx;
          const z1 = z * cx + y * sx;
          const x2 = x * cy - z1 * sy;
          const z2 = z1 * cy + x * sy;
          return project(pr.cx + x2, pr.cy + y1, pr.cz + z2);
        });

        ctx.strokeStyle = pr.color;
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        for (const [a, b] of cubeEdges) {
          if (pts[a] && pts[b]) {
            ctx.moveTo(pts[a].sx, pts[a].sy);
            ctx.lineTo(pts[b].sx, pts[b].sy);
          }
        }
        ctx.stroke();

        // Subtle vertex dots
        ctx.fillStyle = pr.color;
        for (const pt of pts) {
          if (!pt) continue;
          ctx.beginPath();
          ctx.arc(pt.sx, pt.sy, Math.max(1.4, 2.5 * pt.scale), 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    function frame(t) {
      mouseX += (targetX - mouseX) * 0.045;
      mouseY += (targetY - mouseY) * 0.045;

      ctx.clearRect(0, 0, W, H);

      drawPerspectiveFloor(t);
      drawPrisms();

      const projected = [];
      for (const n of nodes) {
        if (!prefersReduced) {
          n.x += n.vx;
          n.y += n.vy;
          n.z += n.vz;
          if (n.x < -720 || n.x > 720) n.vx *= -1;
          if (n.y < -460 || n.y > 460) n.vy *= -1;
          if (n.z < -450 || n.z > 450) n.vz *= -1;
        }
        const p = project(n.x, n.y, n.z);
        if (p) projected.push({ p, n });
      }

      // Draw crisp neural/mesh connections
      for (let i = 0; i < projected.length; i++) {
        const a = projected[i];
        for (let j = i + 1; j < projected.length; j++) {
          const b = projected[j];
          const dx = a.n.x - b.n.x;
          const dy = a.n.y - b.n.y;
          const dz = a.n.z - b.n.z;
          const dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
          if (dist < 250) {
            const alpha = (1 - dist / 250) * 0.14;
            ctx.strokeStyle = (a.n.accent || b.n.accent)
              ? `rgba(13, 148, 136, ${(alpha * 1.45).toFixed(3)})`
              : `rgba(15, 23, 42, ${alpha.toFixed(3)})`;
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(a.p.sx, a.p.sy);
            ctx.lineTo(b.p.sx, b.p.sy);
            ctx.stroke();
          }
        }
      }

      // Draw nodes
      for (const { p, n } of projected) {
        const rad = Math.max(1.2, n.r * p.scale);
        ctx.fillStyle = n.accent ? 'rgba(13, 148, 136, 0.55)' : 'rgba(2, 132, 199, 0.32)';
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, rad, 0, Math.PI * 2);
        ctx.fill();
      }

      if (!prefersReduced) {
        requestAnimationFrame(frame);
      }
    }

    requestAnimationFrame(frame);
  }

  // 2. Interactive 3D Perspective Card Tilt + Specular Glaze
  function init3DCards() {
    if (prefersReduced || window.matchMedia('(pointer: coarse)').matches) return;

    document.addEventListener('mousemove', (e) => {
      const card = e.target.closest('.tilt-3d');
      document.querySelectorAll('.tilt-3d.is-tilting').forEach((el) => {
        if (el !== card) {
          el.classList.remove('is-tilting');
          el.style.transform = '';
          el.style.removeProperty('--mx');
          el.style.removeProperty('--my');
        }
      });
      if (!card) return;
      const rect = card.getBoundingClientRect();
      const px = (e.clientX - rect.left) / rect.width;
      const py = (e.clientY - rect.top) / rect.height;
      const rotY = (px - 0.5) * 7.5;
      const rotX = (0.5 - py) * 7.5;
      card.classList.add('is-tilting');
      card.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
      card.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
      card.style.transform = `perspective(950px) rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) translateY(-2px)`;
    }, { passive: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      initTechCanvas();
      init3DCards();
    });
  } else {
    initTechCanvas();
    init3DCards();
  }
})();
