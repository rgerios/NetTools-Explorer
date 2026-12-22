import React, { useState } from 'react';
import { Legend, formatNumber, niceMax, useWidth } from './charts';

const PAD = { top: 16, right: 14, bottom: 22, left: 46 };
const HEIGHT = 240;
const date = (d, year) => new Date(`${d}T12:00:00`).toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', ...(year && { year: 'numeric' }) });
const mbps = (v) => `${formatNumber(v / 1e6, 0)} Mbit/s`;

/** Weekly level of a link, the trend line and its uncertainty up to the horizon. */
export default function TrendChart({ points, limit }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  const top = niceMax((Math.max(limit, ...points.map((p) => Math.max(p.level || 0, p.expected || 0))) / 1e6) * 1.1) * 1e6;
  const first = Date.parse(points[0].day);
  const span = Date.parse(points[points.length - 1].day) - first || 1;
  const plot = width - PAD.left - PAD.right;
  const base = HEIGHT - PAD.bottom;
  const x = (p) => PAD.left + ((Date.parse(p.day) - first) / span) * plot;
  const y = (v) => base - (Math.min(v, top) / top) * (base - PAD.top);
  const path = (rows, key) => rows.map((p, i) => `${i ? 'L' : 'M'}${x(p).toFixed(1)},${y(p[key]).toFixed(1)}`).join('');
  const measured = points.filter((p) => p.level != null);
  const forecast = points.filter((p) => p.expected != null);
  const every = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor(plot / 80))));
  const move = (e) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setHover(points.reduce((best, p) => (Math.abs(x(p) - px) < Math.abs(x(best) - px) ? p : best)));
  };
  return (
    <div>
      <Legend items={[{ label: 'Uso semanal (p95)', color: 'var(--viz-1)' }, ...(forecast.length ? [{ label: 'Projeção, com faixa de 95%', color: 'var(--viz-2)' }] : []), { label: 'Limite de planejamento', color: 'var(--viz-critical)' }]} />
      <div ref={ref} className="relative mt-2" style={{ height: HEIGHT }}>
        {width > 0 && (
          <svg width={width} height={HEIGHT} role="img" aria-label="Uso semanal do link e projeção até o limite" onPointerMove={move} onPointerLeave={() => setHover(null)}>
            {[0, 0.25, 0.5, 0.75, 1].map((f) => (
              <g key={f}>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(top * f)} y2={y(top * f)} className="viz-grid" strokeDasharray="2 6" />
                <text x={PAD.left - 8} y={y(top * f) + 3} textAnchor="end" className="viz-axis">{formatNumber((top * f) / 1e6, 0)}</text>
              </g>
            ))}
            {points.map((p, i) => i % every === 0 && x(p) < width - 24 && <text key={p.day} x={x(p)} y={HEIGHT - 5} textAnchor="middle" className="viz-axis">{date(p.day)}</text>)}
            {forecast.length > 0 && (
              <>
                <path d={`${path(forecast, 'high')}${path([...forecast].reverse(), 'low').replace('M', 'L')}Z`} fill="var(--viz-2)" opacity="0.18" />
                <path d={path(forecast, 'expected')} fill="none" stroke="var(--viz-2)" strokeWidth="2" strokeDasharray="6 4" />
              </>
            )}
            <line x1={PAD.left} x2={width - PAD.right} y1={y(limit)} y2={y(limit)} stroke="var(--viz-critical)" strokeWidth="1.5" />
            <path d={path(measured, 'level')} fill="none" stroke="var(--viz-1)" strokeWidth="2" strokeLinejoin="round" />
            {hover && (
              <g pointerEvents="none">
                <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={base} className="viz-crosshair" />
                {[['level', 'var(--viz-1)'], ['expected', 'var(--viz-2)']].map(([k, c]) => hover[k] != null && <circle key={k} cx={x(hover)} cy={y(hover[k])} r="4.5" fill="#fff" stroke={c} strokeWidth="2.5" />)}
              </g>
            )}
          </svg>
        )}
        {hover && (
          <div className="viz-tooltip" style={x(hover) > width / 2 ? { right: width - x(hover) + 14 } : { left: x(hover) + 14 }}>
            <div className="viz-tooltip-title">Semana até {date(hover.day, true)}</div>
            {hover.level != null && <div>Uso (p95): <b>{mbps(hover.level)}</b></div>}
            {hover.expected != null && <div>Projeção: <b>{mbps(hover.expected)}</b>, de {mbps(hover.low)} a {mbps(hover.high)}</div>}
          </div>
        )}
      </div>
      <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">Mbit/s. Cada ponto é a média dos cinco dias mais movimentados da semana.</p>
    </div>
  );
}
