import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  GitMerge,
  Network,
  Route,
  Search,
  Server,
} from 'lucide-react';
import { errorText } from './errors';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const API = '/api';
const TABS = [
  { value: 'search', label: 'IP → MAC → Porta' },
  { value: 'trace', label: 'Caminho L2 (Path Trace)' },
];

const QUICK_SEARCHES = [
  { label: '10.10.3.12', hint: 'IP' },
  { label: 'Cisco', hint: 'OUI' },
  { label: 'Dell', hint: 'OUI' },
  { label: 'TEL-HOSP', hint: 'VoIP' },
  { label: 'AP-HOSP', hint: 'Wi-Fi' },
];

const QUICK_TRACES = [
  { label: 'Hospital → Clínica X', from: '10.10.3.12', to: '10.10.6.12' },
  { label: 'VLAN 30 (Financeiro) → Core', from: '10.10.4.12', to: 'SW-HOSP-CORE-01' },
  { label: 'Hospital → Sede Adm', from: 'PC-HOSP-02', to: 'PC-ADM-02' },
];

export default function MacsView({ authFetch, pushToast, onOpenPort }) {
  const [subTab, setSubTab] = useState('search');

  // Search state
  const [query, setQuery] = useState('');
  const [edgeOnly, setEdgeOnly] = useState(true);
  const [results, setResults] = useState([]);
  const [searched, setSearched] = useState(false);
  const [loading, setLoading] = useState(false);

  // Path trace state
  const [fromQuery, setFromQuery] = useState('10.10.3.12');
  const [toQuery, setToQuery] = useState('10.10.6.12');
  const [trace, setTrace] = useState(null);
  const [traceError, setTraceError] = useState('');
  const [tracing, setTracing] = useState(false);

  const runSearch = async (qValue = query, edge = edgeOnly) => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ q: qValue.trim(), edge_only: edge ? 'true' : 'false' });
      const res = await authFetch(`${API}/switches/macs/search?${params}`);
      if (res.ok) {
        setResults(await res.json());
        setSearched(true);
      } else {
        pushToast(await errorText(res, 'Erro ao buscar.'), 'error');
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runSearch('', true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmit = (e) => {
    e.preventDefault();
    runSearch(query, edgeOnly);
  };

  const toggleEdge = (checked) => {
    setEdgeOnly(checked);
    runSearch(query, checked);
  };

  const runTrace = async (fromVal = fromQuery, toVal = toQuery) => {
    if (!fromVal.trim() || !toVal.trim()) return;
    setTracing(true);
    setTraceError('');
    try {
      const params = new URLSearchParams({ from: fromVal.trim(), to: toVal.trim() });
      const res = await authFetch(`${API}/switches/path-trace?${params}`);
      if (res.ok) {
        setTrace(await res.json());
      } else {
        setTrace(null);
        setTraceError(await errorText(res, 'Não foi possível rastrear o caminho.'));
      }
    } finally {
      setTracing(false);
    }
  };

  return (
    <div className="space-y-5 animate-view">
      <PageHeader
        icon={Search}
        title="Rastrear IP / MAC"
        subtitle="Cruze tabela ARP, MAC e fabricante (OUI) para localizar a porta exata de borda e o caminho L2 entre dois pontos"
      >
        <Segmented options={TABS} value={subTab} onChange={setSubTab} />
      </PageHeader>

      {subTab === 'search' && (
        <div className="space-y-4">
          <div className={`${CARD} p-4 space-y-3`}>
            <form onSubmit={handleSubmit} className="flex flex-wrap gap-2">
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Digite IP, MAC (aa:bb ou 001e.f7), hostname, fabricante (OUI) ou porta..."
                className="flex-1 min-w-[260px] bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
              />
              <button type="submit" disabled={loading} className={BTN.primary + ' px-5 py-2.5'}>
                <Search className="w-3.5 h-3.5" />
                {loading ? 'Buscando...' : 'Rastrear'}
              </button>
            </form>

            <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-slate-400 dark:text-slate-500 text-[11px]">Exemplos:</span>
                {QUICK_SEARCHES.map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() => {
                      setQuery(item.label);
                      runSearch(item.label, edgeOnly);
                    }}
                    className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-700/60 hover:bg-emerald-50 dark:hover:bg-emerald-500/15 text-slate-700 dark:text-slate-200 font-mono text-[11px] transition"
                  >
                    {item.label}
                  </button>
                ))}
                {query && (
                  <button
                    type="button"
                    onClick={() => {
                      setQuery('');
                      runSearch('', edgeOnly);
                    }}
                    className="px-2 py-1 text-[11px] text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                  >
                    Limpar
                  </button>
                )}
              </div>

              <label className="inline-flex items-center gap-2 cursor-pointer select-none text-slate-600 dark:text-slate-300">
                <input
                  type="checkbox"
                  checked={edgeOnly}
                  onChange={(e) => toggleEdge(e.target.checked)}
                  className="w-4 h-4 accent-emerald-600"
                />
                <span>Somente portas de borda (ocultar uplinks)</span>
              </label>
            </div>
          </div>

          <div className={`${CARD} overflow-x-auto`}>
            <div className="px-4 py-2.5 border-b border-slate-100 dark:border-slate-700/60 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
              <span>
                {searched ? `${results.length} registro(s) encontrado(s)` : 'Carregando tabela ARP/MAC...'}
              </span>
              <span>ARP sincronizado via Core (SW-HOSP-CORE-01)</span>
            </div>
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
                <tr>
                  <th className="p-3 font-semibold">IP / Hostname</th>
                  <th className="p-3 font-semibold">MAC &amp; Fabricante (OUI)</th>
                  <th className="p-3 font-semibold">Switch / Localidade</th>
                  <th className="p-3 font-semibold">Porta</th>
                  <th className="p-3 font-semibold">VLAN</th>
                  <th className="p-3 font-semibold text-right">Ação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                {results.map((r, i) => (
                  <tr key={`${r.switch_id}-${r.port_name}-${r.mac_address}-${i}`} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                    <td className="p-3">
                      <div className="font-mono font-semibold text-slate-900 dark:text-slate-50">{r.ip_address || '-'}</div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400">
                        {r.hostname || 'Sem hostname'}{r.arp_age_min != null ? ` • ARP ${r.arp_age_min}m` : ''}
                      </div>
                    </td>
                    <td className="p-3">
                      <div className="font-mono font-semibold text-slate-900 dark:text-slate-50">{r.mac_address}</div>
                      <div className="text-[11px] text-emerald-700 dark:text-emerald-400 font-medium">{r.vendor_oui}</div>
                    </td>
                    <td className="p-3">
                      <div className="font-semibold text-slate-900 dark:text-slate-50">{r.switch_name}</div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400 font-mono">
                        {r.switch_ip} • {r.site_name}
                      </div>
                    </td>
                    <td className="p-3">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono font-semibold text-slate-900 dark:text-slate-50">{r.port_name}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded-md text-[10px] font-semibold ${
                            r.is_uplink
                              ? 'bg-cyan-50 dark:bg-cyan-500/15 text-cyan-700 dark:text-cyan-300'
                              : 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                          }`}
                        >
                          {r.is_uplink ? 'Uplink' : 'Borda'}
                        </span>
                      </div>
                      {r.port_description && (
                        <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate max-w-[180px]">{r.port_description}</div>
                      )}
                    </td>
                    <td className="p-3 font-mono font-semibold">VLAN {r.vlan_id ?? '-'}</td>
                    <td className="p-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        {onOpenPort && (
                          <button
                            type="button"
                            onClick={() => onOpenPort(r.switch_id, r.port_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 dark:bg-emerald-500/15 hover:bg-emerald-100 dark:hover:bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 font-semibold text-[11px] transition"
                          >
                            Abrir porta <ExternalLink className="w-3 h-3" />
                          </button>
                        )}
                        <button
                          type="button"
                          title="Usar como origem no Path Trace"
                          onClick={() => {
                            setFromQuery(r.ip_address || r.mac_address);
                            setSubTab('trace');
                          }}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-emerald-400 text-slate-600 dark:text-slate-300 text-[11px] transition"
                        >
                          <Route className="w-3 h-3" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
                {!results.length && (
                  <tr>
                    <td colSpan={6} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                      Nenhum equipamento encontrado para este filtro.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === 'trace' && (
        <div className="space-y-4">
          <Panel
            title="Rastreamento de caminho L2 (switch a switch)"
            hint="Descubra por quais switches, uplinks e portas o tráfego passa entre dois IPs, MACs, hostnames ou switches, com verificação de continuidade de VLAN."
          >
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runTrace();
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                required
                value={fromQuery}
                onChange={(e) => setFromQuery(e.target.value)}
                placeholder="Origem (IP, MAC, hostname ou switch)"
                className="flex-1 min-w-[200px] bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs font-mono"
              />
              <ArrowRight className="w-4 h-4 text-slate-400 shrink-0" />
              <input
                required
                value={toQuery}
                onChange={(e) => setToQuery(e.target.value)}
                placeholder="Destino (IP, MAC, hostname ou switch)"
                className="flex-1 min-w-[200px] bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs font-mono"
              />
              <button type="submit" disabled={tracing} className={BTN.primary}>
                <GitMerge className="w-3.5 h-3.5" />
                {tracing ? 'Rastreando...' : 'Traçar caminho'}
              </button>
            </form>

            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-400 dark:text-slate-500">Cenários rápidos:</span>
              {QUICK_TRACES.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => {
                    setFromQuery(preset.from);
                    setToQuery(preset.to);
                    runTrace(preset.from, preset.to);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-700/60 hover:bg-emerald-50 dark:hover:bg-emerald-500/15 text-slate-700 dark:text-slate-200 transition"
                >
                  {preset.label}
                </button>
              ))}
            </div>

            {traceError && <p className="mt-3 text-xs text-rose-600 dark:text-rose-400">{traceError}</p>}
          </Panel>

          {trace && (
            <div className="space-y-4">
              {trace.warnings.length > 0 ? (
                <div className="rounded-2xl border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 p-4 space-y-1.5">
                  <div className="flex items-center gap-2 text-xs font-bold text-amber-800 dark:text-amber-300">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    Alertas detectados no caminho ({trace.warnings.length})
                  </div>
                  <ul className="list-disc pl-5 text-xs text-amber-900 dark:text-amber-200 space-y-1">
                    {trace.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </div>
              ) : (
                <div className="rounded-2xl border border-emerald-200 dark:border-emerald-500/30 bg-emerald-50/70 dark:bg-emerald-500/10 p-3.5 flex items-center gap-2.5 text-xs text-emerald-800 dark:text-emerald-300 font-medium">
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                  Caminho completo em {trace.hops.length} switch(es){trace.routed ? ' (com roteamento inter-VLAN no Core/Firewall)' : ' na mesma VLAN sem quebras de trunk'}.
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[
                  { title: 'Origem', data: trace.source },
                  { title: 'Destino', data: trace.destination },
                ].map(({ title, data }) => (
                  <div key={title} className={`${CARD} p-4 text-xs space-y-1`}>
                    <div className="eyebrow">{title}</div>
                    <div className="text-sm font-bold text-slate-900 dark:text-slate-50">{data.label}</div>
                    <div className="font-mono text-slate-600 dark:text-slate-300">
                      {data.ip || '-'} {data.mac ? `• ${data.mac}` : ''}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400">
                      {data.vendor_oui} • VLAN {data.vlan_id ?? '-'} • {data.switch_name}
                      {data.port_name ? ` (${data.port_name})` : ''}
                    </div>
                  </div>
                ))}
              </div>

              <Panel title={`Saltos L2 na topologia (${trace.hops.length})`}>
                <div className="space-y-3">
                  {trace.hops.map((hop, idx) => (
                    <div key={hop.switch_id} className="relative">
                      <div
                        className={`rounded-xl border p-3.5 flex flex-wrap items-center justify-between gap-3 ${
                          !hop.vlan_ok
                            ? 'border-rose-300 dark:border-rose-500/40 bg-rose-50/60 dark:bg-rose-500/10'
                            : 'border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-900/40'
                        }`}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <span className="w-7 h-7 rounded-full bg-emerald-600 text-white text-xs font-bold grid place-items-center shrink-0">
                            {hop.step}
                          </span>
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <Server className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                              <span className="font-bold text-xs text-slate-900 dark:text-slate-50">{hop.switch_name}</span>
                              <span className="text-[11px] text-slate-500 dark:text-slate-400">{hop.site_name}</span>
                            </div>
                            <div className="text-[11px] font-mono text-slate-500 dark:text-slate-400 mt-0.5">
                              {hop.switch_ip} • {hop.vendor}
                            </div>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-xs font-mono">
                          {hop.ingress_port && (
                            <button
                              type="button"
                              onClick={() => onOpenPort?.(hop.switch_id, hop.ingress_port.id)}
                              className="px-2.5 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:border-emerald-400 text-[11px]"
                            >
                              IN: <strong>{hop.ingress_port.name}</strong>
                            </button>
                          )}
                          {hop.ingress_port && hop.egress_port && <ArrowRight className="w-3.5 h-3.5 text-slate-400" />}
                          {hop.egress_port && (
                            <button
                              type="button"
                              onClick={() => onOpenPort?.(hop.switch_id, hop.egress_port.id)}
                              className={`px-2.5 py-1 rounded-lg border text-[11px] ${
                                hop.egress_port.sfp_status === 'warn'
                                  ? 'bg-amber-50 dark:bg-amber-500/15 border-amber-300 dark:border-amber-500/40 text-amber-800 dark:text-amber-200'
                                  : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-emerald-400'
                              }`}
                            >
                              OUT: <strong>{hop.egress_port.name}</strong> ({hop.egress_port.speed})
                            </button>
                          )}
                        </div>
                      </div>
                      {idx < trace.hops.length - 1 && (
                        <div className="flex justify-center py-1 text-slate-400">
                          <Network className="w-3.5 h-3.5" />
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </Panel>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
