import React, { useState } from 'react';
import { Search } from 'lucide-react';
import { errorText } from './errors';
import { BTN, CARD, PageHeader } from './ui';

const API = '/api';

export default function MacsView({ authFetch, pushToast }) {
  const [macQuery, setMacQuery] = useState('');
  const [macResults, setMacResults] = useState(null);

  const handleMacSearch = async (e) => {
    e.preventDefault();
    if (macQuery.trim().length < 2) return;
    const res = await authFetch(`${API}/switches/macs/search?q=${encodeURIComponent(macQuery)}`);
    if (res.ok) setMacResults(await res.json());
    else pushToast(await errorText(res, 'Erro ao buscar.'), 'error');
  };

  return (
    <div className="space-y-4 animate-view">
      <PageHeader icon={Search} title="Busca global de MAC" subtitle="Descubra em qual switch e porta um equipamento está ligado" />
      <form onSubmit={handleMacSearch} className="flex gap-2">
        <input
          value={macQuery}
          onChange={(e) => setMacQuery(e.target.value)}
          placeholder="Digite parte do MAC address (ex: 0011.2233 ou aa:bb)..."
          className="flex-1 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
        />
        <button type="submit" className={BTN.primary + ' px-5 py-2.5'}>
          Buscar
        </button>
      </form>
      <div className={`${CARD} overflow-x-auto`}>
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
            <tr>
              <th className="p-3.5 font-semibold">Switch</th>
              <th className="p-3.5 font-semibold">IP</th>
              <th className="p-3.5 font-semibold">MAC</th>
              <th className="p-3.5 font-semibold">VLAN</th>
              <th className="p-3.5 font-semibold">Porta</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
            {(macResults || []).map((r, i) => (
              <tr key={i} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                <td className="p-3.5 font-semibold">{r.switch_name}</td>
                <td className="p-3.5 text-slate-600 dark:text-slate-300 font-mono">{r.switch_ip}</td>
                <td className="p-3.5 font-mono text-slate-900 dark:text-slate-50 font-semibold">{r.mac_address}</td>
                <td className="p-3.5">{r.vlan_id ?? '-'}</td>
                <td className="p-3.5 font-mono">{r.port_name}{r.wifi && <span className="block font-sans text-slate-500 dark:text-slate-400">Wi-Fi: {r.wifi}</span>}</td>
              </tr>
            ))}
            {!macResults?.length && (
              <tr>
                <td colSpan={5} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                  {macResults ? 'Nenhum MAC encontrado com esse trecho.' : 'Faça uma busca acima.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
