import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, ScrollText } from 'lucide-react';
import { BTN, CARD, PageHeader, logLevelClass } from './ui';

const SOURCES = {
  collector: 'Coleta SSH/Telnet',
  config_capture: 'Captura de Config (manual)',
  config_snapshot: 'Captura de Config (agendada)',
  ping_monitor: 'Monitor de Ping',
  scheduled_collection: 'Coleta Automática',
  cleanup: 'Limpeza de Dados',
  syslog_correlation: 'Correlação de Syslog',
  port_live_detail: 'Detalhe de Porta',
  auth: 'Acesso',
  syslog: 'Syslog',
  firewall: 'Firewall',
  tools: 'Ferramentas',
};

export default function AppLogsView({ authFetch }) {
  const [rows, setRows] = useState([]);
  const [level, setLevel] = useState('');

  const load = useCallback(async () => {
    const res = await authFetch(`/api/logs${level ? `?level=${level}` : ''}`).catch(() => null);
    if (res?.ok) setRows(await res.json());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [level]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, [load]);

  return (
    <div className="space-y-4 animate-view">
      <PageHeader icon={ScrollText} title="Logs da aplicação" subtitle="Coletas, capturas e tarefas executadas pelo NetTools" />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {['', 'error', 'warning', 'info'].map((lvl) => (
            <button
              key={lvl || 'all'}
              onClick={() => setLevel(lvl)}
              className={`px-3 py-1.5 rounded-full text-xs font-semibold transition ${
                level === lvl
                  ? 'pill-active text-white'
                  : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              {lvl === '' ? 'Todos' : lvl === 'error' ? 'Erros' : lvl === 'warning' ? 'Avisos' : 'Info'}
            </button>
          ))}
        </div>
        <button onClick={load} className={BTN.secondary}>
          <RefreshCw className="w-3.5 h-3.5" />
          Atualizar
        </button>
      </div>

      <div className={`${CARD} overflow-x-auto`}>
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
            <tr>
              <th className="p-3.5 font-semibold">Nível</th>
              <th className="p-3.5 font-semibold">Data/Hora</th>
              <th className="p-3.5 font-semibold">Origem</th>
              <th className="p-3.5 font-semibold">Switch</th>
              <th className="p-3.5 font-semibold">Mensagem</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
            {rows.map((l) => (
              <tr key={l.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                <td className="p-3.5">
                  <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${logLevelClass(l.level)}`}>
                    {l.level === 'error' ? 'ERRO' : l.level === 'warning' ? 'AVISO' : 'INFO'}
                  </span>
                </td>
                <td className="p-3.5 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                  {new Date(l.created_at + 'Z').toLocaleString('pt-BR')}
                </td>
                <td className="p-3.5 text-slate-600 dark:text-slate-300">{SOURCES[l.source] || l.source}</td>
                <td className="p-3.5 font-semibold text-slate-900 dark:text-slate-50">{l.switch_name || '-'}</td>
                <td className="p-3.5 text-slate-800 dark:text-slate-100">{l.message}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={5} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                  Nenhum evento registrado ainda.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
