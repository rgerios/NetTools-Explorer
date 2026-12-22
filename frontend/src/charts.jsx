import React, { useEffect, useId, useRef, useState } from 'react';

const DAY = 86400;

export function formatBucket(t, bucketSeconds) {
  const d = new Date(t * 1000);
  const day = d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
  const time = d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  if (bucketSeconds >= DAY / 2) return day;
  return bucketSeconds >= 7200 ? `${day} ${time}` : time;
}

export function formatNumber(v, digits = 1) {
  return v == null ? '–' : v.toLocaleString('pt-BR', { maximumFractionDigits: digits });
}

function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

function niceMax(value) {
  if (value <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 5, 10].find((s) => value <= s * magnitude);
  return step * magnitude;
}

function linePath(points) {
  let path = '';
  let open = false;
  points.forEach((p) => {
    if (!p) {
      open = false;
      return;
    }
    path += `${open ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`;
    open = true;
  });
  return path;
}

function areaPath(points, baseline) {
  const segments = [];
  let current = [];
  [...points, null].forEach((p) => {
    if (p) current.push(p);
    else if (current.length) {
      segments.push(current);
      current = [];
    }
  });
  return segments
    .map((s) => `${linePath(s)}L${s[s.length - 1][0].toFixed(1)},${baseline}L${s[0][0].toFixed(1)},${baseline}Z`)
    .join('');
}

function Tooltip({ x, width, title, rows }) {
  const flip = x > width / 2;
  return (
    <div className="viz-tooltip" style={flip ? { right: width - x + 12 } : { left: x + 12 }}>
      <div className="viz-tooltip-title">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="flex items-center gap-2 whitespace-nowrap">
          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: r.color }} />
          <span className="text-slate-500 dark:text-slate-400">{r.label}</span>
          <b className="ml-auto pl-3 tabular-nums text-slate-900 dark:text-slate-50">{r.value}</b>
        </div>
      ))}
    </div>
  );
}

export function Legend({ items }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500 dark:text-slate-400">
      {items.map((i) => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-[3px]" style={{ background: i.color }} />
          {i.label}
          {i.value != null && <b className="text-slate-800 dark:text-slate-100 tabular-nums">{i.value}</b>}
        </span>
      ))}
    </div>
  );
}

const PAD = { top: 10, right: 8, bottom: 22, left: 40 };

function Axes({ width, height, max, min, buckets, bucketSeconds, x }) {
  const plotHeight = height - PAD.top - PAD.bottom;
  const labelCount = Math.max(2, Math.floor((width - PAD.left) / 90));
  const every = Math.max(1, Math.ceil(buckets.length / labelCount));
  return (
    <>
      {[0, 0.5, 1].map((f) => {
        const y = PAD.top + plotHeight * (1 - f);
        return (
          <g key={f}>
            <line x1={PAD.left} x2={width - PAD.right} y1={y} y2={y} className="viz-grid" />
            <text x={PAD.left - 8} y={y + 3} textAnchor="end" className="viz-axis">
              {formatNumber(min + (max - min) * f, 1)}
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

export function TimeSeries({ data, lines, bucketSeconds, unit = '', height = 220, domain }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  const gradientId = useId();
  const values = data.flatMap((d) => lines.map((l) => d[l.key])).filter((v) => v != null);
  const min = domain ? domain[0] : 0;
  const max = domain ? domain[1] : niceMax(Math.max(0, ...values) * 1.05);
  const plotWidth = width - PAD.left - PAD.right;
  const baseline = height - PAD.bottom;
  const x = (i) => PAD.left + (data.length > 1 ? (i * plotWidth) / (data.length - 1) : plotWidth / 2);
  const y = (v) => PAD.top + (baseline - PAD.top) * (1 - (Math.max(v, min) - min) / (max - min));

  const onMove = (e) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left - PAD.left;
    setHover(Math.max(0, Math.min(data.length - 1, Math.round((px / plotWidth) * (data.length - 1)))));
  };

  return (
    <div ref={ref} className="relative" style={{ height }}>
      {values.length === 0 ? (
        <div className="h-full flex items-center justify-center text-xs text-slate-400">Sem dados no período</div>
      ) : (
        width > 0 && (
          <svg width={width} height={height} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img">
            <defs>
              <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0" stopColor={lines[0].color} stopOpacity="0.28" />
                <stop offset="1" stopColor={lines[0].color} stopOpacity="0" />
              </linearGradient>
            </defs>
            <Axes width={width} height={height} min={min} max={max} buckets={data.map((d) => d.t)} bucketSeconds={bucketSeconds} x={x} />
            {[...lines].reverse().map((l) => {
              const points = data.map((d, i) => (d[l.key] == null ? null : [x(i), y(d[l.key])]));
              return (
                <g key={l.key}>
                  {l === lines[0] && <path d={areaPath(points, baseline)} fill={`url(#${gradientId})`} />}
                  <path d={linePath(points)} fill="none" stroke={l.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
                  {points.map((p, i) =>
                    p && !points[i - 1] && !points[i + 1] ? <circle key={i} cx={p[0]} cy={p[1]} r="3" fill={l.color} /> : null,
                  )}
                </g>
              );
            })}
            {hover != null && (
              <g>
                <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={baseline} className="viz-crosshair" />
                {lines.map((l) =>
                  data[hover][l.key] == null ? null : (
                    <circle key={l.key} cx={x(hover)} cy={y(data[hover][l.key])} r="4.5" fill={l.color} className="viz-ring" />
                  ),
                )}
              </g>
            )}
          </svg>
        )
      )}
      {hover != null && data[hover] && values.length > 0 && (
        <Tooltip
          x={x(hover)}
          width={width}
          title={new Date(data[hover].t * 1000).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}
          rows={lines.map((l) => ({
            label: l.label,
            color: l.color,
            value: data[hover][l.key] == null ? 'sem dado' : `${formatNumber(data[hover][l.key], 2)}${unit}`,
          }))}
        />
      )}
    </div>
  );
}

export function StackedBars({ data, series, bucketSeconds, height = 200, format = (v) => v }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  const totals = data.map((d) => series.reduce((sum, s) => sum + d[s.key], 0));
  const max = niceMax(Math.max(...totals, 0));
  const plotWidth = width - PAD.left - PAD.right;
  const baseline = height - PAD.bottom;
  const slot = plotWidth / data.length;
  const barWidth = Math.max(2, Math.min(22, slot - 2));
  const x = (i) => PAD.left + slot * i + slot / 2;

  return (
    <div ref={ref} className="relative" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} onMouseLeave={() => setHover(null)} role="img">
          <Axes width={width} height={height} min={0} max={max} buckets={data.map((d) => d.t)} bucketSeconds={bucketSeconds} x={x} />
          {data.map((d, i) => {
            let y = baseline;
            const visible = series.filter((s) => d[s.key] > 0);
            return (
              <g key={d.t} onMouseEnter={() => setHover(i)}>
                <rect x={PAD.left + slot * i} y={PAD.top} width={slot} height={baseline - PAD.top} className={hover === i ? 'viz-hover' : 'viz-hit'} />
                {visible.map((s, n) => {
                  const h = Math.max(2, ((baseline - PAD.top) * d[s.key]) / max);
                  y -= h;
                  const isTop = n === visible.length - 1;
                  return (
                    <rect
                      key={s.key}
                      x={x(i) - barWidth / 2}
                      y={y}
                      width={barWidth}
                      height={Math.max(1, h - (isTop || h < 4 ? 0 : 1.5))}
                      rx={isTop ? Math.min(3, barWidth / 3) : 0}
                      fill={s.color}
                    />
                  );
                })}
              </g>
            );
          })}
        </svg>
      )}
      {hover != null && data[hover] && (
        <Tooltip
          x={x(hover)}
          width={width}
          title={new Date(data[hover].t * 1000).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}
          rows={series.map((s) => ({ label: s.label, color: s.color, value: format(data[hover][s.key]) }))}
        />
      )}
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
      <path d={linePath(points)} fill="none" stroke={color} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />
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
  const max = Math.max(1, ...rows.flatMap((r) => r.events));
  const every = Math.ceil(buckets.length / 6);
  return (
    <div className="overflow-x-auto">
      <div className="min-w-[560px] space-y-[3px]">
        {rows.map((r) => (
          <div key={r.id} className="flex items-center gap-3">
            <button
              onClick={() => onSelect(r.id)}
              className="w-36 shrink-0 truncate text-left text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:text-emerald-600 dark:hover:text-emerald-400"
            >
              {r.name}
            </button>
            <div className="flex gap-[2px] flex-1 h-7">
              {r.events.map((v, i) => (
                <span
                  key={buckets[i]}
                  className="flex-1 rounded-[2px] hover:ring-1 hover:ring-slate-400"
                  style={{ background: v === 0 ? 'var(--viz-empty)' : `color-mix(in oklab, var(--viz-1) ${Math.round(25 + 75 * Math.sqrt(v / max))}%, var(--viz-empty))` }}
                  title={`${r.name} • ${formatBucket(buckets[i], bucketSeconds)}: ${v} evento(s)`}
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
      </div>
    </div>
  );
}

export function SegmentedBar({ segments }) {
  return (
    <div className="flex gap-[2px] h-3 rounded-full overflow-hidden">
      {segments
        .filter((s) => s.value > 0)
        .map((s) => (
          <span key={s.label} style={{ flexGrow: s.value, background: s.color }} title={`${s.label}: ${s.value}`} />
        ))}
    </div>
  );
}

export function scoreColor(score) {
  return score >= 80 ? 'var(--viz-good)' : score >= 50 ? 'var(--viz-warning)' : 'var(--viz-critical)';
}

export function ScoreGauge({ score, size = 168 }) {
  const radius = 42;
  const arc = 0.75 * 2 * Math.PI * radius;
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} role="img" aria-label={`Saúde ${score ?? 'sem dados'} de 100`}>
      <g transform="rotate(135 50 50)" fill="none" strokeWidth="7" strokeLinecap="round">
        <circle cx="50" cy="50" r={radius} stroke="var(--viz-empty)" strokeDasharray={`${arc} 1000`} />
        {score > 0 && (
          <circle cx="50" cy="50" r={radius} stroke={scoreColor(score)} strokeDasharray={`${(arc * score) / 100} 1000`} className="gauge-arc" />
        )}
      </g>
      <text x="50" y="55" textAnchor="middle" className="fill-slate-900 dark:fill-white" style={{ fontSize: 27, fontWeight: 700, letterSpacing: '-0.04em' }}>
        {score ?? '–'}
      </text>
      <text x="50" y="68" textAnchor="middle" className="fill-slate-400" style={{ fontSize: 7 }}>
        de 100
      </text>
    </svg>
  );
}
