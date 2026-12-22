import React, { useEffect, useId, useRef, useState } from 'react';
import { CARD } from './ui';

const DAY = 86400;

export function formatBucket(t, bucketSeconds) {
  const d = new Date(t * 1000);
  const day = d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
  const time = d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', ...(bucketSeconds < 60 && { second: '2-digit' }) });
  if (bucketSeconds >= DAY / 2) return day;
  return bucketSeconds >= 7200 ? `${day} ${time}` : time;
}

export function formatNumber(v, digits = 1) {
  return v == null ? '–' : v.toLocaleString('pt-BR', { maximumFractionDigits: digits });
}

export function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

export function niceMax(value) {
  if (value <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 5, 10].find((s) => value <= s * magnitude);
  return step * magnitude;
}

/** Monotone cubic interpolation (Fritsch-Carlson): smooth, and never overshoots the data. */
function curve(points) {
  const n = points.length;
  if (n < 3) return points.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('');
  const slope = points.slice(1).map((p, i) => (p[1] - points[i][1]) / (p[0] - points[i][0]));
  const tangent = points.map((_, i) => {
    if (i === 0) return slope[0];
    if (i === n - 1) return slope[n - 2];
    const [a, b] = [slope[i - 1], slope[i]];
    return a * b <= 0 ? 0 : (2 * a * b) / (a + b);
  });
  let path = `M${points[0][0].toFixed(1)},${points[0][1].toFixed(1)}`;
  for (let i = 1; i < n; i += 1) {
    const [p, q] = [points[i - 1], points[i]];
    const third = (q[0] - p[0]) / 3;
    path += `C${(p[0] + third).toFixed(1)},${(p[1] + tangent[i - 1] * third).toFixed(1)} ${(q[0] - third).toFixed(1)},${(q[1] - tangent[i] * third).toFixed(1)} ${q[0].toFixed(1)},${q[1].toFixed(1)}`;
  }
  return path;
}

/** Consecutive runs of points; a gap in the data breaks the line. */
function runsOf(points) {
  const runs = [[]];
  points.forEach((p) => (p ? runs[runs.length - 1].push(p) : runs.push([])));
  return runs.filter((r) => r.length);
}

const linePath = (points) => runsOf(points).map(curve).join('');

const areaPath = (points, baseline) =>
  runsOf(points)
    .map((r) => `${curve(r)}L${r[r.length - 1][0].toFixed(1)},${baseline}L${r[0][0].toFixed(1)},${baseline}Z`)
    .join('');

/** Bright end of each gradient, in the same colour family so a line keeps its identity. */
const BRIGHT = {
  'var(--viz-1)': '#22d3ee',
  'var(--viz-2)': '#ffa94d',
  'var(--viz-critical)': '#ff8095',
  'var(--viz-good)': '#5eead4',
};
const lighter = (color) => BRIGHT[color] || `color-mix(in srgb, ${color} 70%, white)`;

function TipBody({ title, rows }) {
  return (
    <>
      <div className="viz-tooltip-title">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="flex items-center gap-2 whitespace-nowrap">
          {r.color && <span className="glow-dot" style={{ '--c': r.color }} />}
          <span className="text-slate-300">{r.label}</span>
          <b className="ml-auto pl-4 tabular-nums text-white">{r.value}</b>
        </div>
      ))}
    </>
  );
}

function Tooltip({ x, width, title, rows }) {
  const flip = x > width / 2;
  return (
    <div className="viz-tooltip" style={flip ? { right: width - x + 14 } : { left: x + 14 }}>
      <TipBody title={title} rows={rows} />
    </div>
  );
}

export function Legend({ items }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((i) => (
        <span key={i.label} className="chip-pill">
          <span className="glow-dot" style={{ '--c': i.color }} />
          {i.label}
          {i.value != null && <b className="text-slate-900 dark:text-white tabular-nums">{i.value}</b>}
        </span>
      ))}
    </div>
  );
}

/** Drag across a time chart to zoom into that interval. Returns the visible rows and pointer handlers. */
function useZoom(data, bucketSeconds, indexAt) {
  const [range, setRange] = useState(null);
  const [drag, setDrag] = useState(null);
  const [hover, setHover] = useState(null);
  useEffect(() => setRange(null), [bucketSeconds]);

  const inRange = range ? data.filter((d) => d.t >= range[0] && d.t <= range[1]) : data;
  const zoomed = inRange.length > 1 && inRange.length < data.length;
  const view = zoomed ? inRange : data;
  const at = (e) => {
    const index = indexAt(e.clientX - e.currentTarget.getBoundingClientRect().left, view.length);
    return Math.max(0, Math.min(view.length - 1, index));
  };
  return {
    view,
    zoomed,
    hover: hover != null && hover < view.length ? hover : null,
    drag: drag && drag[0] !== drag[1] ? [Math.min(...drag), Math.max(...drag)] : null,
    reset: () => setRange(null),
    handlers: {
      onPointerDown: (e) => e.button === 0 && setDrag([at(e), at(e)]),
      onPointerMove: (e) => {
        const i = at(e);
        setHover(i);
        if (drag) setDrag([drag[0], i]);
      },
      onPointerUp: () => {
        if (drag && drag[0] !== drag[1]) {
          setRange([view[Math.min(...drag)].t, view[Math.max(...drag)].t]);
          setHover(null);
        }
        setDrag(null);
      },
      onPointerLeave: () => {
        setHover(null);
        setDrag(null);
      },
      style: { cursor: 'crosshair', touchAction: 'pan-y', userSelect: 'none' },
    },
  };
}

function ZoomActions({ onReset, onRange }) {
  return (
    <div className="absolute right-3 top-0 z-10 flex gap-1.5">
      {onRange && (
        <button type="button" onClick={onRange} className="px-2.5 py-1 rounded-full btn-primary text-white text-[11px] font-semibold">
          Ver quem usou
        </button>
      )}
      <button
        type="button"
        onClick={onReset}
        className="px-2.5 py-1 rounded-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-600 text-[11px] font-semibold text-slate-600 dark:text-slate-300 hover:border-emerald-400"
      >
        Ver tudo
      </button>
    </div>
  );
}

const fullTime = (t) => new Date(t * 1000).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

const PAD = { top: 26, right: 12, bottom: 22, left: 42 };

function Axes({ width, height, max, min, buckets, bucketSeconds, x }) {
  const plotHeight = height - PAD.top - PAD.bottom;
  const labelCount = Math.max(2, Math.floor((width - PAD.left) / 90));
  const every = Math.max(1, Math.ceil(buckets.length / labelCount));
  return (
    <>
      {[0, 0.25, 0.5, 0.75, 1].map((f) => {
        const y = PAD.top + plotHeight * (1 - f);
        return (
          <g key={f}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y} y2={y} className="viz-grid" strokeDasharray="2 6" />
            <text x={PAD.left - 8} y={y + 3} textAnchor="end" className="viz-axis">
              {formatNumber(min + (max - min) * f, max - min < 2 ? 2 : 1)}
            </text>
          </g>
        );
      })}
      {buckets.map((t, i) =>
        i % every === 0 && x(i) < width - 28 ? (
          <text key={t} x={x(i)} y={height - 5} textAnchor="middle" className="viz-axis">
            {formatBucket(t, bucketSeconds)}
          </text>
        ) : null,
      )}
    </>
  );
}

/** Value of the last known point: white dot, pulsing ring and a small label to its left. */
function LatestMarker({ x, y, color, text }) {
  const w = text.length * 6.6 + 16;
  const above = y > PAD.top + 8;
  return (
    <g pointerEvents="none">
      <circle cx={x} cy={y} r="5" fill="none" stroke={color} strokeWidth="1.5" className="viz-pulse" />
      <rect x={x - w - 8} y={above ? y - 28 : y + 8} width={w} height="20" rx="10" fill="#0a1220" stroke={color} />
      <text x={x - w / 2 - 8} y={above ? y - 14 : y + 22} textAnchor="middle" fontSize="11" fontWeight="700" fill="#fff">
        {text}
      </text>
      <circle cx={x} cy={y} r="4.5" fill="#fff" stroke={color} strokeWidth="2.5" />
    </g>
  );
}

/** `onRange(from, to)` offers the zoomed interval, in epoch seconds.
 *  `band` names the keys with the usual value and the alert limit of each point. */
export function TimeSeries({ data, lines, band, bucketSeconds, unit = '', height = 230, domain, onRange }) {
  const [ref, width] = useWidth();
  const id = useId().replace(/:/g, '');
  const plotWidth = width - PAD.left - PAD.right;
  const { view, zoomed, hover, drag, reset, handlers } = useZoom(data, bucketSeconds, (px, n) => Math.round(((px - PAD.left) / plotWidth) * (n - 1)));
  const values = view.flatMap((d) => [...lines.map((l) => d[l.key]), band && d[band.limit]]).filter((v) => v != null);
  const min = domain ? domain[0] : 0;
  const max = domain ? domain[1] : niceMax(Math.max(0, ...values) * 1.05);
  const baseline = height - PAD.bottom;
  const x = (i) => PAD.left + (view.length > 1 ? (i * plotWidth) / (view.length - 1) : plotWidth / 2);
  const y = (v) => PAD.top + (baseline - PAD.top) * (1 - (Math.max(v, min) - min) / (max - min));
  const pointsOf = (key) => view.map((d, n) => (d[key] == null ? null : [x(n), y(d[key])]));
  const main = lines[0];
  const last = view.findLastIndex((d) => d[main.key] != null);

  return (
    <div ref={ref} className="relative" style={{ height }}>
      {zoomed && <ZoomActions onReset={reset} onRange={onRange && (() => onRange(view[0].t, view[view.length - 1].t + bucketSeconds))} />}
      {values.length === 0 ? (
        <div className="h-full flex items-center justify-center text-xs text-slate-400">Sem dados no período</div>
      ) : (
        width > 0 && (
          <svg width={width} height={height} role="img" aria-label={`${lines.map((l) => l.label).join(' e ')} ao longo do tempo`} {...handlers}>
            <defs>
              {lines.map((l, i) => (
                <React.Fragment key={l.key}>
                  <linearGradient id={`${id}s${i}`} gradientUnits="userSpaceOnUse" x1={PAD.left} x2={width} y1="0" y2="0">
                    <stop offset="0" stopColor={l.color} />
                    <stop offset="1" stopColor={lighter(l.color)} />
                  </linearGradient>
                  <linearGradient id={`${id}f${i}`} x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0" stopColor={l.color} stopOpacity={i ? 0.1 : 0.4} />
                    <stop offset="1" stopColor={l.color} stopOpacity="0" />
                  </linearGradient>
                </React.Fragment>
              ))}
              <clipPath id={`${id}c`}>
                <rect x={PAD.left - 6} y="0" width={plotWidth + 20} height={height} className="viz-reveal" style={{ transformOrigin: `${PAD.left}px 0` }} />
              </clipPath>
            </defs>
            <Axes width={width} height={height} min={min} max={max} buckets={view.map((d) => d.t)} bucketSeconds={bucketSeconds} x={x} />
            <g clipPath={`url(#${id}c)`}>
              {band && (
                <>
                  <path d={areaPath(pointsOf(band.limit), baseline)} className="viz-band" />
                  <path d={linePath(pointsOf(band.limit))} className="viz-band-limit" />
                  <path d={linePath(pointsOf(band.expected))} className="viz-band-expected" />
                </>
              )}
              {lines
                .map((l, i) => {
                  const points = pointsOf(l.key);
                  return (
                    <g key={l.key}>
                      <path d={areaPath(points, baseline)} fill={`url(#${id}f${i})`} />
                      <path
                        d={linePath(points)}
                        fill="none"
                        stroke={`url(#${id}s${i})`}
                        strokeWidth={i ? 2 : 2.5}
                        strokeLinejoin="round"
                        strokeLinecap="round"
                        className="viz-glow"
                        style={{ '--c': l.color }}
                      />
                      {points.map((p, n) => (p && !points[n - 1] && !points[n + 1] ? <circle key={n} cx={p[0]} cy={p[1]} r="3" fill={l.color} /> : null))}
                    </g>
                  );
                })
                .reverse()}
            </g>
            {hover == null && !zoomed && last >= 0 && (
              <LatestMarker x={x(last)} y={y(view[last][main.key])} color={main.color} text={`${formatNumber(view[last][main.key])}${unit}`} />
            )}
            {drag && <rect x={x(drag[0])} y={PAD.top} width={x(drag[1]) - x(drag[0])} height={baseline - PAD.top} className="viz-select" />}
            {hover != null && (
              <g pointerEvents="none">
                <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={baseline} className="viz-crosshair" />
                {lines.map((l) =>
                  view[hover][l.key] == null ? null : (
                    <circle key={l.key} cx={x(hover)} cy={y(view[hover][l.key])} r="5" fill="#fff" stroke={l.color} strokeWidth="2.5" className="viz-glow" style={{ '--c': l.color }} />
                  ),
                )}
              </g>
            )}
          </svg>
        )
      )}
      {hover != null && values.length > 0 && (
        <Tooltip
          x={x(hover)}
          width={width}
          title={fullTime(view[hover].t)}
          rows={[
            ...lines,
            ...(band ? [{ key: band.expected, label: 'Normal', color: 'var(--viz-neutral)' }, { key: band.limit, label: 'Limite', color: 'var(--viz-neutral)' }] : []),
          ].map((l) => ({
            label: l.label,
            color: l.color,
            value: view[hover][l.key] == null ? 'sem dado' : `${formatNumber(view[hover][l.key], 2)}${unit}`,
          }))}
        />
      )}
    </div>
  );
}

/** `line` is an optional { key, label } drawn over the bars, for comparison. */
export function StackedBars({ data, series, line, bucketSeconds, height = 200, format = (v) => v, onRange }) {
  const [ref, width] = useWidth();
  const id = useId().replace(/:/g, '');
  const plotWidth = width - PAD.left - PAD.right;
  const { view, zoomed, hover, drag, reset, handlers } = useZoom(data, bucketSeconds, (px, n) => Math.floor(((px - PAD.left) / plotWidth) * n));
  const totals = view.map((d) => series.reduce((sum, s) => sum + d[s.key], 0));
  const max = niceMax(Math.max(...totals, ...(line ? view.map((d) => d[line.key]) : []), 0));
  const baseline = height - PAD.bottom;
  const slot = plotWidth / view.length;
  const barWidth = Math.max(2, Math.min(26, slot * 0.76));
  const x = (i) => PAD.left + slot * i + slot / 2;

  return (
    <div ref={ref} className="relative" style={{ height }}>
      {zoomed && <ZoomActions onReset={reset} onRange={onRange && (() => onRange(view[0].t, view[view.length - 1].t + bucketSeconds))} />}
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label={`${series.map((s) => s.label).join(', ')} por intervalo`} {...handlers}>
          <defs>
            {series.map((s, i) => (
              <linearGradient key={s.key} id={`${id}b${i}`} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1={PAD.top} y2={baseline}>
                <stop offset="0" stopColor={`color-mix(in srgb, ${s.color} 80%, white)`} />
                <stop offset="0.45" stopColor={s.color} />
                <stop offset="1" stopColor={s.color} stopOpacity="0.72" />
              </linearGradient>
            ))}
          </defs>
          <rect width={width} height={height} fill="transparent" />
          <Axes width={width} height={height} min={0} max={max} buckets={view.map((d) => d.t)} bucketSeconds={bucketSeconds} x={x} />
          {hover != null && <rect x={PAD.left + slot * hover} y={PAD.top} width={slot} height={baseline - PAD.top} rx="4" className="viz-hover" />}
          {view.map((d, i) => {
            let y = baseline;
            const visible = series.filter((s) => d[s.key] > 0);
            return (
              <g key={d.t} className={`viz-column ${hover != null && hover !== i && !drag ? 'viz-dim' : ''}`}>
                <g className="viz-bar" style={{ animationDelay: `${Math.round((i / view.length) * 350)}ms` }}>
                  {visible.map((s, n) => {
                    const h = Math.max(2, ((baseline - PAD.top) * d[s.key]) / max);
                    y -= h;
                    const isTop = n === visible.length - 1;
                    const r = isTop ? Math.min(5, barWidth / 2, h) : 0;
                    const [left, right] = [x(i) - barWidth / 2, x(i) + barWidth / 2];
                    const bottom = y + Math.max(1, h - (n === 0 || h < 4 ? 0 : 1.5));
                    return (
                      <path
                        key={s.key}
                        d={`M${left},${bottom}V${y + r}Q${left},${y} ${left + r},${y}H${right - r}Q${right},${y} ${right},${y + r}V${bottom}Z`}
                        fill={`url(#${id}b${series.indexOf(s)})`}
                      />
                    );
                  })}
                </g>
              </g>
            );
          })}
          {line && <path d={linePath(view.map((d, i) => [x(i), PAD.top + (baseline - PAD.top) * (1 - d[line.key] / max)]))} className="viz-reference" />}
          {drag && <rect x={PAD.left + slot * drag[0]} y={PAD.top} width={slot * (drag[1] - drag[0] + 1)} height={baseline - PAD.top} className="viz-select" />}
        </svg>
      )}
      {hover != null && (
        <Tooltip
          x={x(hover)}
          width={width}
          title={fullTime(view[hover].t)}
          rows={[...series, ...(line ? [{ ...line, color: 'var(--viz-reference)' }] : [])].map((s) => ({ label: s.label, color: s.color, value: format(view[hover][s.key]) }))}
        />
      )}
    </div>
  );
}

export function ChartHint({ children }) {
  return <p className="mt-2 text-[10.5px] text-slate-400">{children || 'Arraste sobre o gráfico para ampliar um intervalo.'}</p>;
}

/** Card with a big number and a glowing trend that bleeds to the card edges. */
export function KpiCard({ label, value, unit, sub, values, color }) {
  const id = useId().replace(/:/g, '');
  const present = (values || []).filter((v) => v != null);
  const min = Math.min(...present);
  const span = Math.max(...present) - min || 1;
  const points = (values || []).map((v, i) => (v == null ? null : [(i * 300) / (values.length - 1), 44 - (36 * (v - min)) / span]));
  return (
    <div className={`${CARD} nt-lift overflow-hidden flex flex-col min-w-0`} style={{ '--glow': color }}>
      <div className="px-4 pt-4">
        <div className="eyebrow">{label}</div>
        <div className="mt-1.5 text-3xl font-bold tracking-tight tabular-nums text-slate-900 dark:text-white whitespace-nowrap">
          {value}
          {unit && <span className="text-sm font-semibold text-slate-400 ml-1">{unit}</span>}
        </div>
        <div className="mt-1.5 min-h-5 text-[11px] text-slate-500 dark:text-slate-400">{sub}</div>
      </div>
      <div className="mt-auto h-14">
        {present.length > 1 && (
          <svg viewBox="0 0 300 50" preserveAspectRatio="none" className="w-full h-full viz-reveal" aria-hidden="true">
            <defs>
              <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0" stopColor={color} stopOpacity="0.5" />
                <stop offset="1" stopColor={color} stopOpacity="0" />
              </linearGradient>
            </defs>
            <path d={areaPath(points, 50)} fill={`url(#${id})`} />
            <path d={linePath(points)} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinecap="round" className="viz-glow" style={{ '--c': color }} />
          </svg>
        )}
      </div>
    </div>
  );
}

/** Ranking with glowing bars. Items: { key, label, value, text?, note?, aside? }. */
export function RankBars({ items, color = 'var(--viz-1)', onSelect, empty = 'Sem dados no período.' }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="space-y-3.5">
      {items.map((i, n) => {
        const Row = onSelect ? 'button' : 'div';
        return (
          <li key={i.key} className="text-xs">
            <Row onClick={onSelect && (() => onSelect(i.key))} className="rank-row group block w-full text-left">
              <span className="flex justify-between gap-3 mb-1.5">
                <span className={`font-medium truncate text-slate-700 dark:text-slate-200 ${onSelect ? 'group-hover:text-emerald-600 dark:group-hover:text-emerald-300' : ''}`}>{i.label}</span>
                <span className="tabular-nums font-semibold text-slate-900 dark:text-white">{i.text ?? i.value}</span>
              </span>
              <span className="rank-track">
                <span className="rank-fill" style={{ width: `${(100 * i.value) / max}%`, '--c': i.color || color, '--c2': lighter(i.color || color), animationDelay: `${n * 60}ms` }} />
              </span>
              {(i.note || i.aside) && (
                <span className="flex justify-between gap-3 mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                  <span className="truncate">{i.note}</span>
                  <span className="shrink-0">{i.aside}</span>
                </span>
              )}
            </Row>
          </li>
        );
      })}
      {items.length === 0 && <li className="text-xs text-slate-400 py-6 text-center">{empty}</li>}
    </ul>
  );
}

export function Donut({ parts, center, caption, size = 176 }) {
  const [active, setActive] = useState(null);
  const total = parts.reduce((sum, p) => sum + p.value, 0) || 1;
  const radius = 42;
  const around = 2 * Math.PI * radius;
  const visible = parts.filter((p) => p.value > 0);
  const gap = visible.length > 1 ? 1.6 : 0;
  let offset = 0;
  const focus = parts.find((p) => p.label === active);
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-7 gap-y-4" onMouseLeave={() => setActive(null)}>
      <div className="relative shrink-0" style={{ width: size, height: size }}>
        <svg viewBox="0 0 100 100" width={size} height={size} role="img" aria-label={parts.map((p) => `${p.label}: ${p.value}`).join(', ')}>
          <g transform="rotate(-90 50 50)" fill="none">
            {visible.map((p) => {
              const length = (around * p.value) / total;
              const start = offset;
              offset += length;
              return (
                <circle
                  key={p.label}
                  cx="50"
                  cy="50"
                  r={radius}
                  stroke={p.color}
                  strokeWidth={active === p.label ? 13 : 10}
                  strokeDasharray={`${Math.max(0.8, length - gap)} ${around}`}
                  strokeDashoffset={-start}
                  opacity={active && active !== p.label ? 0.35 : 1}
                  className="donut-part viz-glow"
                  style={{ '--c': p.color }}
                  onMouseEnter={() => setActive(p.label)}
                />
              );
            })}
          </g>
        </svg>
        <div className="absolute inset-0 grid place-content-center text-center pointer-events-none">
          <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500 dark:text-slate-400">{focus ? focus.label : caption}</div>
          <div className="text-2xl font-bold tabular-nums text-slate-900 dark:text-white">{focus ? `${formatNumber((100 * focus.value) / total)}%` : center}</div>
        </div>
      </div>
      <ul className="space-y-1.5 text-xs min-w-[170px] flex-1 max-w-[260px]">
        {parts.map((p) => (
          <li key={p.label} onMouseEnter={() => setActive(p.label)} className={`flex items-center gap-2.5 px-2 py-0.5 rounded-lg transition ${active === p.label ? 'bg-slate-100 dark:bg-slate-700/50' : ''}`}>
            <span className="glow-dot" style={{ '--c': p.color }} />
            <span className="text-slate-600 dark:text-slate-300">{p.label}</span>
            <span className="ml-auto tabular-nums font-semibold text-slate-900 dark:text-white">{formatNumber(p.value, 0)}</span>
            <span className="w-11 text-right tabular-nums text-slate-400">{formatNumber((100 * p.value) / total)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Sparkline({ values, color = 'var(--viz-1)', width = 110, height = 30 }) {
  const gradientId = useId();
  const present = values.filter((v) => v != null);
  if (present.length < 2) return <span className="text-[11px] text-slate-400">sem dados</span>;
  const min = Math.min(...present);
  const span = Math.max(...present) - min || 1;
  const points = values.map((v, i) =>
    v == null ? null : [2 + (i * (width - 4)) / (values.length - 1), 3 + (height - 6) * (1 - (v - min) / span)],
  );
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} aria-hidden="true">
      <defs>
        <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={color} stopOpacity="0.3" />
          <stop offset="1" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={areaPath(points, height)} fill={`url(#${gradientId})`} />
      <path d={linePath(points)} fill="none" stroke={color} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" className="viz-glow" style={{ '--c': color }} />
    </svg>
  );
}

export function UptimeStrip({ values, buckets, bucketSeconds }) {
  return (
    <div className="flex gap-[2px] h-6 w-full min-w-[150px]">
      {values.map((v, i) => {
        const color = v == null ? 'var(--viz-empty)' : v >= 0.999 ? 'var(--viz-good)' : v >= 0.5 ? 'var(--viz-warning)' : 'var(--viz-critical)';
        return (
          <span
            key={buckets[i]}
            className="flex-1 rounded-[2px] hover:opacity-60"
            style={{ background: color }}
            title={`${formatBucket(buckets[i], bucketSeconds)}: ${v == null ? 'sem dados' : `${formatNumber(v * 100, 1)}% disponível`}`}
          />
        );
      })}
    </div>
  );
}

export function EventHeatmap({ rows, buckets, bucketSeconds, onSelect }) {
  const [hover, setHover] = useState(null);
  const max = Math.max(1, ...rows.flatMap((r) => r.events));
  const every = Math.ceil(buckets.length / 6);
  return (
    <div className="overflow-x-auto -my-2 py-2">
      <div className="relative min-w-[560px] space-y-1" onMouseLeave={() => setHover(null)}>
        {rows.map((r) => (
          <div key={r.id} className="flex items-center gap-3">
            <button
              onClick={() => onSelect(r.id)}
              className="w-36 shrink-0 truncate text-left text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:text-emerald-600 dark:hover:text-emerald-400"
            >
              {r.name}
            </button>
            <div className="flex gap-[3px] flex-1 h-7">
              {r.events.map((v, i) => (
                <span
                  key={buckets[i]}
                  className="heat-cell flex-1 rounded-[4px]"
                  style={{ background: v === 0 ? 'var(--viz-empty)' : `color-mix(in oklab, var(--viz-1) ${Math.round(25 + 75 * Math.sqrt(v / max))}%, var(--viz-empty))` }}
                  onMouseEnter={(e) => {
                    const box = e.currentTarget.closest('.relative').getBoundingClientRect();
                    const cell = e.currentTarget.getBoundingClientRect();
                    setHover({ x: cell.left - box.left + cell.width / 2, y: cell.top - box.top, width: box.width, name: r.name, t: buckets[i], v });
                  }}
                />
              ))}
            </div>
          </div>
        ))}
        <div className="flex pl-[156px] pt-1">
          {buckets.map((t, i) =>
            i % every === 0 ? (
              <span key={t} className="viz-axis-html" style={{ width: `${(100 * Math.min(every, buckets.length - i)) / buckets.length}%` }}>
                {formatBucket(t, bucketSeconds)}
              </span>
            ) : null,
          )}
        </div>
        {hover && (
          <div className="viz-tooltip !mt-0" style={{ top: Math.max(0, hover.y - 12), ...(hover.x > hover.width / 2 ? { right: hover.width - hover.x + 18 } : { left: hover.x + 18 }) }}>
            <TipBody title={`${hover.name}, ${fullTime(hover.t)}`} rows={[{ label: 'Eventos', value: hover.v, color: 'var(--viz-1)' }]} />
          </div>
        )}
      </div>
    </div>
  );
}

export function scoreColor(score) {
  return score >= 80 ? 'var(--viz-good)' : score >= 50 ? 'var(--viz-warning)' : 'var(--viz-critical)';
}

export function ScoreGauge({ score, size = 168 }) {
  const radius = 42;
  const arc = 0.75 * 2 * Math.PI * radius;
  const id = useId().replace(/:/g, '');
  const color = scoreColor(score);
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} role="img" aria-label={`Saúde ${score ?? 'sem dados'} de 100`} className="shrink-0 overflow-visible">
      <defs>
        <linearGradient id={id} x1="0" x2="1" y1="1" y2="0">
          <stop offset="0" stopColor={color} />
          <stop offset="1" stopColor={lighter(color)} />
        </linearGradient>
      </defs>
      <g transform="rotate(135 50 50)" fill="none" strokeWidth="8" strokeLinecap="round">
        <circle cx="50" cy="50" r={radius} stroke="var(--viz-empty)" strokeDasharray={`${arc} 1000`} />
        {score > 0 && (
          <circle
            cx="50"
            cy="50"
            r={radius}
            stroke={`url(#${id})`}
            strokeDasharray={`${(arc * score) / 100} 1000`}
            className="gauge-arc viz-glow"
            style={{ '--c': color }}
          />
        )}
      </g>
      <text x="50" y="55" textAnchor="middle" className="fill-slate-900 dark:fill-white" style={{ fontSize: 28, fontWeight: 800, letterSpacing: '-0.04em' }}>
        {score ?? '–'}
      </text>
      <text x="50" y="68" textAnchor="middle" className="fill-slate-500 dark:fill-slate-400" style={{ fontSize: 7 }}>
        de 100
      </text>
    </svg>
  );
}
