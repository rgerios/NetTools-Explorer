import React, { useEffect, useState } from 'react';
import { ArrowDownRight, ArrowUpRight, Radar, Search, X } from 'lucide-react';
import { Legend, StackedBars, formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const PERIODS = [
  { value: 1, label: '1h' },
  { value: 6, label: '6h' },
  { value: 24, label: '24h' },
  { value: 168, label: '7 dias' },
];
const SERIES_COLORS = ['var(--viz-1)', 'var(--viz-2)', 'var(--viz-3)', 'var(--viz-4)', 'var(--viz-5)'];

export function formatBytes(value) {
  if (value == null) return '–';
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
  let v = value;
  let i = 0;
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000;
    i += 1;
  }
  return `${formatNumber(v, v < 10 && i ? 1 : 0)} ${units[i]}`;
}

const formatMbps = (v) => `${formatNumber(v, v < 10 ? 2 : 1)} Mbit/s`;
const when = (value) => new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

function IpButton({ ip, onSelect }) {
  return (
    <button onClick={() => onSelect(ip)} className="font-mono font-semibold text-slate-900 dark:text-slate-50 hover:text-emerald-600 dark:hover:text-emerald-400 hover:underline">
      {ip}
    </button>
  );
}

function Place({ location }) {
  if (!location) return <span className="text-slate-400">fora da rede coletada</span>;
  return (
    <span className="text-slate-500 dark:text-slate-400">
      {location.switch_name} {location.port}
      {(location.device || location.description) && `, ${location.device || location.description}`}
    </span>
  );
}

function HostTable({ rows, peerLabel, onSelect }) {
  const max = Math.max(1, ...rows.map((r) => r.bytes));
  return (
    <ul className="space-y-3">
      {rows.map((r) => (
        <li key={r.ip} className="text-xs">
          <div className="flex justify-between gap-3">
            <IpButton ip={r.ip} onSelect={onSelect} />
            <span className="tabular-nums font-semibold text-slate-900 dark:text-slate-50">{formatBytes(r.bytes)}</span>
          </div>
          <div className="h-1.5 my-1.5 rounded-r-full overflow-hidden" style={{ background: 'var(--viz-empty)' }}>
            <div className="h-full rounded-r-full" style={{ width: `${(100 * r.bytes) / max}%`, background: 'var(--viz-1)' }} />
          </div>
          <div className="flex justify-between gap-3 text-[11px]">
            <span className="truncate"><Place location={r.location} /></span>
            <span className="shrink-0 text-slate-400">{r.peers} {peerLabel}</span>
          </div>
        </li>
      ))}
      {rows.length === 0 && <li className="text-xs text-slate-400 py-6 text-center">Sem tráfego no período.</li>}
    </ul>
  );
}

function SetupGuide({ collectorHint }) {
  return (
    <section className={`${CARD} p-6 space-y-4`}>
      <div className="flex items-start gap-3">
        <Radar className="w-5 h-5 text-emerald-500 shrink-0 mt-0.5" />
        <div>
          <h3 className="text-sm font-semibold">Nenhum flow recebido ainda</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-3xl">
            Configure o sFlow nos switches apontando para {collectorHint}, porta UDP 6343. Ative só nas portas de acesso, não nos uplinks:
            assim cada pacote é amostrado uma vez, na entrada da rede, e o tráfego não é contado em dobro.
          </p>
        </div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {[
          [
            'Dell OS10',
            `sflow enable
sflow collector <IP_DO_SERVIDOR> 6343
sflow sample-rate 4096
interface range ethernet 1/1/1-1/1/48
 sflow enable`,
          ],
          [
            'Dell OS6 (N-Series)',
            `sflow 1 destination owner nettools timeout 2147483647
sflow 1 destination <IP_DO_SERVIDOR> 6343
interface range gigabitethernet 1/0/1-48
 sflow 1 sampling 4096
 sflow 1 polling 30`,
          ],
        ].map(([title, code]) => (
          <div key={title}>
            <div className="text-xs font-semibold mb-1.5">{title}</div>
            <pre className="text-[11px] leading-relaxed font-mono p-3 rounded-xl bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 overflow-x-auto">{code}</pre>
          </div>
        ))}
      </div>
      <p className="text-[11px] text-slate-500 dark:text-slate-400">
        Confira a sintaxe na documentação da sua versão: os comandos variam entre versões de firmware. Com o switch na VRF de gerência, o OS10 pode precisar
        de <span className="font-mono">vrf management</span> no comando do coletor.
      </p>
    </section>
  );
}

export default function FlowsView({ authFetch, switches, ip, onIp }) {
  const [hours, setHours] = useState(24);
  const [switchId, setSwitchId] = useState('');
  const [query, setQuery] = useState(ip || '');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => setQuery(ip || ''), [ip]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      const params = new URLSearchParams({ hours });
      if (switchId) params.set('switch_id', switchId);
      if (ip) params.set('ip', ip);
      const res = await authFetch(`/api/flows/overview?${params}`);
      if (!active) return;
      if (res.ok) {
        setData(await res.json());
        setError('');
      } else {
        setError((await res.json().catch(() => ({}))).detail || 'Não foi possível carregar o tráfego.');
      }
    };
    load();
    const timer = setInterval(load, 60000);
    return () => {
      active = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hours, switchId, ip]);

  const series = (data?.timeline_series || []).map((s, i) => ({ ...s, color: SERIES_COLORS[i] }));
  if (data?.timeline.some((t) => t.other > 0)) series.push({ key: 'other', label: 'Outros', color: 'var(--viz-neutral)' });
  const totals = data?.totals;
  const change = totals?.previous_bytes ? (100 * (totals.bytes - totals.previous_bytes)) / totals.previous_bytes : null;
  const maxService = Math.max(1, ...(data?.services || []).map((s) => s.bytes));
  const maxVlan = Math.max(1, ...(data?.vlans || []).map((v) => v.bytes));

  return (
    <div className="space-y-5 animate-view">
      <PageHeader title="Tráfego" subtitle="Quem fala com quem, por qual serviço, a partir do sFlow dos switches">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onIp(query.trim());
          }}
          className="relative"
        >
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filtrar por IP"
            aria-label="Filtrar por IP"
            className="w-44 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl pl-8 pr-3 py-2 text-xs font-mono"
          />
        </form>
        <select
          value={switchId}
          onChange={(e) => setSwitchId(e.target.value)}
          aria-label="Switch exportador"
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
      </PageHeader>

      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}

      {ip && (
        <div className={`${CARD} px-5 py-3 flex flex-wrap items-center gap-3 text-xs`}>
          <span className="text-slate-500 dark:text-slate-400">Mostrando só o tráfego de</span>
          <span className="font-mono font-semibold">{ip}</span>
          {data && <Place location={data.location} />}
          <button onClick={() => onIp('')} className={`${BTN.ghost} ml-auto !py-1`}>
            <X className="w-3.5 h-3.5" /> Limpar filtro
          </button>
        </div>
      )}

      {!data ? (
        <div className={`${CARD} h-56 animate-pulse`} />
      ) : data.exporters.length === 0 && !ip && !switchId ? (
        <SetupGuide collectorHint="o IP deste servidor" />
      ) : (
        <>
          <section className={`${CARD} grid grid-cols-2 md:grid-cols-4 gap-6 p-5`}>
            <div>
              <div className="text-xs text-slate-500 dark:text-slate-400">Tráfego estimado</div>
              <div className="mt-1 text-2xl font-bold tracking-tight">{formatBytes(totals.bytes)}</div>
              {change != null && Math.abs(change) >= 1 && (
                <div className={`mt-1 inline-flex items-center gap-0.5 text-[11px] font-medium ${change > 0 ? 'text-amber-600 dark:text-amber-400' : 'text-slate-500'}`}>
                  {change > 0 ? <ArrowUpRight className="w-3 h-3" /> : <ArrowDownRight className="w-3 h-3" />}
                  {formatNumber(Math.abs(change), 0)}% vs. período anterior
                </div>
              )}
            </div>
            <div>
              <div className="text-xs text-slate-500 dark:text-slate-400">Pacotes estimados</div>
              <div className="mt-1 text-2xl font-bold tracking-tight">{formatNumber(totals.packets, 0)}</div>
            </div>
            <div>
              <div className="text-xs text-slate-500 dark:text-slate-400">Hosts de origem</div>
              <div className="mt-1 text-2xl font-bold tracking-tight">{formatNumber(totals.hosts, 0)}</div>
            </div>
            <div>
              <div className="text-xs text-slate-500 dark:text-slate-400">Amostras recebidas</div>
              <div className="mt-1 text-2xl font-bold tracking-tight">{formatNumber(totals.samples, 0)}</div>
            </div>
          </section>

          {data.suspects.length > 0 && (
            <section className={`${CARD} p-4 border-amber-300 dark:border-amber-500/40`}>
              <h3 className="text-[13px] font-semibold">Comportamento de varredura nas últimas 24h</h3>
              <ul className="mt-2 space-y-1 text-xs">
                {data.suspects.map((s) => (
                  <li key={s.ip}>
                    <IpButton ip={s.ip} onSelect={onIp} />{' '}
                    <span className="text-slate-600 dark:text-slate-300">
                      {s.kind === 'ports' ? `acessou ${s.count} serviços diferentes` : `contatou ${s.count} hosts na porta ${s.port}`}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <Panel title="Vazão por serviço" hint="Média em Mbit/s em cada intervalo, estimada pela taxa de amostragem" action={<Legend items={series} />}>
            <StackedBars data={data.timeline} series={series} bucketSeconds={data.bucket_seconds} height={230} format={formatMbps} />
          </Panel>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
            <Panel title="Quem mais envia" hint="Origem do tráfego e onde está ligado">
              <HostTable rows={data.top_sources} peerLabel="destinos" onSelect={onIp} />
            </Panel>
            <Panel title="Quem mais recebe">
              <HostTable rows={data.top_destinations} peerLabel="origens" onSelect={onIp} />
            </Panel>
            <Panel title="Serviços">
              <ul className="space-y-3">
                {data.services.map((s) => (
                  <li key={s.key} className="text-xs">
                    <div className="flex justify-between gap-3">
                      <span className="font-medium text-slate-700 dark:text-slate-200 truncate">{s.label}</span>
                      <span className="tabular-nums font-semibold">{formatBytes(s.bytes)}</span>
                    </div>
                    <div className="h-1.5 mt-1.5 rounded-r-full overflow-hidden" style={{ background: 'var(--viz-empty)' }}>
                      <div className="h-full rounded-r-full" style={{ width: `${(100 * s.bytes) / maxService}%`, background: 'var(--viz-1)' }} />
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <Panel title="Maiores conversas" hint="Somando os dois sentidos" className="xl:col-span-8">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] text-xs tabular-nums">
                  <thead className="text-[11px] text-slate-500 dark:text-slate-400">
                    <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                      <th className="pb-2 font-medium">Host A</th>
                      <th className="pb-2 font-medium">Host B</th>
                      <th className="pb-2 font-medium">Serviço</th>
                      <th className="pb-2 font-medium text-right">Volume</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                    {data.conversations.map((c) => (
                      <tr key={`${c.a}-${c.b}-${c.service}`}>
                        <td className="py-2.5"><IpButton ip={c.a} onSelect={onIp} /></td>
                        <td className="py-2.5"><IpButton ip={c.b} onSelect={onIp} /></td>
                        <td className="py-2.5 text-slate-600 dark:text-slate-300">{c.service}</td>
                        <td className="py-2.5 text-right font-semibold">{formatBytes(c.bytes)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <Panel title="VLANs" className="xl:col-span-4">
              <ul className="space-y-3">
                {data.vlans.map((v) => (
                  <li key={v.vlan ?? 'none'} className="text-xs">
                    <div className="flex justify-between">
                      <span className="font-medium">{v.vlan == null ? 'Sem tag' : `VLAN ${v.vlan}`}</span>
                      <span className="tabular-nums font-semibold">{formatBytes(v.bytes)}</span>
                    </div>
                    <div className="h-1.5 mt-1.5 rounded-r-full overflow-hidden" style={{ background: 'var(--viz-empty)' }}>
                      <div className="h-full rounded-r-full" style={{ width: `${(100 * v.bytes) / maxVlan}%`, background: 'var(--viz-1)' }} />
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <Panel title="Switches enviando sFlow" hint="Exportadores vistos no período">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-xs tabular-nums">
                <thead className="text-[11px] text-slate-500 dark:text-slate-400">
                  <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                    <th className="pb-2 font-medium">Exportador</th>
                    <th className="pb-2 font-medium">Último envio</th>
                    <th className="pb-2 font-medium text-right">Amostragem</th>
                    <th className="pb-2 font-medium text-right">Volume</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {data.exporters.map((e) => (
                    <tr key={`${e.agent_ip}-${e.switch_id}`}>
                      <td className="py-2.5">
                        <span className="font-semibold">{e.switch_name || 'Não cadastrado'}</span>
                        <span className="ml-2 font-mono text-slate-500 dark:text-slate-400">{e.agent_ip}</span>
                      </td>
                      <td className="py-2.5 text-slate-600 dark:text-slate-300">{when(e.last_seen)}</td>
                      <td className="py-2.5 text-right">1:{formatNumber(e.sampling_rate, 0)}</td>
                      <td className="py-2.5 text-right font-semibold">{formatBytes(e.bytes)}</td>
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
