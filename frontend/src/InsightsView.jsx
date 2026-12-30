import React, { useEffect, useState } from 'react';
import { Download, TrendingUp } from 'lucide-react';
import { ChartHint, KpiCard, Legend, TimeSeries, formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const PERIODS = [
  { value: 6, label: '6h' },
  { value: 12, label: '12h' },
  { value: 24, label: '24h' },
  { value: 168, label: '7 dias' },
  { value: 720, label: '30 dias' },
];

const LATENCY = [
  { key: 'latency_ms', label: 'Média', color: 'var(--viz-1)' },
  { key: 'latency_max_ms', label: 'Pico', color: 'var(--viz-2)' },
];
const CPU = [
  { key: 'cpu_pct', label: 'Média', color: 'var(--viz-1)' },
  { key: 'cpu_max_pct', label: 'Pico', color: 'var(--viz-2)' },
];

const COLUMNS = [
  { key: 'name', label: 'Switch' },
  { key: 'availability_pct', label: 'Disponibilidade', unit: '%', digits: 2 },
  { key: 'latency_ms', label: 'Latência média', unit: ' ms' },
  { key: 'latency_p95_ms', label: 'Latência P95', unit: ' ms' },
  { key: 'packet_loss_pct', label: 'Perda', unit: '%', digits: 2 },
  { key: 'cpu_pct', label: 'CPU', unit: '%' },
];

function exportCsv(series, name) {
  const keys = Object.keys(series[0]).filter((k) => k !== 't');
  const lines = [
    ['horario', ...keys].join(';'),
    ...series.map((r) => [new Date(r.t * 1000).toLocaleString('sv-SE'), ...keys.map((k) => (r[k] == null ? '' : String(r[k]).replace('.', ',')))].join(';')),
  ];
  const url = URL.createObjectURL(new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `insights-${name}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

export default function InsightsView({ authFetch, switches, switchId, onSwitchId }) {
  const [hours, setHours] = useState(168);
  const [data, setData] = useState(null);
  const [overview, setOverview] = useState(null);
  const [sort, setSort] = useState({ key: 'latency_ms', desc: true });

  useEffect(() => {
    let active = true;
    const load = async () => {
      const [metrics, env] = await Promise.all([
        authFetch(`/api/switches/insights?hours=${hours}${switchId ? `&switch_id=${switchId}` : ''}`),
        authFetch(`/api/insights/overview?hours=${hours}`),
      ]);
      if (!active) return;
      if (metrics.ok) setData(await metrics.json());
      if (env.ok) setOverview(await env.json());
    };
    load();
    const timer = setInterval(load, 60000);
    return () => {
      active = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hours, switchId]);

  const selected = overview?.switches.find((s) => String(s.id) === String(switchId));
  const summary = selected || overview?.current;
  const rows = [...(overview?.switches || [])].sort((a, b) => {
    const [x, y] = [a[sort.key], b[sort.key]];
    if (x == null || y == null) return (x == null) - (y == null);
    const order = typeof x === 'string' ? x.localeCompare(y) : x - y;
    return sort.desc ? -order : order;
  });

  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={TrendingUp} title="Desempenho" subtitle={selected ? `${selected.name}, ${selected.ip_address}` : 'Latência, disponibilidade, perda e CPU de todos os switches'}>
        <select
          value={switchId}
          onChange={(e) => onSwitchId(e.target.value)}
          className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-semibold"
        >
          <option value="">Todos os switches</option>
          {switches.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <Segmented options={PERIODS} value={hours} onChange={setHours} />
        <button onClick={() => exportCsv(data.series, selected?.name || 'todos')} disabled={!data} className={BTN.ghost}>
          <Download className="w-3.5 h-3.5" /> CSV
        </button>
      </PageHeader>

      {!data || !summary ? (
        <div className={`${CARD} h-56 animate-pulse`} />
      ) : (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
            {[
              ['Disponibilidade', 'availability_pct', '%', 2, 'var(--viz-good)'],
              ['Latência média', 'latency_ms', 'ms', 1, 'var(--viz-1)'],
              ['Perda de pacotes', 'packet_loss_pct', '%', 2, 'var(--viz-critical)'],
              ['CPU média', 'cpu_pct', '%', 1, 'var(--viz-2)'],
            ].map(([label, key, unit, digits, color]) => (
              <KpiCard key={key} label={label} value={formatNumber(summary[key], digits)} unit={unit} color={color} values={data.series.map((p) => p[key])} />
            ))}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
            <Panel title="Latência" glow="var(--viz-1)" hint="Milissegundos" action={<Legend items={LATENCY} />}>
              <TimeSeries data={data.series} lines={LATENCY} bucketSeconds={data.bucket_seconds} unit=" ms" />
              <ChartHint />
            </Panel>
            <Panel title="Uso de CPU" glow="var(--viz-1)" hint="Percentual" action={data.has_cpu_support && <Legend items={CPU} />}>
              {data.has_cpu_support ? (
                <TimeSeries data={data.series} lines={CPU} bucketSeconds={data.bucket_seconds} unit="%" domain={[0, 100]} />
              ) : (
                <div className="h-[220px] flex items-center justify-center text-center text-xs text-slate-500 dark:text-slate-400 px-8">
                  A coleta de CPU ainda não é suportada para este fabricante.
                </div>
              )}
            </Panel>
            <Panel title="Disponibilidade" glow="var(--viz-good)" hint="Percentual do tempo respondendo a ping ou à porta de gerência">
              <TimeSeries
                data={data.series}
                lines={[{ key: 'availability_pct', label: 'Disponível', color: 'var(--viz-good)' }]}
                bucketSeconds={data.bucket_seconds}
                unit="%"
                domain={[0, 100]}
              />
            </Panel>
            <Panel title="Perda de pacotes" glow="var(--viz-critical)" hint="Percentual, sem contar switches que apenas bloqueiam ping">
              <TimeSeries data={data.series} lines={[{ key: 'packet_loss_pct', label: 'Perda', color: 'var(--viz-critical)' }]} bucketSeconds={data.bucket_seconds} unit="%" />
            </Panel>
          </div>

          <Panel title="Comparativo entre switches" hint="Clique em uma coluna para ordenar ou em um switch para ver só ele">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-700">
                    {COLUMNS.map((c, i) => (
                      <th key={c.key} className={`pb-2 font-medium ${i ? 'text-right' : 'text-left'}`}>
                        <button
                          onClick={() => setSort({ key: c.key, desc: sort.key === c.key ? !sort.desc : i > 0 })}
                          className={sort.key === c.key ? 'text-slate-900 dark:text-slate-50 font-semibold' : 'text-slate-500 dark:text-slate-400'}
                        >
                          {c.label}
                          {sort.key === c.key && (sort.desc ? ' ↓' : ' ↑')}
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {rows.map((s) => (
                    <tr key={s.id} onClick={() => onSwitchId(String(s.id))} className={`cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-700/30 ${s === selected ? 'bg-emerald-50 dark:bg-emerald-500/10' : ''}`}>
                      {COLUMNS.map((c, i) => (
                        <td key={c.key} className={`py-2.5 ${i ? 'text-right text-slate-700 dark:text-slate-200' : 'font-semibold text-slate-900 dark:text-slate-50'}`}>
                          {i === 0 ? s.name : s[c.key] == null ? '–' : `${formatNumber(s[c.key], c.digits ?? 1)}${c.unit}`}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
