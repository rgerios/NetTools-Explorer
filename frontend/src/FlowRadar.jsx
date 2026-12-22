import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Minus, Plus } from 'lucide-react';
import { formatNumber } from './charts';
import { formatBytes } from './format';
import { Panel, Segmented } from './ui';

const MIN_R = 17;
const MAX_R = 70;
const OUTSIDE = 'Fora da rede coletada';

/* ---------- Bubble layout and physics (adapted from NetAnalyzer) ---------- */

/** Greedy circle packing: biggest first, each one at the free spot closest to the centre. */
function pack(items, gap, aspect = 1) {
  const placed = [];
  [...items]
    .sort((a, b) => b.r - a.r)
    .forEach((item) => {
      const step = Math.max(2, item.r / 3);
      const phase = (placed.length * 2.399963) % (2 * Math.PI);
      for (let d = 0; ; d += step) {
        const samples = Math.max(8, Math.ceil((2 * Math.PI * Math.max(d, step)) / step));
        for (let i = 0; i < samples; i += 1) {
          const a = phase + (i / samples) * 2 * Math.PI;
          const [x, y] = [Math.cos(a) * d * aspect, Math.sin(a) * d];
          if (placed.every((c) => Math.hypot(x - c.x, y - c.y) >= item.r + c.r + gap)) {
            placed.push({ ...item, x, y });
            return;
          }
        }
      }
    });
  return placed;
}

const radiusOf = (value, max) => MIN_R + (MAX_R - MIN_R) * Math.sqrt(value / max);

function layoutHosts(hosts, aspect) {
  const max = Math.max(1, ...hosts.map((h) => h.bytes));
  const byGroup = hosts.reduce((m, h) => m.set(h.group, [...(m.get(h.group) || []), h]), new Map());
  const circles = [...byGroup].map(([name, members]) => {
    const inner = pack(members.map((h) => ({ host: h, r: radiusOf(h.bytes, max) })), 4);
    const r = Math.max(...inner.map((c) => Math.hypot(c.x, c.y) + c.r)) + 22;
    return { name, inner, r };
  });
  const groups = pack(circles, 12, aspect);
  const bubbles = groups.flatMap((g) => g.inner.map((c) => ({ ...c, x: c.x + g.x, y: c.y + g.y, parent: g, ox: 0, oy: 0, vx: 0, vy: 0 })));
  const edge = (pick, sign) => Math[sign > 0 ? 'max' : 'min'](...groups.map((g) => g[pick] + sign * g.r));
  const [x0, y0] = [edge('x', -1) - 10, edge('y', -1) - 10];
  return { groups, bubbles, box: [x0, y0, edge('x', 1) + 10 - x0, edge('y', 1) + 10 - y0] };
}

/** The pointer pushes nearby bubbles (with a slight swirl) and a spring brings them back. */
function step(bubbles, pointer, dt, t) {
  bubbles.forEach((b, i) => {
    let tx = Math.sin(t * 0.0007 + i * 1.7) * 2.4;
    let ty = Math.cos(t * 0.0006 + i * 2.1) * 2.4;
    if (pointer) {
      const [dx, dy] = [b.x - pointer.x, b.y - pointer.y];
      const d = Math.hypot(dx, dy) || 1;
      const edge = d - b.r;
      if (edge > 0 && edge < 170) {
        const f = (1 - edge / 170) ** 1.6 * Math.min(1.6, Math.max(0.55, 28 / b.r));
        tx += (dx / d) * 30 * f - (dy / d) * 12 * f;
        ty += (dy / d) * 30 * f + (dx / d) * 12 * f;
      }
    }
    b.vx += (70 * (tx - b.ox) - 9 * b.vx) * dt;
    b.vy += (70 * (ty - b.oy) - 9 * b.vy) * dt;
    b.ox += b.vx * dt;
    b.oy += b.vy * dt;
    const [ax, ay] = [b.x + b.ox - b.parent.x, b.y + b.oy - b.parent.y];
    const dist = Math.hypot(ax, ay);
    const limit = Math.max(0, b.parent.r - b.r - 2);
    if (dist > limit) {
      b.ox = b.parent.x + (ax * limit) / dist - b.x;
      b.oy = b.parent.y + (ay * limit) / dist - b.y;
    }
  });
}

const HEAT = [[0, 218], [0.2, 195], [0.4, 150], [0.6, 58], [0.8, 28], [1, 2]];
function heatHue(t) {
  const i = Math.max(1, HEAT.findIndex(([stop]) => t <= stop));
  const [[t0, h0], [t1, h1]] = [HEAT[i - 1], HEAT[i]];
  return Math.round(h0 + ((t - t0) / (t1 - t0)) * (h1 - h0));
}
const HEAT_CSS = `linear-gradient(90deg, ${HEAT.map(([t, h]) => `hsl(${h} 85% 50%) ${t * 100}%`).join(', ')})`;

const shorten = (text, max) => (text.length <= max ? text : `${text.slice(0, Math.max(1, max - 1))}…`);
const hostName = (h) => h.name || h.ip;

function Bubbles({ hosts, active, onActive, onSelect }) {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState([0, 0]);
  const [stage, setStage] = useState(null);
  const [aspect, setAspect] = useState(1.6);
  const svg = useRef(null);
  const scene = useRef(null);
  const nodes = useRef(new Map());
  const pointer = useRef(null);
  const drag = useRef(null);

  useEffect(() => {
    if (!stage) return undefined;
    const observer = new ResizeObserver(([e]) => setAspect(Math.min(1.8, Math.max(0.7, Math.round((e.contentRect.width / e.contentRect.height) * 5) / 5))));
    observer.observe(stage);
    return () => observer.disconnect();
  }, [stage]);

  const { groups, bubbles, box } = useMemo(() => layoutHosts(hosts, aspect), [hosts, aspect]);

  useEffect(() => {
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.classList.contains('no-fx');
    if (still) return undefined;
    let raf = 0;
    let last = performance.now();
    const tick = (t) => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min(0.05, (t - last) / 1000);
      last = t;
      if (document.hidden) return;
      step(bubbles, pointer.current, dt, t);
      bubbles.forEach((b) => nodes.current.get(b.host.ip)?.setAttribute('transform', `translate(${b.ox.toFixed(2)} ${b.oy.toFixed(2)})`));
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [bubbles]);

  const onPointerMove = (e) => {
    if (drag.current) {
      const { x, y, start, scale } = drag.current;
      pointer.current = null;
      setPan([start[0] + (e.clientX - x) / scale, start[1] + (e.clientY - y) / scale]);
      return;
    }
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(scene.current.getScreenCTM().inverse());
    pointer.current = { x: p.x, y: p.y };
  };
  const endDrag = () => {
    drag.current = null;
  };
  const [cx, cy] = [box[0] + box[2] / 2, box[1] + box[3] / 2];

  return (
    <div
      ref={setStage}
      className="radar-stage relative h-[540px] rounded-2xl overflow-hidden select-none touch-none cursor-grab active:cursor-grabbing"
      onPointerMove={onPointerMove}
      onPointerDown={(e) => {
        if (e.button !== 0 || e.target.closest('.bubble, button')) return;
        drag.current = { x: e.clientX, y: e.clientY, start: pan, scale: svg.current.getScreenCTM().a };
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onPointerLeave={() => {
        pointer.current = null;
        endDrag();
        onActive(null);
      }}
    >
      <svg ref={svg} viewBox={box.join(' ')} className={`w-full h-full ${active ? 'radar-hover' : ''}`} role="group" aria-label="Hosts por volume de tráfego, agrupados pelo switch onde estão ligados">
        <g ref={scene} transform={`translate(${cx + pan[0]} ${cy + pan[1]}) scale(${zoom}) translate(${-cx} ${-cy})`}>
          {groups.map((g) => (
            <g key={g.name}>
              <circle cx={g.x} cy={g.y} r={g.r} className="bubble-group" />
              <text x={g.x} y={g.y + g.r - 7} textAnchor="middle" className="bubble-group-label">
                {shorten(g.name, Math.floor(g.r / 3.6))}
              </text>
            </g>
          ))}
          {bubbles.map(({ host, x, y, r }) => {
            const t = (r - MIN_R) / (MAX_R - MIN_R);
            const hue = heatHue(t);
            const size = Math.max(9.5, Math.min(15, r * 0.28));
            const activate = () => onActive({ kind: 'host', id: host.ip, host });
            return (
              <g key={host.ip} ref={(el) => (el ? nodes.current.set(host.ip, el) : nodes.current.delete(host.ip))}>
                <g
                  className={`bubble ${active?.id === host.ip ? 'is-active' : ''}`}
                  tabIndex="0"
                  role="button"
                  aria-label={`${hostName(host)}, ${formatBytes(host.bytes)}. Filtrar por este IP`}
                  onPointerEnter={activate}
                  onPointerLeave={() => onActive(null)}
                  onFocus={activate}
                  onBlur={() => onActive(null)}
                  onPointerDown={(e) => e.button === 0 && onSelect(host.ip)}
                  onKeyDown={(e) => e.key === 'Enter' && onSelect(host.ip)}
                >
                  <circle
                    cx={x}
                    cy={y}
                    r={r}
                    className="bubble-disc"
                    fill={`hsl(${hue} 90% 56% / ${(0.16 + 0.26 * t).toFixed(2)})`}
                    stroke={`hsl(${hue} 82% 48%)`}
                    strokeWidth={1.3 + 2 * t}
                    style={{ filter: `drop-shadow(0 0 ${Math.round(2 + 13 * t)}px hsl(${hue} 95% 55% / ${(0.15 + 0.5 * t).toFixed(2)}))` }}
                  />
                  {r >= 22 && (
                    <>
                      <text x={x} y={y - size * 0.1} textAnchor="middle" fontSize={size} fontWeight="600">
                        {shorten(hostName(host), Math.floor((r * 1.75) / (size * 0.58)))}
                      </text>
                      <text x={x} y={y + size * 1.1} textAnchor="middle" fontSize={size * 0.88} fontWeight="700">
                        {formatBytes(host.bytes)}
                      </text>
                    </>
                  )}
                </g>
              </g>
            );
          })}
        </g>
      </svg>
      <div className="absolute left-4 bottom-3.5 flex items-center gap-2 text-[10.5px] text-slate-500 dark:text-slate-400 pointer-events-none">
        menos tráfego <span className="h-2 w-24 rounded-full" style={{ background: HEAT_CSS }} /> mais tráfego
      </div>
      <div className="absolute right-3 bottom-3 flex gap-1.5">
        {[
          ['Aproximar', Plus, 0.25],
          ['Afastar', Minus, -0.25],
        ].map(([label, Icon, delta]) => (
          <button
            key={label}
            aria-label={label}
            onClick={() => setZoom((z) => Math.min(3, Math.max(0.5, z + delta)))}
            className="w-8 h-8 grid place-items-center rounded-full bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:border-emerald-400 transition"
          >
            <Icon className="w-4 h-4" />
          </button>
        ))}
      </div>
    </div>
  );
}

/* ---------- Radial disc ---------- */

const [CX, CY, R_OUT, R_IN, SPAN] = [350, 300, 220, 104, 106];
const RINGS = 10;
const SECTORS = [
  { id: 'sources', label: 'Origens', start: -53, color: 'var(--viz-1)' },
  { id: 'destinations', label: 'Destinos', start: 67, color: 'var(--viz-3)' },
  { id: 'services', label: 'Serviços', start: 187, color: 'var(--viz-4)' },
];

function polar(r, degrees) {
  const a = ((degrees - 90) * Math.PI) / 180;
  return [CX + r * Math.cos(a), CY + r * Math.sin(a)];
}

function arc(r, from, to) {
  const [[x0, y0], [x1, y1]] = [polar(r, from), polar(r, to)];
  return `M${x0.toFixed(1)},${y0.toFixed(1)}A${r},${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x1.toFixed(1)},${y1.toFixed(1)}`;
}

function Disc({ data, active, onActive, onSelect, onService }) {
  const ofHost = (kind) => (h) => ({ kind, id: `${kind}-${h.ip}`, label: h.ip, host: h, value: h.bytes });
  const items = {
    sources: data.top_sources.map(ofHost('source')),
    destinations: data.top_destinations.map(ofHost('destination')),
    services: data.services.map((s) => ({ kind: 'service', id: `service-${s.key}`, label: s.label, service: s, value: s.bytes })),
  };
  const ring = (R_OUT - R_IN) / RINGS;
  return (
    <div className="radar-stage rounded-2xl h-[540px]">
      <svg viewBox="0 0 700 600" className={`w-full h-full ${active ? 'radar-hover' : ''}`} role="group" aria-label="Origens, destinos e serviços com mais tráfego">
        <circle cx={CX} cy={CY} r={R_OUT + 8} fill="none" stroke="var(--viz-empty)" strokeDasharray="2 6" />
        <circle cx={CX} cy={CY} r={R_IN - 18} fill="none" stroke="#10b981" strokeWidth="2.5" className="viz-glow" style={{ '--c': '#10b981' }} />
        <text x={CX} y={CY + 4} textAnchor="middle" fontSize="25" fontWeight="800" className="fill-slate-900 dark:fill-white">
          {formatBytes(data.totals.bytes)}
        </text>
        <text x={CX} y={CY + 25} textAnchor="middle" fontSize="11" className="fill-slate-500 dark:fill-slate-400">
          no período
        </text>
        {SECTORS.map((s) => {
          const list = items[s.id].slice(0, RINGS);
          const max = Math.max(1, ...list.map((i) => i.value));
          const [tx, ty] = polar(R_OUT + 16, s.start + SPAN / 2);
          const anchor = Math.abs(tx - CX) < 1 ? 'middle' : tx > CX ? 'start' : 'end';
          return (
            <g key={s.id}>
              <text x={tx} y={ty} textAnchor={anchor} dominantBaseline="central" fontSize="11" fontWeight="700" letterSpacing="1.4" className="fill-slate-600 dark:fill-slate-300">
                {s.label.toUpperCase()}
              </text>
              {Array.from({ length: RINGS }, (_, i) => (
                <path key={i} d={arc(R_OUT - i * ring, s.start, s.start + SPAN)} fill="none" stroke="var(--viz-empty)" strokeWidth="6" strokeDasharray="3 2.4" />
              ))}
              {list.map((it, i) => {
                const r = R_OUT - i * ring;
                const isActive = active?.id === it.id;
                const select = () => (it.host ? onSelect(it.host.ip) : onService(it.service.key));
                return (
                  <g
                    key={it.id}
                    className={`ring-item ${isActive ? 'is-active' : ''}`}
                    tabIndex="0"
                    role="button"
                    aria-label={`${s.label}: ${it.label}, ${formatBytes(it.value)}`}
                    onMouseEnter={() => onActive(it)}
                    onMouseLeave={() => onActive(null)}
                    onFocus={() => onActive(it)}
                    onBlur={() => onActive(null)}
                    onClick={select}
                    onKeyDown={(e) => e.key === 'Enter' && select()}
                  >
                    <path d={arc(r, s.start, s.start + SPAN)} fill="none" stroke="transparent" strokeWidth={ring} />
                    <path
                      d={arc(r, s.start, s.start + SPAN * Math.max(0.03, it.value / max))}
                      fill="none"
                      stroke={s.color}
                      strokeWidth={isActive ? 9 : 6}
                      strokeDasharray="3 2.4"
                      className="viz-glow"
                      style={{ '--c': s.color, transition: 'stroke-width 0.15s' }}
                    />
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ---------- Panel ---------- */

function Details({ active, hosts, total }) {
  if (!active) {
    return (
      <>
        <p className="eyebrow">Passe o mouse</p>
        <p className="mt-2 text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
          Veja quem é o host, onde está ligado e quanto trafegou. Clique para filtrar a tela por ele.
        </p>
        <ul className="mt-5 space-y-2.5 text-xs">
          {hosts.slice(0, 5).map((h) => (
            <li key={h.ip} className="flex justify-between gap-3">
              <span className="truncate text-slate-600 dark:text-slate-300">{hostName(h)}</span>
              <b className="tabular-nums whitespace-nowrap">{formatBytes(h.bytes)}</b>
            </li>
          ))}
        </ul>
      </>
    );
  }
  const { host, service } = active;
  const bytes = (host || service).bytes;
  const rows = [
    ['Volume', formatBytes(bytes)],
    active.kind === 'host' && ['Enviado', formatBytes(host.sent)],
    active.kind === 'host' && ['Recebido', formatBytes(host.received)],
    host?.peers != null && [active.kind === 'source' ? 'Destinos' : 'Origens', host.peers],
    service && ['Pacotes', formatNumber(service.packets, 0)],
    active.kind !== 'host' && ['Participação', `${formatNumber((100 * bytes) / Math.max(1, total))}%`],
  ].filter(Boolean);
  const place = host?.location;
  return (
    <>
      <p className="eyebrow">{{ host: 'Host', source: 'Origem', destination: 'Destino', service: 'Serviço' }[active.kind]}</p>
      <p className="mt-1.5 text-base font-bold break-words text-slate-900 dark:text-white">{host ? hostName(host) : service.label}</p>
      {host && hostName(host) !== host.ip && <p className="text-xs font-mono text-slate-500 dark:text-slate-400">{host.ip}</p>}
      {host && (
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          {place ? `${place.switch_name} ${place.port}${place.description ? `, ${place.description}` : ''}` : OUTSIDE}
        </p>
      )}
      <dl className="mt-4 space-y-2 text-xs">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-3">
            <dt className="text-slate-500 dark:text-slate-400">{label}</dt>
            <dd className="font-bold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

export default function FlowRadar({ data, onSelect, onService }) {
  const [mode, setMode] = useState('bubbles');
  const [active, setActive] = useState(null);
  const hosts = useMemo(() => data.hosts.map((h) => ({ ...h, group: h.location?.switch_name || OUTSIDE })), [data.hosts]);
  if (!hosts.length) return null;
  return (
    <Panel
      title="Radar de tráfego"
      hint={mode === 'bubbles' ? `Os ${hosts.length} hosts com mais tráfego, agrupados pelo switch onde estão ligados` : 'Cada anel é um item; o comprimento do arco mostra o volume'}
      action={
        <Segmented
          value={mode}
          onChange={(m) => {
            setActive(null);
            setMode(m);
          }}
          options={[
            { value: 'bubbles', label: 'Bolhas' },
            { value: 'disc', label: 'Disco' },
          ]}
        />
      }
    >
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_230px] gap-5">
        {mode === 'bubbles' ? (
          <Bubbles hosts={hosts} active={active} onActive={setActive} onSelect={onSelect} />
        ) : (
          <Disc data={data} active={active} onActive={setActive} onSelect={onSelect} onService={onService} />
        )}
        <div className="min-h-52" aria-live="polite">
          <Details active={active} hosts={hosts} total={data.totals.bytes} />
        </div>
      </div>
    </Panel>
  );
}
