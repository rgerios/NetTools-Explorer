import React, { useState } from 'react';
import { Activity, AlertOctagon, AlertTriangle, Check, CircleHelp, Pause, ShieldBan, Waves } from 'lucide-react';
import { Sparkline, TimeSeries, formatNumber } from './charts';

const MUTED = 'text-slate-500 dark:text-slate-400';
const TONE = { good: 'text-emerald-700 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: MUTED };
export const PING_STATE = {
  down: [AlertOctagon, 'bad', 'Sem resposta'],
  loss_critical: [AlertOctagon, 'bad', 'Perda alta'],
  loss: [AlertTriangle, 'warn', 'Com perda'],
  slow: [AlertTriangle, 'warn', 'Lento'],
  jitter: [Waves, 'warn', 'Instável'],
  ok: [Check, 'good', 'Normal'],
  blocked: [ShieldBan, 'muted', 'Bloqueia ping'],
  no_data: [CircleHelp, 'muted', 'Sem medição recente'],
  paused: [Pause, 'muted', 'Pausado'],
};
const ORDER = Object.keys(PING_STATE);
const LINES = [
  ['Latência', 'latency_ms', ' ms', 'var(--viz-1)'],
  ['Perda de pacotes', 'loss_pct', '%', 'var(--viz-critical)'],
  ['Variação da latência (jitter)', 'jitter_ms', ' ms', 'var(--viz-1)'],
];

const show = (value, unit, digits = 1) => (value == null ? '–' : `${formatNumber(value, digits)}${unit}`);

export function PingWarning({ data }) {
  if (data.available) return null;
  return (
    <p role="alert" className="mb-4 flex items-start gap-2 text-xs text-rose-600 dark:text-rose-400">
      <AlertOctagon className="w-4 h-4 shrink-0" />
      O servidor não tem o comando ping, então latência e perda não são medidas. Atualize a aplicação com ./deploy.sh restart.
    </p>
  );
}

/** Destinations and switches, worst first. A row opens its history. */
export default function PingTable({ items, bucketSeconds, actions, limit }) {
  const [open, setOpen] = useState(null);
  const rows = [...items].sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || (a.kind < b.kind ? 1 : a.kind > b.kind ? -1 : 0) || a.name.localeCompare(b.name)).slice(0, limit);
  return (
    <div className="overflow-x-auto -mx-5 px-5">
      <table className="w-full min-w-[820px] text-left text-xs tabular-nums">
        <thead className={`text-[11px] ${MUTED}`}>
          <tr className="border-b border-slate-200 dark:border-slate-700">
            <th className="pb-2 pr-3 font-medium">Destino</th>
            <th className="pb-2 pr-3 font-medium">Agora</th>
            <th className="pb-2 pr-3 font-medium text-right">Latência</th>
            <th className="pb-2 pr-3 font-medium text-right">Perda</th>
            <th className="pb-2 pr-3 font-medium text-right" title="Quanto a latência varia de um pacote para o outro">Jitter</th>
            <th className="pb-2 pr-3 font-medium">Latência no período</th>
            <th className="pb-2 pr-3 font-medium text-right">Perda no período</th>
            {actions && <th className="pb-2" />}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
          {rows.map((r) => {
            const [Icon, tone, label] = PING_STATE[r.status];
            return (
              <React.Fragment key={r.key}>
                <tr className="hover:bg-slate-50 dark:hover:bg-slate-700/30">
                  <td className="py-2.5 pr-3">
                    <button onClick={() => setOpen(open === r.key ? null : r.key)} aria-expanded={open === r.key} className="text-left">
                      <span className="font-semibold text-slate-900 dark:text-slate-50">{r.name}</span>
                      <span className={`block text-[11px] ${MUTED}`}>{r.kind === 'switch' ? 'Switch, ' : ''}{r.address}</span>
                    </button>
                  </td>
                  <td className="py-2.5 pr-3 whitespace-nowrap">
                    <span className={`inline-flex items-center gap-1.5 font-semibold ${TONE[tone]}`}>
                      <Icon className="w-3.5 h-3.5" />
                      {label}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3 text-right font-semibold whitespace-nowrap">{show(r.now.latency_ms, ' ms')}</td>
                  <td className="py-2.5 pr-3 text-right font-semibold">{show(r.now.loss_pct, '%')}</td>
                  <td className="py-2.5 pr-3 text-right whitespace-nowrap">{show(r.now.jitter_ms, ' ms')}</td>
                  <td className="py-2.5 pr-3">
                    <div className="flex items-center gap-3">
                      <Sparkline values={r.series.map((p) => p.latency_ms)} width={110} height={26} />
                      <span className="whitespace-nowrap">{show(r.latency_ms, ' ms')}</span>
                    </div>
                  </td>
                  <td className="py-2.5 pr-3 text-right">{show(r.loss_pct, '%', 2)}</td>
                  {actions && <td className="py-2.5 text-right whitespace-nowrap">{actions(r)}</td>}
                </tr>
                {open === r.key && (
                  <tr>
                    <td colSpan={actions ? 8 : 7} className="py-4">
                      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                        {LINES.map(([title, key, unit, color]) => (
                          <div key={key} className="min-w-0">
                            <div className="flex items-center gap-1.5 text-xs font-semibold mb-2"><Activity className="w-3.5 h-3.5" style={{ color }} />{title}</div>
                            <TimeSeries data={r.series} lines={[{ key, label: title, color }]} bucketSeconds={bucketSeconds} unit={unit} height={160} />
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                )}
              </React.Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
