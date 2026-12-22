import React, { useState } from 'react';
import { Legend, useWidth } from './charts';
import { formatBytes } from './format';

const short = (text, max) => (text.length <= max ? text : `${text.slice(0, max - 1)}…`);
const COLORS = { deny: 'var(--viz-critical)', new: 'var(--viz-2)', '': 'var(--viz-1)' };
const kind = (e) => (e.deny ? 'deny' : e.new ? 'new' : '');

/** Around an ellipse; labels go outwards. */
function around(nodes, width, height) {
  const [cx, cy, rx, ry] = [width / 2, height / 2, Math.max(60, width / 2 - 190), height / 2 - 44];
  return nodes.map((n, i) => {
    const a = (i / nodes.length) * 2 * Math.PI - Math.PI / 2;
    const side = Math.abs(Math.cos(a)) < 0.2 ? 0 : Math.sign(Math.cos(a));
    return { ...n, id: n.key, x: cx + rx * Math.cos(a), y: cy + ry * Math.sin(a), side, below: Math.sin(a) > 0 };
  });
}

/** Who uses the focus on the left, what the focus uses on the right. */
function sides(nodes, edges, focus, width, height) {
  const find = (key) => nodes.find((n) => n.key === key);
  const column = (list, x, side, tag) => list.map((n, i) => ({ ...n, id: `${tag}${n.key}`, x, y: 34 + ((i + 0.5) * (height - 44)) / list.length, side }));
  return [
    { ...find(focus), id: focus, x: width / 2, y: height / 2 + 8, side: 0, below: true },
    ...column(edges.filter((e) => e.dst === focus).map((e) => find(e.src)), Math.min(230, width * 0.3), -1, '<'),
    ...column(edges.filter((e) => e.src === focus).map((e) => find(e.dst)), width - Math.min(230, width * 0.3), 1, '>'),
  ];
}

function curve(a, b, bend) {
  const [mx, my] = [(a.x + b.x) / 2, (a.y + b.y) / 2];
  const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  // To the side, so both ways between two nodes stay apart.
  const [qx, qy] = [mx - ((b.y - a.y) / length) * bend, my + ((b.x - a.x) / length) * bend];
  const back = Math.hypot(b.x - qx, b.y - qy) || 1;
  const gap = b.r + 5;
  return `M${a.x.toFixed(1)},${a.y.toFixed(1)}Q${qx.toFixed(1)},${qy.toFixed(1)} ${(b.x - ((b.x - qx) / back) * gap).toFixed(1)},${(b.y - ((b.y - qy) / back) * gap).toFixed(1)}`;
}

export default function DependencyGraph({ data, focus, onSelect }) {
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null); // { node } | { edge, x, y }
  const { nodes } = data;
  const focused = focus && nodes.some((n) => n.key === focus);
  // While the focus loads, the data on screen still has everything.
  const edges = focused ? data.edges.filter((e) => e.src === focus || e.dst === focus) : data.edges;
  const height = focused ? Math.max(300, 60 + 30 * Math.max(edges.filter((e) => e.dst === focus).length, edges.filter((e) => e.src === focus).length)) : Math.max(340, Math.min(620, 220 + nodes.length * 18));
  const most = Math.max(1, ...nodes.map((n) => n.bytes));
  const heaviest = Math.max(1, ...edges.map((e) => e.bytes));
  const placed = (focused ? sides(nodes, edges, focus, width, height) : around(nodes, width, height)).map((n) => ({ ...n, r: 7 + 11 * Math.sqrt(n.bytes / most) }));
  const at = new Map(placed.map((n) => [n.id, n]));
  const lines = edges.map((e) => ({
    ...e,
    id: `${e.src}>${e.dst}`,
    a: at.get(focused && e.src !== focus ? `<${e.src}` : e.src),
    b: at.get(focused && e.dst !== focus ? `>${e.dst}` : e.dst),
  }));
  const lit = (e) => !hover || (hover.edge ? hover.edge.id === e.id : e.a.id === hover.node.id || e.b.id === hover.node.id);
  const label = (key) => nodes.find((n) => n.key === key).label;
  const used = new Set(edges.map(kind));
  return (
    <div>
      <Legend
        items={[
          ...(used.has('') ? [{ label: 'Já conhecida', color: COLORS[''] }] : []),
          ...(used.has('new') ? [{ label: 'Tem conversa nova', color: COLORS.new }] : []),
          ...(used.has('deny') ? [{ label: 'Tem tráfego proibido', color: COLORS.deny }] : []),
        ]}
      />
      <div ref={ref} className="relative mt-2" style={{ height }} onPointerLeave={() => setHover(null)}>
        {width > 0 && (
          <svg width={width} height={height} role="group" aria-label="Quem depende de quem. A seta vai de quem inicia para quem atende.">
            <defs>
              {Object.entries(COLORS).map(([k, c]) => (
                <marker key={k} id={`dep-${k || 'known'}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">
                  <path d="M0,0L8,4L0,8Z" fill={c} />
                </marker>
              ))}
            </defs>
            {focused && (
              <g className="viz-axis">
                <text x={Math.min(230, width * 0.3)} y="14" textAnchor="middle">Quem depende dele</text>
                <text x={width - Math.min(230, width * 0.3)} y="14" textAnchor="middle">De quem ele depende</text>
              </g>
            )}
            {lines.map((e) => {
              const d = curve(e.a, e.b, focused ? 0 : 26);
              const show = (ev) => {
                const box = ref.current.getBoundingClientRect();
                setHover({ edge: e, x: ev.clientX - box.left, y: ev.clientY - box.top });
              };
              return (
                <g key={e.id} opacity={lit(e) ? 1 : 0.12}>
                  <path d={d} fill="none" stroke={COLORS[kind(e)]} strokeOpacity="0.75" strokeWidth={1.2 + 4 * Math.sqrt(e.bytes / heaviest)} markerEnd={`url(#dep-${kind(e) || 'known'})`} />
                  <path d={d} fill="none" stroke="transparent" strokeWidth="14" onPointerMove={show} onPointerLeave={() => setHover(null)} />
                </g>
              );
            })}
            {placed.map((n) => {
              const faded = hover?.node && hover.node.id !== n.id && !lines.some((e) => (e.a.id === n.id || e.b.id === n.id) && lit(e));
              const x = n.side ? n.x + n.side * (n.r + 6) : n.x;
              const y = n.side ? n.y + 4 : n.y + (n.below ? n.r + 15 : -n.r - 7);
              return (
                <g
                  key={n.id}
                  tabIndex="0"
                  role="button"
                  aria-label={`${n.label}. Ver só as dependências dele`}
                  className="cursor-pointer outline-offset-2"
                  opacity={faded ? 0.25 : 1}
                  onPointerEnter={() => setHover({ node: n })}
                  onPointerLeave={() => setHover(null)}
                  onFocus={() => setHover({ node: n })}
                  onBlur={() => setHover(null)}
                  onClick={() => onSelect(n)}
                  onKeyDown={(e) => e.key === 'Enter' && onSelect(n)}
                >
                  <circle cx={n.x} cy={n.y} r={n.r} fill="var(--viz-3)" className="stroke-white dark:stroke-slate-800" strokeWidth="2" />
                  <text x={x} y={y} textAnchor={n.side === 0 ? 'middle' : n.side > 0 ? 'start' : 'end'} fontSize="11.5" fontWeight="600" className="fill-slate-700 dark:fill-slate-200">
                    <title>{n.label}</title>
                    {short(n.label, n.side ? Math.max(12, Math.floor((n.side > 0 ? width - x : x) / 6.6)) : 34)}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
        {hover && (
          <div className="viz-tooltip" style={(({ x, y }) => ({ top: Math.min(y + 12, height - 110), ...(x > width / 2 ? { right: width - x + 16 } : { left: x + 16 }) }))(hover.edge ? hover : hover.node)}>
            {hover.edge ? (
              <>
                <div className="viz-tooltip-title">{label(hover.edge.src)} → {label(hover.edge.dst)}</div>
                <div><b>{formatBytes(hover.edge.bytes)}</b> em {hover.edge.conversations} {hover.edge.conversations === 1 ? 'conversa' : 'conversas'}</div>
                <div>{hover.edge.apps.join(', ')}</div>
                {hover.edge.new > 0 && <div>Novas: <b>{hover.edge.new}</b></div>}
                {hover.edge.deny > 0 && <div>Proibidas pela política: <b>{hover.edge.deny}</b></div>}
              </>
            ) : (
              <>
                <div className="viz-tooltip-title">{hover.node.label}</div>
                <div>Com os outros: <b>{formatBytes(hover.node.bytes)}</b></div>
                {hover.node.inside > 0 && <div>Dentro dele mesmo: <b>{formatBytes(hover.node.inside)}</b></div>}
                {hover.node.assets > 1 && <div>{hover.node.assets} ativos</div>}
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
