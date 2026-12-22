/* Pointer and background effects, adapted from the NetAnalyzer project. */
import { useEffect, useRef, useState } from 'react';

/** The system asks for less motion (common on remote desktop and on Windows with
    animations off). Effects then start off, but the button still turns them on. */
export const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function sizeCanvas(canvas, ctx) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const [w, h] = [window.innerWidth, window.innerHeight];
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return [w, h];
}

/** Runs draw(time, delta) at ~40 fps while the tab is visible; returns a stop function. */
function animate(draw) {
  let raf = 0;
  let last = performance.now();
  const loop = (t) => {
    raf = requestAnimationFrame(loop);
    if (document.hidden) {
      last = t;
      return;
    }
    if (t - last < 24) return;
    draw(t, Math.min((t - last) / 1000, 0.1));
    last = t;
  };
  raf = requestAnimationFrame(loop);
  return () => cancelAnimationFrame(raf);
}

const FIELD = { gap: 30, radius: 200, repel: 16, hueBase: 165, hueRange: 45 };

/** Grid of small strokes that drift slowly and orbit around the pointer. */
function startField(canvas) {
  const ctx = canvas.getContext('2d');
  const m = { x: -9999, y: -9999, tx: -9999, ty: -9999, on: false };
  let w = 0;
  let h = 0;
  let particles = [];
  let rest = '';
  let light = 58;

  const readTheme = () => {
    rest = getComputedStyle(document.documentElement).getPropertyValue('--fx-rest').trim();
    light = document.documentElement.classList.contains('dark') ? 58 : 38;
  };
  const resize = () => {
    [w, h] = sizeCanvas(canvas, ctx);
    particles = [];
    for (let y = FIELD.gap / 2; y < h; y += FIELD.gap) {
      for (let x = FIELD.gap / 2; x < w; x += FIELD.gap) {
        particles.push({ x: x + (Math.random() - 0.5) * 8, y: y + (Math.random() - 0.5) * 8, k: Math.random() * 0.628 });
      }
    }
  };
  const draw = (t) => {
    ctx.clearRect(0, 0, w, h);
    m.x += (m.tx - m.x) * 0.2;
    m.y += (m.ty - m.y) * 0.2;
    ctx.lineCap = 'round';
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = rest;
    ctx.beginPath();
    const near = [];
    particles.forEach((p) => {
      const base = Math.sin(p.x * 0.008 + t * 0.0004 + p.k) + Math.cos(p.y * 0.01 - t * 0.0003);
      const [dx, dy] = [m.x - p.x, m.y - p.y];
      const d = Math.hypot(dx, dy) || 1;
      const f = m.on && d < FIELD.radius ? (1 - d / FIELD.radius) ** 1.6 : 0;
      if (f >= 0.02) {
        near.push([p, base, dx, dy, d, f]);
        return;
      }
      const [cx, cy] = [Math.cos(base) * 3, Math.sin(base) * 3];
      ctx.moveTo(p.x - cx, p.y - cy);
      ctx.lineTo(p.x + cx, p.y + cy);
    });
    ctx.stroke();
    near.forEach(([p, base, dx, dy, d, f]) => {
      const orbit = Math.atan2(dy, dx) + Math.PI / 2;
      const angle = Math.atan2(Math.sin(base) * (1 - f) + Math.sin(orbit) * f, Math.cos(base) * (1 - f) + Math.cos(orbit) * f);
      const [px, py] = [p.x - (dx / d) * f * FIELD.repel, p.y - (dy / d) * f * FIELD.repel];
      const len = 3 + f * 9;
      ctx.strokeStyle = `hsla(${FIELD.hueBase + f * FIELD.hueRange}, 85%, ${light + f * 10}%, ${0.25 + f * 0.75})`;
      ctx.lineWidth = 1.4 + f * 1.2;
      ctx.beginPath();
      ctx.moveTo(px - Math.cos(angle) * len, py - Math.sin(angle) * len);
      ctx.lineTo(px + Math.cos(angle) * len, py + Math.sin(angle) * len);
      ctx.stroke();
    });
  };
  const onMove = (e) => {
    [m.tx, m.ty] = [e.clientX, e.clientY];
    if (!m.on) [m.x, m.y] = [m.tx, m.ty];
    m.on = true;
  };
  const onLeave = (e) => {
    if (!e.relatedTarget) m.on = false;
  };

  readTheme();
  resize();
  const theme = new MutationObserver(readTheme);
  theme.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('resize', resize);
  window.addEventListener('pointermove', onMove, { passive: true });
  document.addEventListener('mouseout', onLeave);
  const stop = animate(draw);
  return () => {
    stop();
    theme.disconnect();
    window.removeEventListener('resize', resize);
    window.removeEventListener('pointermove', onMove);
    document.removeEventListener('mouseout', onLeave);
    ctx.clearRect(0, 0, w, h);
  };
}

/** Feeds --mx/--my to the card under the pointer; the light itself is drawn in CSS. */
function startGlow() {
  let active = null;
  const park = () => {
    active?.style.removeProperty('--mx');
    active?.style.removeProperty('--my');
    active = null;
  };
  const onMove = (e) => {
    const card = e.target.closest?.('.nt-card') ?? null;
    if (card !== active) {
      park();
      active = card;
    }
    if (!card) return;
    const r = card.getBoundingClientRect();
    card.style.setProperty('--mx', `${e.clientX - r.left}px`);
    card.style.setProperty('--my', `${e.clientY - r.top}px`);
  };
  document.addEventListener('pointermove', onMove, { passive: true });
  document.documentElement.addEventListener('pointerleave', park);
  return () => {
    document.removeEventListener('pointermove', onMove);
    document.documentElement.removeEventListener('pointerleave', park);
    park();
  };
}

/** Falling zeros and ones behind the login card. */
function startRain(canvas) {
  const ctx = canvas.getContext('2d');
  const [step, line] = [26, 19];
  const rand = (min, max) => min + Math.random() * (max - min);
  let w = 0;
  let h = 0;
  let columns = [];
  const column = (x, spread) => ({
    x,
    y: spread ? rand(-h * 0.2, h * 1.1) : -rand(0, h * 0.4),
    speed: rand(30, 95),
    len: Math.round(rand(8, 24)),
    bits: Array.from({ length: 48 }, () => (Math.random() < 0.5 ? '0' : '1')),
  });
  const draw = (_, dt) => {
    ctx.clearRect(0, 0, w, h);
    ctx.font = '15px "JetBrains Mono Variable", ui-monospace, monospace';
    ctx.textAlign = 'center';
    columns.forEach((c, k) => {
      c.y += c.speed * dt;
      if (c.y - c.len * line > h) columns[k] = column(c.x, false);
      for (let i = 0; i < c.len; i += 1) {
        const y = c.y - i * line;
        if (y < -line || y > h + line) continue;
        ctx.globalAlpha = i === 0 ? 0.95 : (1 - i / c.len) * 0.5;
        ctx.fillStyle = i === 0 ? '#ecfdf5' : '#6ee7b7';
        ctx.fillText(c.bits[(((Math.floor(y / line) % 48) + 48) % 48)], c.x, y);
      }
    });
    ctx.globalAlpha = 1;
  };
  const resize = () => {
    [w, h] = sizeCanvas(canvas, ctx);
    columns = [];
    for (let x = step / 2; x < w; x += step) columns.push(column(x, true));
    draw(0, 0);
  };
  resize();
  window.addEventListener('resize', resize);
  const stop = reducedMotion() && localStorage.getItem('nt_effects') !== 'forced' ? () => {} : animate(draw);
  return () => {
    stop();
    window.removeEventListener('resize', resize);
  };
}

export function useEffectsPreference() {
  const [on, setOn] = useState(() => (reducedMotion() ? localStorage.getItem('nt_effects') === 'forced' : localStorage.getItem('nt_effects') !== 'off'));
  useEffect(() => {
    if (reducedMotion()) localStorage.setItem('nt_effects', on ? 'forced' : 'on');
    else localStorage.setItem('nt_effects', on ? 'on' : 'off');
    document.documentElement.classList.toggle('no-fx', !on);
    document.documentElement.classList.toggle('fx-forced', on);
  }, [on]);
  return [on, () => setOn((v) => !v)];
}

export function AmbientBackground({ enabled }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!enabled) return undefined;
    const stops = [startField(ref.current), startGlow()];
    return () => stops.forEach((stop) => stop());
  }, [enabled]);
  return <canvas ref={ref} aria-hidden="true" className="fx-canvas" />;
}

export function BinaryRain() {
  const ref = useRef(null);
  useEffect(() => startRain(ref.current), []);
  return <canvas ref={ref} aria-hidden="true" className="login-rain" />;
}
