import React, { useEffect, useState } from 'react';
import { Activity, BellRing, CircleCheck, CirclePlay, GitBranch, Info, ScrollText, UserCheck } from 'lucide-react';
import { BTN } from './ui';

const STEP = {
  start: [CirclePlay, 'var(--viz-warning)'],
  spread: [GitBranch, 'var(--viz-warning)'],
  peak: [Activity, 'var(--viz-critical)'],
  log: [ScrollText, 'var(--viz-1)'],
  notice: [BellRing, 'var(--viz-1)'],
  verdict: [UserCheck, 'var(--viz-1)'],
  info: [Info, 'var(--viz-1)'],
  end: [CircleCheck, 'var(--viz-good)'],
};
const clock = (v) => new Date(`${v}Z`).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

export default function IncidentTimeline({ alertId, authFetch }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    authFetch(`/api/reports/incidents/${alertId}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error())))
      .then((d) => alive && (setData(d), setError('')))
      .catch(() => alive && setError('Não foi possível montar a linha do tempo. Tente novamente.'));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, alertId]);
  if (!open) return <button onClick={() => setOpen(true)} className={BTN.secondary}>Ver linha do tempo</button>;
  if (error) return <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>;
  if (!data) return <p className="text-xs text-slate-500 dark:text-slate-400">Montando a linha do tempo…</p>;
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] gap-x-8 gap-y-5">
      <div>
        <h4 className="eyebrow mb-3">Linha do tempo</h4>
        <ol className="space-y-0 text-xs">
          {data.steps.map((s, n) => {
            const [Icon, color] = STEP[s.kind];
            return (
              <li key={n} className="flex gap-3">
                <span className="flex flex-col items-center">
                  <Icon className="w-4 h-4 shrink-0" style={{ color }} />
                  {n < data.steps.length - 1 && <span className="w-px flex-1 my-1 bg-slate-200 dark:bg-slate-700" />}
                </span>
                <span className="pb-4 min-w-0">
                  <span className="tabular-nums text-slate-500 dark:text-slate-400">{clock(s.at)}</span> <b>{s.title}</b>
                  {s.text && <span className="block mt-0.5 break-words text-slate-600 dark:text-slate-300">{s.text}</span>}
                </span>
              </li>
            );
          })}
        </ol>
        {!data.ended_at && <p className="text-xs text-slate-500 dark:text-slate-400">Ainda em andamento.</p>}
      </div>
      <div>
        <h4 className="eyebrow mb-3">Envolvidos</h4>
        {data.involved.length ? (
          <ul className="space-y-2 text-xs">
            {data.involved.map((h, n) => (
              <li key={n}>
                <b>{h.name || h.ip}</b> {h.name && <span className="font-mono text-slate-500 dark:text-slate-400">{h.ip}</span>}
                <span className="block text-[11px] text-slate-500 dark:text-slate-400">{[h.role, h.text].filter(Boolean).join(', ')}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-slate-500 dark:text-slate-400">Sem amostras para apontar quem participou.</p>
        )}
      </div>
    </div>
  );
}
