import React, { useEffect, useState } from 'react';
import { Terminal, Upload } from 'lucide-react';
import { errorText } from './errors';
import { BTN, CARD, PageHeader, StatPill, severityClass } from './ui';

const API = '/api';

export default function SyslogsView({ authFetch, isAdmin, pushToast, severity, onSeverity }) {
  const [rows, setRows] = useState([]);
  const [stats, setStats] = useState(null);
  const [search, setSearch] = useState('');

  const load = async () => {
    const params = new URLSearchParams();
    if (search) params.set('search', search);
    if (severity) params.set('severity', severity);
    const [list, totals] = await Promise.all([authFetch(`${API}/syslogs?${params.toString()}`), authFetch(`${API}/syslogs/stats`)]);
    if (list.ok) setRows(await list.json());
    else pushToast(await errorText(list, 'Erro ao carregar os syslogs.'), 'error');
    if (totals.ok) setStats(await totals.json());
  };

  useEffect(() => {
    load().catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [severity]);

  const submit = (e) => {
    e.preventDefault();
    load();
  };

  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = ''; // or choosing the same file again does nothing
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const res = await authFetch(`${API}/syslogs/upload`, { method: 'POST', body: fd });
    if (res.ok) {
      const { inserted } = await res.json();
      pushToast(`${inserted} mensagens importadas.`, 'success');
      load();
    } else {
      pushToast(res.status === 413 ? 'Arquivo maior que 20 MB. Divida-o e importe em partes.' : await errorText(res, 'Erro ao importar o arquivo.'), 'error');
    }
  };

  return (
    <div className="space-y-4 animate-view">
      <PageHeader icon={Terminal} title="Syslogs" subtitle="Mensagens recebidas dos switches" />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <form onSubmit={submit} className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filtrar mensagens..."
            className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
          />
          <select
            value={severity}
            onChange={(e) => onSeverity(e.target.value)}
            className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm"
          >
            <option value="">Todas as severidades</option>
            <option value="3">Erros e críticos</option>
            <option value="4">Avisos ou piores</option>
          </select>
          <button type="submit" className={BTN.secondary}>
            Atualizar
          </button>
        </form>
        {isAdmin && (
          <label className={BTN.primary + ' cursor-pointer px-4 py-2'}>
            <Upload className="w-4 h-4" />
            Importar .log
            <input type="file" accept=".log,.txt" onChange={upload} className="hidden" />
          </label>
        )}
      </div>

      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <StatPill label="Total de Eventos" value={stats.total} />
          {Object.entries(stats.by_severity).slice(0, 3).map(([sev, cnt]) => (
            <StatPill key={sev} label={sev} value={cnt} glow={['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(sev) ? 'var(--viz-critical)' : sev === 'WARN' ? 'var(--viz-warning)' : 'var(--viz-1)'} />
          ))}
        </div>
      )}

      <div className={`${CARD} overflow-x-auto`}>
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
            <tr>
              <th className="p-3.5 font-semibold">Horário</th>
              <th className="p-3.5 font-semibold">Severidade</th>
              <th className="p-3.5 font-semibold">Origem</th>
              <th className="p-3.5 font-semibold">Mnemonic</th>
              <th className="p-3.5 font-semibold">Mensagem</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
            {rows.map((l) => (
              <tr key={l.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                <td className="p-3.5 whitespace-nowrap tabular-nums text-slate-500 dark:text-slate-400">
                  {new Date(l.received_at + 'Z').toLocaleString('pt-BR')}
                </td>
                <td className="p-3.5">
                  <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${severityClass(l.severity_label)}`}>
                    {l.severity_label}
                  </span>
                </td>
                <td className="p-3.5 whitespace-nowrap">
                  <div className="font-semibold text-slate-800 dark:text-slate-100">{l.switch_name || 'Não cadastrado'}</div>
                  <div className="font-mono text-[11px] text-slate-500 dark:text-slate-400">{l.source_ip}</div>
                </td>
                <td className="p-3.5 font-mono text-emerald-700 font-semibold">{l.mnemonic || '-'}</td>
                <td className="p-3.5 text-slate-800 dark:text-slate-100">{l.message}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={5} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                  Nenhum evento de syslog ainda.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
