import React from 'react';
import { Activity, RefreshCw } from 'lucide-react';
import { BTN, CARD, PageHeader, StatPill, StatusDot } from './ui';

export default function StatusView({ summary, sites, lastPoll, polling, onPolling, onRefresh }) {
  const onlineCount = summary.filter((s) => s.status === 'online').length;
  const totalPorts = summary.reduce((acc, s) => acc + s.total_ports, 0);
  const upPorts = summary.reduce((acc, s) => acc + s.up_ports, 0);

  return (
    <div className="space-y-6 animate-view">
      <PageHeader
        icon={Activity}
        title="Status & Polling"
        subtitle={`Monitoramento periódico dos switches • Última atualização: ${lastPoll || '-'}`}
      >
        <button
          onClick={() => onPolling(!polling)}
          className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
            polling ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/30' : 'bg-white dark:bg-slate-800 text-slate-500 dark:text-slate-400 border-slate-200 dark:border-slate-700'
          }`}
        >
          <span className={`w-2 h-2 rounded-full ${polling ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
          {polling ? 'Polling Ativo (15s)' : 'Polling Pausado'}
        </button>
        <button onClick={onRefresh} className={BTN.primary}>
          <RefreshCw className="w-3.5 h-3.5" /> Atualizar
        </button>
      </PageHeader>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatPill label="Total de Switches" value={summary.length} />
        <StatPill label="Online" value={onlineCount} accent="text-emerald-600 dark:text-emerald-400" glow="var(--viz-good)" />
        <StatPill glow="var(--viz-1)" label="Portas Ativas" value={`${upPorts} / ${totalPorts}`} />
        <StatPill glow="var(--viz-4)" label="Localidades" value={sites.length} />
      </div>

      <div className={`${CARD} overflow-x-auto`}>
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
            <tr>
              <th className="p-3.5 font-semibold">Switch</th>
              <th className="p-3.5 font-semibold">Localidade</th>
              <th className="p-3.5 font-semibold">IP</th>
              <th className="p-3.5 font-semibold">Status</th>
              <th className="p-3.5 font-semibold">Portas Up</th>
              <th className="p-3.5 font-semibold">Uplinks</th>
              <th className="p-3.5 font-semibold">MACs</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
            {summary.map((s) => (
              <tr key={s.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/40 transition">
                <td className="p-3.5 font-semibold text-slate-900 dark:text-slate-50">{s.name}</td>
                <td className="p-3.5">
                  <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 font-medium">
                    {s.site_name}
                  </span>
                </td>
                <td className="p-3.5 font-mono text-slate-600 dark:text-slate-300">{s.ip_address}</td>
                <td className="p-3.5">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-medium ${
                      s.status === 'online' ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700' : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                    }`}
                  >
                    <StatusDot online={s.status === 'online'} />
                    {s.status}
                  </span>
                </td>
                <td className="p-3.5">{s.up_ports} / {s.total_ports}</td>
                <td className="p-3.5">{s.uplinks}</td>
                <td className="p-3.5">{s.macs}</td>
              </tr>
            ))}
            {summary.length === 0 && (
              <tr>
                <td colSpan={7} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                  Nenhum switch cadastrado ainda.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
