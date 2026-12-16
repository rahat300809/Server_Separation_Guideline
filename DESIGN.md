# DESIGN.md — Server Partition Cloud Partition Control Plane (White 3D Edition)

## 1. Visual Theme & Atmosphere
- **Brand Identity**: **Server Partition Cloud** — Multi-Tenant Server Infrastructure (`your-domain.com/vm`).
- **Atmosphere**: Ultra-clean **Porcelain White Architectural 3D Console** (inspired by Stripe, Apple Vision spatial glass, and Linear Light). Airy alabaster surfaces (`#f8fafc`), pure white elevated glass cards (`rgba(255, 255, 255, 0.86)`), crisp deep-slate ink (`#0f172a`), subtle interactive **3D perspective tilt cards**, and a live **3D Technological Node/Grid Canvas** behind the interface that responds gently to pointer parallax.
- **Visual Density**: Crisp, spacious operational clarity with instant scanability for host telemetry, hardware allocation mode (`Full Hardware` vs `Custom Limit`), dedicated port chips, and one-click actions.

---

## 2. Color Palette & Semantic Roles

```css
:root {
  /* Porcelain White Surface Hierarchy */
  --bg-canvas: #f4f7fb;
  --bg-surface-1: rgba(255, 255, 255, 0.88);
  --bg-surface-solid: #ffffff;
  --bg-surface-2: #f1f5f9;
  --bg-surface-3: #e2e8f0;
  --bg-glass: rgba(255, 255, 255, 0.78);

  /* High-Contrast Slate Ink (Never raw #000000) */
  --text-primary: #0f172a;
  --text-secondary: #475569;
  --text-muted: #64748b;
  --text-on-accent: #ffffff;

  /* Server Partition Brand Accent (Precision Ocean Teal + Tech Sky — zero generic purple-blue slop) */
  --accent-primary: #0d9488;
  --accent-primary-hover: #0f766e;
  --accent-secondary: #0284c7;
  --accent-subtle: rgba(13, 148, 136, 0.09);
  --accent-border: rgba(13, 148, 136, 0.32);

  /* Semantic Statuses */
  --status-running: #059669;
  --status-running-bg: rgba(16, 185, 129, 0.12);
  --status-pending: #d97706;
  --status-pending-bg: rgba(245, 158, 11, 0.14);
  --status-stopped: #dc2626;
  --status-stopped-bg: rgba(239, 68, 68, 0.11);
  --status-info: #0284c7;
  --status-info-bg: rgba(14, 165, 233, 0.12);

  /* Crisp Specular Borders & Soft 3D Shadows */
  --border-subtle: rgba(15, 23, 42, 0.08);
  --border-strong: rgba(15, 23, 42, 0.15);
  --focus-ring: 0 0 0 3px rgba(13, 148, 136, 0.22);
  --shadow-card: 0 10px 30px -10px rgba(15, 23, 42, 0.08), 0 1px 3px rgba(15, 23, 42, 0.04);
  --shadow-3d-hover: 0 22px 44px -12px rgba(13, 148, 136, 0.16), 0 8px 20px -8px rgba(15, 23, 42, 0.08);
}
```

---

## 3. Typography Rules
- **Primary UI Stack**: `'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`
- **Monospace Stack (IPs, Ports, SSH Commands, File Paths)**: `'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Consolas, monospace`
- **Numeric Discipline**: `font-variant-numeric: tabular-nums` enforced on every CPU, RAM, Disk, and Port readout.

---

## 4. Component Stylings & 3D Interactive Layer
- **Technological 3D Background Canvas (`#techBgCanvas`)**: Fixed full-viewport low-opacity 3D wireframe lattice + floating connected nodes + subtle pulse signals on `#f4f7fb` canvas with smooth mouse parallax (`pointer-events: none`).
- **3D Tilt Interactive Cards (`.tilt-3d`)**: Telemetry cards, onboarding card, login card, and mode cards feature smooth GPU-accelerated CSS 3D perspective tilt (`perspective(900px) rotateX/Y`) plus a subtle radial specular glaze on pointer move.
- **Buttons**: Tactile elevation, `38px`–`44px` height, `10px` radius, crisp active press (`translateY(1px)`), primary deep teal `#0d9488` with white text.
- **Hardware Mode Selector**: Clear segmented cards for **Full Host Hardware (Unrestricted)** vs **Custom Hardware Limits (Optional CPU / RAM / Disk caps)**.

---

## 5. Layout Principles & Spacing Scale
- Strict `4px` / `8px` modular spacing rhythm (`8, 12, 16, 24, 32px`), `1300px` centered workspace, sticky frosted-white glass command bar (`64px`), and generous white space so the 3D tech backdrop breathes naturally.

---

## 6. Depth & Elevation
- **Level 0**: `#f4f7fb` porcelain canvas + live 3D tech node canvas.
- **Level 1**: Frosted white cards (`rgba(255,255,255,0.88)` + `backdrop-filter: blur(14px)`) with `--shadow-card` and inner top highlight `inset 0 1px 0 rgba(255,255,255,0.9)`.
- **Level 2**: Interactive 3D hover lift (`--shadow-3d-hover`).
- **Level 3**: Centered frosted modals with soft slate scrim (`rgba(15, 23, 42, 0.36)` + `backdrop-filter: blur(8px)`).

---

## 7. Do's and Don'ts
- **DO** keep contrast WCAG AA+ (`#0f172a` text on `#ffffff` cards).
- **DO** make CPU/RAM/Disk limits genuinely optional (`Full Hardware` default/one-click toggle).
- **DON'T** use heavy dark/neon cyberpunk tropes or generic purple-to-blue gradients.
- **DON'T** obscure text legibility with an overly busy background animation (keep canvas stroke alpha `0.08–0.22`).

---

## 8. Responsive Behavior & Mobile Ergonomics
- Breakpoints at `1024px` (4-col -> 2-col stats) and `720px` (single-column stacked forms, `>=44px` touch targets, reduced 3D tilt on touch devices).

---

## 9. Agent Prompt Guide & Quick Reference
- Shared 3D background & card tilt engine lives in `/vm/static/tech3d.js` and is loaded across `login.html`, `admin.html`, and `invite.html`.
- Hardware mode values: `hardware_mode: "full"` (full host CPU, RAM & storage, no artificial caps) or `"limited"` (explicit `cpus`, `ram_mb`, `disk_gb`).
