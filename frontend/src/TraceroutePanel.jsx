import React, { useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, Copy, Play, Route } from 'lucide-react';
import { BTN, Panel, Segmented } from './ui';

const MUTED = 'text-slate-500 dark:text-slate-400';
const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const MODES = [
  { value: 'mtr', label: 'MTR (estatísticas)' },
  { value: 'traceroute', label: 'Traceroute' },
];
const PRESETS = [
  { label: 'Filial Norte (VPN)', host: '192.0.2.202' },
  { label: 'Servidor ERP', host: '192.0.2.203' },
  { label: 'Internet (1.1.1.1)', host: '1.1.1.1' },
  { label: 'SW-CLIN-ACC-02', host: '192.0.2.22' },
];

export default function TraceroutePanel({ request, allowed }) {
  const [host, setHost] = useState('192.0.2.202');
  const [mode, setMode] = useState('mtr');
  const [count, setCount] = useState(5);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  const run = async (target = host, selectedMode = mode) => {
    if (!target.trim()) return;
    setBusy(true);
    setError('');
    try {
      const res = await request('/traceroute', {
        method: 'POST',
        body: { host: target.trim(), mode: selectedMode, count: Number(count) || 5, max_hops: 15 },
      });
      setData(res);
    } catch (err) {
      setError(err.message);
      setData(null);
    } finally {
      setBusy(false);
    }
  };

  const copyReport = async () => {
    if (!data) return;
    const header = `${data.mode.toUpperCase()} para ${data.target} (${data.sent} pacotes/salto)\nSalto\tHost/IP\tPerda%\tMédia\tMelhor\tPior\tJitter`;
    const rows = data.hops.map(
      (h) => `${h.hop}\t${h.name} (${h.ip})\t${h.loss_pct}%\t${h.avg_ms ?? '*'}ms\t${h.best_ms ?? '*'}ms\t${h.worst_ms ?? '*'}ms\t${h.jitter_ms ?? '*'}ms`
    );
    try {
      await navigator.clipboard.writeText([header, ...rows, '', `Diagnóstico: ${data.diagnosis}`].join('\n'));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  const maxAvg = data ? Math.max(10, ...data.hops.map((h) => h.avg_ms || 0)) : 10;

  return (
    <div className="space-y-4">
      <Panel
        title="Traceroute / MTR (caminho salto a salto)"
        hint="Isole exatamente em qual roteador, firewall, túnel VPN ou operadora começam a perda de pacotes e a latência."
        action={<Segmented options={MODES} value={mode} onChange={setMode} />}
      >
        {!allowed ? (
          <p className={`text-xs ${MUTED}`}>Testes sob demanda estão desabilitados para analistas nas permissões abaixo.</p>
        ) : (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                run();
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                required
                value={host}
                onChange={(e) => setHost(e.target.value)}
                placeholder="IP ou domínio (ex: 192.0.2.202)"
                spellCheck={false}
                className={`${INPUT} w-64 font-mono`}
              />
              {mode === 'mtr' && (
                <label className="inline-flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300">
                  <span>Pacotes/salto:</span>
                  <input
                    type="number"
                    min="1"
                    max="20"
                    value={count}
                    onChange={(e) => setCount(e.target.value)}
                    className={`${INPUT} w-16 font-mono text-center`}
                  />
                </label>
              )}
              <button type="submit" disabled={busy} className={BTN.primary}>
                <Play className={`w-3.5 h-3.5 ${busy ? 'animate-pulse' : ''}`} />
                {busy ? 'Rastreando...' : mode === 'mtr' ? 'Executar MTR' : 'Executar Traceroute'}
              </button>
            </form>

            <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className={MUTED}>Destinos rápidos:</span>
              {PRESETS.map((p) => (
                <button
                  key={p.host}
                  type="button"
                  onClick={() => {
                    setHost(p.host);
                    run(p.host, mode);
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-700/60 hover:bg-emerald-50 dark:hover:bg-emerald-500/15 text-slate-700 dark:text-slate-200 transition"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </>
        )}
        {error && <p role="alert" className="mt-3 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      </Panel>

      {data && (
        <Panel
          title={`Resultado para ${data.target}`}
          hint={`${data.hops.length} saltos • ${data.sent} pacotes por salto`}
          action={
            <button type="button" onClick={copyReport} className={BTN.ghost}>
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? 'Copiado' : 'Copiar relatório'}
            </button>
          }
        >
          <div
            className={`mb-4 rounded-xl border p-3.5 text-xs flex items-start gap-2.5 ${
              data.bottleneck_hop
                ? 'border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 text-amber-900 dark:text-amber-200'
                : 'border-emerald-200 dark:border-emerald-500/30 bg-emerald-50/70 dark:bg-emerald-500/10 text-emerald-900 dark:text-emerald-200'
            }`}
          >
            {data.bottleneck_hop ? (
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
            ) : (
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5 text-emerald-600" />
            )}
            <div>
              <div className="font-semibold flex items-center gap-1.5">
                <Route className="w-3.5 h-3.5" />
                {data.bottleneck_hop ? `Gargalo identificado a partir do Salto ${data.bottleneck_hop}` : 'Rota saudável'}
              </div>
              <p className="mt-0.5 leading-relaxed">{data.diagnosis}</p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead className="text-[10px] uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700">
                <tr>
                  <th className="py-2 pr-3 font-semibold">#</th>
                  <th className="py-2 pr-3 font-semibold">Host / IP</th>
                  <th className="py-2 pr-3 font-semibold">Rede / ASN</th>
                  <th className="py-2 pr-3 font-semibold text-right">Perda</th>
                  <th className="py-2 pr-3 font-semibold text-right">Último</th>
                  <th className="py-2 pr-3 font-semibold text-right">Média</th>
                  <th className="py-2 pr-3 font-semibold text-right">Melhor / Pior</th>
                  <th className="py-2 pr-3 font-semibold text-right">Jitter</th>
                  <th className="py-2 font-semibold w-28">Latência</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                {data.hops.map((h) => {
                  const isBad = h.hop === data.bottleneck_hop || h.loss_pct >= 5;
                  const pct = h.avg_ms != null ? Math.min(100, Math.max(4, Math.round((h.avg_ms / maxAvg) * 100))) : 0;
                  return (
                    <tr key={h.hop} className={isBad ? 'bg-amber-50/70 dark:bg-amber-500/10' : ''}>
                      <td className="py-2.5 pr-3 font-mono font-bold text-slate-500">{h.hop}</td>
                      <td className="py-2.5 pr-3">
                        <div className="font-mono font-semibold text-slate-900 dark:text-slate-50">{h.ip}</div>
                        {h.name !== h.ip && <div className="text-[11px] text-slate-500 dark:text-slate-400">{h.name}</div>}
                      </td>
                      <td className="py-2.5 pr-3 text-slate-600 dark:text-slate-300">{h.asn}</td>
                      <td
                        className={`py-2.5 pr-3 text-right font-mono font-semibold ${
                          h.loss_pct >= 5
                            ? 'text-rose-600 dark:text-rose-400'
                            : h.loss_pct > 0
                            ? 'text-amber-600 dark:text-amber-300'
                            : 'text-emerald-600 dark:text-emerald-400'
                        }`}
                      >
                        {h.loss_pct}%
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono">{h.last_ms != null ? `${h.last_ms} ms` : '*'}</td>
                      <td className="py-2.5 pr-3 text-right font-mono font-semibold">{h.avg_ms != null ? `${h.avg_ms} ms` : '*'}</td>
                      <td className="py-2.5 pr-3 text-right font-mono text-slate-500">
                        {h.best_ms != null ? `${h.best_ms} / ${h.worst_ms}` : '*'}
                      </td>
                      <td className="py-2.5 pr-3 text-right font-mono">{h.jitter_ms != null ? `${h.jitter_ms} ms` : '-'}</td>
                      <td className="py-2.5">
                        <div className="h-2 rounded-full bg-slate-100 dark:bg-slate-700 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${isBad ? 'bg-amber-500' : 'bg-emerald-500'}`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}
