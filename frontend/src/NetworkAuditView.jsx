import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileDiff,
  FileSearch,
  Layers,
  Server,
} from 'lucide-react';
import { errorText } from './errors';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const API = '/api';
const TABS = [
  { value: 'vlans', label: 'Explorador de VLANs' },
  { value: 'search', label: 'Busca global em configs' },
  { value: 'compare', label: 'Comparar switches' },
];
const QUICK_GREPS = ['vlan 30', 'bpduguard', 'ntp server', 'native vlan', 'logging host', 'storm-control'];

function Highlight({ text, term }) {
  if (!term) return text;
  const idx = text.toLowerCase().indexOf(term.toLowerCase());
  if (idx < 0) return text;
  return (
    <>
      {text.slice(0, idx)}
      <mark className="bg-amber-300/80 dark:bg-amber-400/40 text-slate-950 dark:text-white rounded px-0.5">{text.slice(idx, idx + term.length)}</mark>
      {text.slice(idx + term.length)}
    </>
  );
}

export default function NetworkAuditView({ authFetch, switches, onOpenSwitch, pushToast }) {
  const [subTab, setSubTab] = useState('vlans');

  // VLAN explorer state
  const [vlanData, setVlanData] = useState(null);
  const [selectedVlanId, setSelectedVlanId] = useState(null);
  const [vlanError, setVlanError] = useState('');

  // Global config search state
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState(null);
  const [searching, setSearching] = useState(false);

  // Cross-switch compare state
  const [leftId, setLeftId] = useState('');
  const [rightId, setRightId] = useState('');
  const [onlyDiff, setOnlyDiff] = useState(true);
  const [compareData, setCompareData] = useState(null);
  const [comparing, setComparing] = useState(false);

  useEffect(() => {
    authFetch(`${API}/switches/vlans/explorer`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error())))
      .then((d) => {
        if (d) {
          setVlanData(d);
          const withWarn = d.vlans.find((v) => v.warnings.length > 0);
          setSelectedVlanId(withWarn?.vlan_id ?? d.vlans[0]?.vlan_id ?? null);
        }
      })
      .catch(() => setVlanError('Não foi possível carregar as VLANs. Tente novamente.'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (switches.length >= 2 && !leftId && !rightId) {
      const acc1 = switches[0];
      const acc2 = switches[1];
      setLeftId(String(acc1.id));
      setRightId(String(acc2.id));
    }
  }, [switches, leftId, rightId]);

  const runConfigSearch = async (qVal = searchQuery) => {
    if (qVal.trim().length < 2) return;
    setSearching(true);
    try {
      const res = await authFetch(`${API}/switches/configs/search?q=${encodeURIComponent(qVal.trim())}`);
      if (res.ok) setSearchResults(await res.json());
      else pushToast(await errorText(res, 'Erro na busca global.'), 'error');
    } finally {
      setSearching(false);
    }
  };

  const runCompare = async (lId = leftId, rId = rightId) => {
    if (!lId || !rId) return;
    setComparing(true);
    try {
      const res = await authFetch(`${API}/switches/configs/compare?left_id=${lId}&right_id=${rId}`);
      if (res.ok) setCompareData(await res.json());
      else pushToast(await errorText(res, 'Erro ao comparar switches.'), 'error');
    } finally {
      setComparing(false);
    }
  };

  useEffect(() => {
    if (subTab === 'compare' && leftId && rightId && !compareData) {
      runCompare(leftId, rightId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subTab, leftId, rightId]);

  const selectedVlan = vlanData?.vlans.find((v) => v.vlan_id === selectedVlanId) || null;
  const visibleDiffLines = compareData
    ? onlyDiff
      ? compareData.lines.filter((l) => l.op !== 'ctx')
      : compareData.lines
    : [];

  return (
    <div className="space-y-5 animate-view">
      <PageHeader
        icon={Layers}
        title="VLANs &amp; Configurações"
        subtitle="Auditoria cross-switch de VLANs nos trunks, busca global de texto em todas as configs e comparação entre switches"
      >
        <Segmented options={TABS} value={subTab} onChange={setSubTab} />
      </PageHeader>

      {/* SUBTAB 1: VLAN EXPLORER */}
      {subTab === 'vlans' && (
        <div className="space-y-4">
          {vlanData && (
            <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
              <StatPill label="VLANs mapeadas" value={vlanData.total_vlans} note={`Distribuídas em ${vlanData.total_switches} switches`} />
              <StatPill
                label="Com inconsistências"
                value={vlanData.with_warnings}
                glow={vlanData.with_warnings > 0 ? 'var(--viz-warning)' : 'var(--viz-good)'}
                note="Nome diferente, ou não passa entre switches"
              />
              <StatPill
                label="Switches auditados"
                value={vlanData.total_switches}
                glow="var(--viz-good)"
                note="Portas access, trunks permitidos e MACs por VLAN"
              />
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="space-y-2">
              {(vlanData?.vlans || []).map((v) => (
                <button
                  key={v.vlan_id}
                  type="button"
                  onClick={() => setSelectedVlanId(v.vlan_id)}
                  className={`w-full text-left nt-card p-3.5 rounded-2xl border transition ${
                    selectedVlanId === v.vlan_id
                      ? 'bg-emerald-50 dark:bg-[#12302f] border-emerald-400 dark:border-emerald-500/60 ring-1 ring-emerald-300 dark:ring-emerald-500/30'
                      : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-emerald-300'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-bold text-sm text-slate-900 dark:text-slate-50">VLAN {v.vlan_id}</span>
                    {v.warnings.length > 0 ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-200 text-[10px] font-semibold">
                        <AlertTriangle className="w-3 h-3" /> {v.warnings.length} alerta(s)
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 text-[10px] font-semibold">
                        <CheckCircle2 className="w-3 h-3" /> OK
                      </span>
                    )}
                  </div>
                  <div className="text-xs font-semibold text-slate-700 dark:text-slate-200 mt-1">{v.names.join(' / ')}</div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                    {v.switch_count}/{v.total_switches} switches • {v.access_ports} access • {v.trunk_ports} trunks • {v.mac_count} MACs
                  </div>
                </button>
              ))}
            </div>

            <div className="lg:col-span-2">
              {selectedVlan ? (
                <Panel
                  title={`VLAN ${selectedVlan.vlan_id} — ${selectedVlan.primary_name}`}
                  hint={`Presente em ${selectedVlan.switch_count} de ${selectedVlan.total_switches} switches`}
                >
                  {selectedVlan.warnings.length > 0 && (
                    <div className="mb-4 rounded-xl border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 p-3.5 space-y-1.5">
                      <div className="text-xs font-bold text-amber-800 dark:text-amber-200 flex items-center gap-1.5">
                        <AlertTriangle className="w-4 h-4 shrink-0" /> Divergências detectadas nesta VLAN
                      </div>
                      <ul className="list-disc pl-5 text-xs text-amber-900 dark:text-amber-100 space-y-1">
                        {selectedVlan.warnings.map((w, i) => (
                          <li key={i} className="flex flex-wrap items-center justify-between gap-2">
                            <span>{w.text}</span>
                            {w.switch_id && onOpenSwitch && (
                              <button
                                type="button"
                                onClick={() => onOpenSwitch(w.switch_id)}
                                className="text-emerald-700 dark:text-emerald-400 font-semibold hover:underline inline-flex items-center gap-1"
                              >
                                Abrir {w.switch_name} <ExternalLink className="w-3 h-3" />
                              </button>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="text-[10px] uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700">
                        <tr>
                          <th className="py-2 pr-3 font-semibold">Switch</th>
                          <th className="py-2 pr-3 font-semibold">Localidade</th>
                          <th className="py-2 pr-3 font-semibold">Nome da VLAN</th>
                          <th className="py-2 pr-3 font-semibold text-right">Portas Access</th>
                          <th className="py-2 pr-3 font-semibold text-right">Trunks</th>
                          <th className="py-2 font-semibold text-right">MACs</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                        {selectedVlan.switches.map((s) => (
                          <tr
                            key={s.switch_id}
                            onClick={() => onOpenSwitch?.(s.switch_id)}
                            className="hover:bg-slate-50 dark:hover:bg-slate-700/40 cursor-pointer"
                          >
                            <td className="py-2.5 pr-3 font-semibold text-slate-900 dark:text-slate-50 flex items-center gap-1.5">
                              <Server className="w-3.5 h-3.5 text-emerald-600" /> {s.switch_name}
                            </td>
                            <td className="py-2.5 pr-3 text-slate-500 dark:text-slate-400">{s.site_name}</td>
                            <td className="py-2.5 pr-3 font-mono">{s.vlan_name}</td>
                            <td className="py-2.5 pr-3 text-right font-mono">{s.access_ports}</td>
                            <td className="py-2.5 pr-3 text-right font-mono">{s.trunk_ports}</td>
                            <td className="py-2.5 text-right font-mono font-semibold">{s.mac_count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Panel>
              ) : (
                <div className={`${CARD} p-8 text-center text-xs text-slate-400`}>{vlanError || (vlanData ? 'Nenhuma VLAN coletada ainda.' : 'Carregando…')}</div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 2: GLOBAL CONFIG SEARCH */}
      {subTab === 'search' && (
        <div className="space-y-4">
          <Panel
            title="Busca global em configurações (todos os switches)"
            hint="Pesquise servidores NTP, VLANs, ACLs, comunidades SNMP, políticas de BPDU Guard ou qualquer diretiva em toda a frota."
          >
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runConfigSearch();
              }}
              className="flex flex-wrap gap-2"
            >
              <input
                required
                minLength={2}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Digite o termo a procurar nas configs (ex: ntp server, vlan 30, bpduguard)..."
                className="flex-1 min-w-[240px] bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-4 py-2 text-xs font-mono"
              />
              <button type="submit" disabled={searching} className={BTN.primary}>
                <FileSearch className="w-3.5 h-3.5" />
                {searching ? 'Buscando...' : 'Pesquisar'}
              </button>
            </form>
            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-400">Buscas comuns:</span>
              {QUICK_GREPS.map((term) => (
                <button
                  key={term}
                  type="button"
                  onClick={() => {
                    setSearchQuery(term);
                    runConfigSearch(term);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-700/60 hover:bg-emerald-50 dark:hover:bg-emerald-500/15 text-slate-700 dark:text-slate-200 font-mono transition"
                >
                  {term}
                </button>
              ))}
            </div>
          </Panel>

          {searchResults && (
            <div className="space-y-3">
              <div className="text-xs text-slate-500 dark:text-slate-400">
                <strong>{searchResults.total_matches}</strong> ocorrência(s) em <strong>{searchResults.total_switches}</strong> switch(es){searchResults.searched != null && `, de ${searchResults.searched} com configuração guardada,`} para{' '}
                <code className="font-mono bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 rounded">{searchResults.query}</code>
              </div>
              {searchResults.results.length === 0 ? (
                <div className={`${CARD} p-8 text-center text-xs text-slate-400`}>Nenhuma linha encontrada com esse termo.</div>
              ) : (
                searchResults.results.map((swMatch) => (
                  <div key={swMatch.switch_id} className={`${CARD} overflow-hidden`}>
                    <div className="px-4 py-2.5 bg-slate-50 dark:bg-slate-900/50 border-b border-slate-100 dark:border-slate-700/60 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <Server className="w-3.5 h-3.5 text-emerald-600" />
                        <span className="font-bold text-slate-900 dark:text-slate-50">{swMatch.switch_name}</span>
                        <span className="font-mono text-slate-500">{swMatch.switch_ip}</span>
                        <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 text-[10px] font-semibold">
                          {swMatch.count} linha(s)
                        </span>
                      </div>
                      {onOpenSwitch && (
                        <button
                          type="button"
                          onClick={() => onOpenSwitch(swMatch.switch_id, 'config')}
                          className="text-emerald-700 dark:text-emerald-400 font-semibold hover:underline inline-flex items-center gap-1"
                        >
                          Abrir config <ExternalLink className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                    <div className="bg-slate-950 text-slate-200 font-mono text-[11px] divide-y divide-slate-800/70 max-h-56 overflow-y-auto">
                      {swMatch.hits.map((h) => (
                        <div key={`${swMatch.switch_id}-${h.line_number}`} className="px-3.5 py-1.5 flex gap-3">
                          <span className="text-slate-500 select-none w-8 text-right shrink-0">{h.line_number}</span>
                          <span className="whitespace-pre-wrap break-all">
                            <Highlight text={h.text} term={searchResults.query} />
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      )}

      {/* SUBTAB 3: COMPARE TWO SWITCHES */}
      {subTab === 'compare' && (
        <div className="space-y-4">
          <Panel
            title="Comparar configuração entre dois switches"
            hint="Ideal para auditar padronização entre switches da mesma camada."
          >
            <div className="flex flex-wrap items-center gap-2.5">
              <select
                value={leftId}
                onChange={(e) => setLeftId(e.target.value)}
                className="bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-semibold"
              >
                {switches.map((s) => (
                  <option key={s.id} value={s.id}>
                    Base: {s.name}{s.site_name && ` (${s.site_name})`}
                  </option>
                ))}
              </select>
              <span className="text-xs text-slate-400 font-semibold">vs</span>
              <select
                value={rightId}
                onChange={(e) => setRightId(e.target.value)}
                className="bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-semibold"
              >
                {switches.map((s) => (
                  <option key={s.id} value={s.id}>
                    Comparado: {s.name}{s.site_name && ` (${s.site_name})`}
                  </option>
                ))}
              </select>
              <button type="button" onClick={() => runCompare()} disabled={comparing} className={BTN.primary}>
                <FileDiff className="w-3.5 h-3.5" />
                {comparing ? 'Comparando...' : 'Comparar'}
              </button>
              <label className="ml-auto inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
                <input type="checkbox" checked={onlyDiff} onChange={(e) => setOnlyDiff(e.target.checked)} className="w-4 h-4 accent-emerald-600" />
                Mostrar somente diferenças
              </label>
            </div>
          </Panel>

          {compareData && (
            <div className="rounded-2xl border border-slate-800 bg-slate-950 overflow-hidden">
              <div className="px-4 py-2.5 bg-slate-900 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-slate-300">
                <span>
                  <span className="text-rose-400">− {compareData.left.name}</span> ({compareData.left.date || '-'}) →{' '}
                  <span className="text-emerald-400">+ {compareData.right.name}</span> ({compareData.right.date || '-'})
                </span>
                <span>
                  <span className="text-emerald-400">+{compareData.added}</span> /{' '}
                  <span className="text-rose-400">−{compareData.removed}</span> linhas
                </span>
              </div>
              <div className="max-h-[460px] overflow-y-auto text-[11px] font-mono leading-relaxed">
                {visibleDiffLines.map((l, idx) => (
                  <div
                    key={idx}
                    className={`px-4 py-0.5 whitespace-pre-wrap ${
                      l.op === 'add'
                        ? 'bg-emerald-900/35 text-emerald-300'
                        : l.op === 'del'
                        ? 'bg-rose-900/35 text-rose-300'
                        : 'text-slate-500'
                    }`}
                  >
                    <span className="select-none mr-2 opacity-60">{l.op === 'add' ? '+' : l.op === 'del' ? '-' : ' '}</span>
                    {l.text}
                  </div>
                ))}
                {visibleDiffLines.length === 0 && (
                  <div className="p-6 text-center text-slate-400">As duas configurações são idênticas.</div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
