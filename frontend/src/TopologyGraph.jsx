import React, { useMemo, useState } from 'react';
import { Panel } from './ui';
import { Legend, scoreColor } from './charts';

const aps = (node) => {
  const n = node.connected_devices?.filter((d) => d.device_type === 'ap').length;
  return n ? `${n} ${n === 1 ? 'AP' : 'APs'}` : '';
};

const NODE_W = 156;
const NODE_H = 54;
const GAP_X = 22;
const GAP_Y = 84;

function buildLayout(nodes, edges, health) {
  const links = new Map();
  edges.forEach((e) => {
    if (e.target_id == null || e.target_id === e.source_id) return;
    const key = [e.source_id, e.target_id].sort((a, b) => a - b).join('-');
    const link = links.get(key) || { key, a: e.source_id, b: e.target_id, up: false };
    link.up = link.up || e.status === 'up';
    links.set(key, link);
  });
  const neighbors = new Map(nodes.map((n) => [n.id, []]));
  links.forEach((l) => {
    neighbors.get(l.a).push(l.b);
    neighbors.get(l.b).push(l.a);
  });

  const order = [...nodes].sort(
    (a, b) => (health.get(b.id)?.is_core ? 1 : 0) - (health.get(a.id)?.is_core ? 1 : 0) || neighbors.get(b.id).length - neighbors.get(a.id).length,
  );
  const position = new Map();
  const seen = new Set();
  let nextX = 0;
  let maxDepth = 0;

  const place = (root) => {
    const children = new Map();
    const queue = [root];
    seen.add(root);
    while (queue.length) {
      const id = queue.shift();
      children.set(id, neighbors.get(id).filter((n) => !seen.has(n) && seen.add(n)));
      queue.push(...children.get(id));
    }
    const walk = (id, depth) => {
      maxDepth = Math.max(maxDepth, depth);
      const kids = children.get(id);
      const xs = kids.map((k) => walk(k, depth + 1));
      const x = xs.length ? (xs[0] + xs[xs.length - 1]) / 2 : nextX;
      if (!xs.length) nextX += NODE_W + GAP_X;
      position.set(id, { x, y: depth * (NODE_H + GAP_Y) });
      return x;
    };
    walk(root, 0);
  };
  order.forEach((n) => !seen.has(n.id) && place(n.id));

  return { links: [...links.values()], position, width: Math.max(nextX - GAP_X, NODE_W), height: maxDepth * (NODE_H + GAP_Y) + NODE_H };
}

export default function TopologyGraph({ topology, switches, onOpenSwitch }) {
  const [failedId, setFailedId] = useState(null);
  const health = useMemo(() => new Map(switches.map((s) => [s.id, s])), [switches]);
  const { links, position, width, height } = useMemo(() => buildLayout(topology.nodes, topology.edges, health), [topology, health]);
  const [hoverId, setHoverId] = useState(null);
  const failed = health.get(failedId);
  const near = new Set(hoverId == null ? [] : [hoverId, ...links.filter((l) => l.a === hoverId || l.b === hoverId).flatMap((l) => [l.a, l.b])]);
  const isolated = new Set(failed?.isolates || []);

  const stateOf = (node) => (node.id === failedId ? 'failed' : isolated.has(node.name) ? 'isolated' : 'ok');

  return (
    <Panel
      title="Mapa da rede"
      hint="Clique em um switch para simular a queda dele e ver o que fica isolado"
      action={
        <Legend
          items={[
            { label: 'Saudável', color: 'var(--viz-good)' },
            { label: 'Atenção', color: 'var(--viz-warning)' },
            { label: 'Crítico', color: 'var(--viz-critical)' },
          ]}
        />
      }
    >
      <div className="overflow-x-auto">
        <svg viewBox={`-8 -8 ${width + 16} ${height + 16}`} style={{ minWidth: Math.min(width, 720), maxHeight: 520 }} className="w-full">
          {links.map((l) => {
            let [a, b] = [position.get(l.a), position.get(l.b)];
            if (a.y > b.y) [a, b] = [b, a];
            const names = [l.a, l.b].map((id) => topology.nodes.find((n) => n.id === id).name);
            const cut = failedId != null && (l.a === failedId || l.b === failedId || names.some((n) => isolated.has(n)));
            const [x1, y1, x2, y2] = [a.x + NODE_W / 2, a.y + NODE_H, b.x + NODE_W / 2, b.y];
            const path =
              a.y === b.y
                ? `M${x1},${y1} C${x1},${y1 + 36} ${x2},${y1 + 36} ${x2},${y1}`
                : `M${x1},${y1} C${x1},${(y1 + y2) / 2} ${x2},${(y1 + y2) / 2} ${x2},${y2}`;
            const broken = cut || !l.up;
            const faded = hoverId != null && l.a !== hoverId && l.b !== hoverId;
            return (
              <g key={l.key} fill="none" strokeWidth="2" className={`topo-edge ${faded ? 'topo-faded' : ''}`}>
                <path d={path} className={broken ? 'topo-link-cut' : 'topo-link'} />
                {!broken && <path d={path} strokeWidth="2.5" className="topo-flow" />}
              </g>
            );
          })}
          {topology.nodes.map((n) => {
            const p = position.get(n.id);
            const info = health.get(n.id);
            const state = stateOf(n);
            const color = state !== 'ok' || n.status === 'offline' ? 'var(--viz-critical)' : info ? scoreColor(info.score) : 'var(--viz-neutral)';
            return (
              <g
                key={n.id}
                transform={`translate(${p.x},${p.y})`}
                onClick={() => setFailedId(failedId === n.id ? null : n.id)}
                onKeyDown={(e) => e.key === 'Enter' && setFailedId(failedId === n.id ? null : n.id)}
                tabIndex="0"
                role="button"
                aria-label={`Simular queda de ${n.name}`}
                onMouseEnter={() => setHoverId(n.id)}
                onMouseLeave={() => setHoverId(null)}
                className={`topo-node topo-${state} ${hoverId != null && !near.has(n.id) ? 'topo-faded' : ''}`}
              >
                <rect width={NODE_W} height={NODE_H} rx="12" />
                <circle cx="16" cy="20" r="4.5" className="viz-glow" style={{ fill: color, '--c': color }} />
                <text x="28" y="24" className="topo-title">
                  {n.name.length > 18 ? `${n.name.slice(0, 17)}…` : n.name}
                </text>
                <text x="28" y="40" className="topo-sub">
                  {state === 'failed' ? 'queda simulada' : state === 'isolated' ? 'isolado' : [n.site_name, aps(n)].filter(Boolean).join(', ')}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-700/60 text-xs text-slate-600 dark:text-slate-300 flex flex-wrap items-center justify-between gap-3 min-h-10">
        {failed ? (
          <>
            <span>
              Se <b className="text-slate-900 dark:text-slate-50">{failed.name}</b> cair, {failed.ports_affected} portas ativas perdem conexão
              {failed.isolates.length > 0 ? ` e ${failed.isolates.length === 1 ? 'fica isolado' : 'ficam isolados'}: ${failed.isolates.join(', ')}.` : '. Nenhum outro switch fica isolado.'}
            </span>
            <button onClick={() => onOpenSwitch(failed.id)} className="font-semibold text-emerald-600 dark:text-emerald-400 hover:underline">
              Abrir switch
            </button>
          </>
        ) : (
          <span className="text-slate-500 dark:text-slate-400">As ligações vêm dos vizinhos CDP/LLDP coletados. Pontos em movimento são uplinks ativos; tracejado vermelho é uplink fora do ar.</span>
        )}
      </div>
    </Panel>
  );
}
