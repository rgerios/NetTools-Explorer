import React, { useEffect, useState } from 'react';
import { ArrowLeftRight, Radar, Search, X } from 'lucide-react';
import FlowRadar from './FlowRadar';
import { ChartHint, KpiCard, Legend, RankBars, StackedBars, formatNumber } from './charts';
import { formatBytes } from './format';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const PERIODS = [
  { value: 1, label: '1h' },
  { value: 6, label: '6h' },
  { value: 24, label: '24h' },
  { value: 168, label: '7 dias' },
  { value: 720, label: '30 dias' },
  { value: 2160, label: '90 dias' },
];
const SERIES_COLORS = ['var(--viz-1)', 'var(--viz-2)', 'var(--viz-3)', 'var(--viz-4)', 'var(--viz-5)'];

const SELECT = 'max-w-56 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-semibold';

const compact = (v) => v.toLocaleString('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
const formatMbps = (v) => `${formatNumber(v, v < 10 ? 2 : 1)} Mbit/s`;
const when = (value) => new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

/** No filter: the whole network in the last 24 hours. start and end, in epoch seconds, replace hours. */
export const FLOW_FILTER = { hours: 24, start: null, end: null, compare: 'day', switchId: '', interfaceId: '', direction: 'both', siteId: '', vlan: null, service: '', ip: '', peer: '' };
const COMPARE = { previous: 'período anterior', day: 'dia anterior', week: 'semana anterior' };
const DIRECTIONS = { in: 'entrada', out: 'saída', both: 'entrada e saída' };

function IpButton({ ip, name, onSelect }) {
  return (
    <button onClick={() => onSelect(ip)} className="text-left font-semibold text-slate-900 dark:text-slate-50 hover:text-emerald-600 dark:hover:text-emerald-400 hover:underline">
      {name ? <>{name} <span className="font-mono font-normal text-slate-500 dark:text-slate-400">{ip}</span></> : <span className="font-mono">{ip}</span>}
    </button>
  );
}

/** How much a value changed against the compared period. */
function changeText(value, previous) {
  if (!previous) return value ? 'novo' : '';
  const pct = (100 * (value - previous)) / previous;
  if (Math.abs(pct) < 1) return 'igual';
  if (pct > 999) return `${formatNumber(value / previous, 0)}x`;
  return `${pct > 0 ? '+' : '-'}${formatNumber(Math.abs(pct), 0)}%`;
}

function Chip({ children, onClear, label }) {
  return (
    <span className="inline-flex items-center gap-1.5 pl-3 pr-1.5 py-1 rounded-full bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/30 text-xs font-semibold text-emerald-900 dark:text-emerald-200">
      {children}
      <button onClick={onClear} aria-label={`Remover filtro ${label}`} className="p-0.5 rounded-full hover:bg-emerald-200/60 dark:hover:bg-emerald-500/30">
        <X className="w-3 h-3" />
      </button>
    </span>
  );
}

function Place({ location, network }) {
  if (network) {
    return (
      <span className="text-slate-500 dark:text-slate-400">
        <span className="font-semibold text-slate-700 dark:text-slate-200">{network.name}</span>
        {network.critical && ', crítico'}
        {location && `, ${location.switch_name} ${location.port}`}
      </span>
    );
  }
  if (!location) return <span className="text-slate-400">fora da rede coletada</span>;
  return (
    <span className="text-slate-500 dark:text-slate-400">
      {location.switch_name} {location.port}
      {location.description && `, ${location.description}`}
    </span>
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
            Configure o sFlow nos switches apontando para {collectorHint}, porta UDP 6343. Ative nas portas de acesso e também nos uplinks: os
            uplinks mostram quem ocupa cada link, e a aplicação conta cada pacote uma vez só nos totais.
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
sflow polling-interval 30
interface range ethernet 1/1/1-1/1/54
 sflow enable`,
          ],
          [
            'Dell OS6 (N-Series)',
            `sflow 1 destination owner nettools timeout 2147483647
sflow 1 destination <IP_DO_SERVIDOR> 6343
interface range gigabitethernet 1/0/1-48
 sflow 1 sampling 4096
 sflow 1 polling 30
interface range tengigabitethernet 1/0/1-4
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

export default function FlowsView({ authFetch, switches, sites, filter, onFilter }) {
  const [query, setQuery] = useState(filter.ip);
  const [links, setLinks] = useState([]);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const { hours, start, end, compare, switchId, interfaceId, direction, siteId, vlan, service, ip, peer } = filter;
  const set = (patch) => onFilter({ ...filter, ...patch });

  useEffect(() => setQuery(ip), [ip]);
  useEffect(() => {
    authFetch('/api/flows/links').then(async (res) => res.ok && setLinks(await res.json()));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let active = true;
    const load = async () => {
      const params = new URLSearchParams({ compare });
      if (start) {
        params.set('start', new Date(start * 1000).toISOString());
        params.set('end', new Date(end * 1000).toISOString());
      } else params.set('hours', hours);
      if (interfaceId) {
        params.set('interface_id', interfaceId);
        params.set('direction', direction);
      } else if (switchId) params.set('switch_id', switchId);
      Object.entries({ site_id: siteId, service, ip, peer }).forEach(([k, v]) => v && params.set(k, v));
      if (vlan != null) params.set('vlan', vlan);
      const res = await authFetch(`/api/flows/overview?${params}`);
      if (!active) return;
      if (res.ok) {
        const body = await res.json();
        if (!active) return;
        setData(body);
        setError('');
      } else {
        const { detail } = await res.json().catch(() => ({}));
        setData(null); // numbers of another filter would mislead
        setError(typeof detail === 'string' ? detail : 'Não foi possível carregar o tráfego.');
      }
    };
    load();
    const timer = setInterval(load, 60000);
    return () => {
      active = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const pickIp = (value) => set({ ip: value, peer: '' });
  const pickService = (key) => set({ service: key });
  const series = (data?.timeline_series || []).map((s, i) => ({ ...s, color: SERIES_COLORS[i] }));
  if (data?.timeline.some((t) => t.other > 0)) series.push({ key: 'other', label: 'Outros', color: 'var(--viz-neutral)' });
  const totals = data?.totals;
  const against = data && COMPARE[data.compare.mode];
  const comparable = data?.compare.complete;
  const delta = (row) => (comparable ? changeText(row.bytes ?? row.sent + row.received, row.previous) : '');
  const throughput = (data?.timeline || []).map((t) => series.reduce((sum, s) => sum + t[s.key], 0));
  const filtered = Boolean(switchId || interfaceId || siteId || service || ip || start || vlan != null);
  const link = links.find((l) => l.id === Number(interfaceId));
  const span = start ? (end - start) / 3600 : hours;
  const shownLinks = links.filter((l) => !switchId || l.switch_id === Number(switchId));
  const hostBars = (rows, peerLabel) =>
    rows.map((r) => ({
      key: r.ip,
      label: r.name ? <>{r.name} <span className="font-mono font-normal text-slate-500 dark:text-slate-400">{r.ip}</span></> : <span className="font-mono">{r.ip}</span>,
      value: r.bytes,
      text: formatBytes(r.bytes),
      note: <Place location={r.location} network={r.network?.host ? null : r.network} />,
      aside: [`${r.peers} ${peerLabel}`, delta(r)].filter(Boolean).join(', '),
    }));

  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={ArrowLeftRight} title="Tráfego" subtitle="Quem está usando a rede, estimado a partir do sFlow dos switches">
        <Segmented options={PERIODS} value={start ? null : hours} onChange={(h) => set({ hours: h, start: null, end: null })} />
      </PageHeader>

      <div className={`${CARD} px-4 py-3 flex flex-wrap items-center gap-2`}>
        <select
          value={switchId}
          onChange={(e) => set({ switchId: e.target.value, interfaceId: '' })}
          aria-label="Switch"
          className={SELECT}
        >
          <option value="">Todos os switches</option>
          {switches.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <select value={interfaceId} onChange={(e) => set({ interfaceId: e.target.value })} aria-label="Link" className={SELECT}>
          <option value="">Todos os links</option>
          {[...new Set(shownLinks.map((l) => l.switch_name))].map((name) => (
            <optgroup key={name} label={name}>
              {shownLinks.filter((l) => l.switch_name === name).map((l) => (
                <option key={l.id} value={l.id}>{l.name}{l.uplink ? ' (uplink)' : ''}</option>
              ))}
            </optgroup>
          ))}
        </select>
        {interfaceId && (
          <Segmented options={[{ value: 'both', label: 'Ambos' }, { value: 'in', label: 'Entrada' }, { value: 'out', label: 'Saída' }]} value={direction} onChange={(d) => set({ direction: d })} />
        )}
        <select value={siteId} onChange={(e) => set({ siteId: e.target.value })} aria-label="Localidade" className={SELECT}>
          <option value="">Todas as localidades</option>
          {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            pickIp(query.trim());
          }}
          className="relative"
        >
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filtrar por IP" aria-label="Filtrar por IP" className={`${SELECT} w-40 !pl-8 font-mono`} />
        </form>
        <label className="ml-auto flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
          Comparar com
          <select value={data?.compare.mode && !error ? data.compare.mode : compare} onChange={(e) => set({ compare: e.target.value })} className={SELECT}>
            <option value="day" disabled={span > 24}>Dia anterior</option>
            <option value="week" disabled={span > 168}>Semana anterior</option>
            <option value="previous">Período anterior</option>
          </select>
        </label>
      </div>

      {filtered && (
        <div className="flex flex-wrap items-center gap-2" aria-label="Filtros ativos">
          {start && <Chip label="período" onClear={() => set({ start: null, end: null })}>{when(new Date(start * 1000).toISOString().slice(0, -1))} a {when(new Date(end * 1000).toISOString().slice(0, -1))}</Chip>}
          {interfaceId && <Chip label="link" onClear={() => set({ interfaceId: '' })}>{link ? `${link.name} de ${link.switch_name}` : 'Link'}, {DIRECTIONS[direction]}</Chip>}
          {!interfaceId && switchId && <Chip label="switch" onClear={() => set({ switchId: '' })}>{switches.find((s) => s.id === Number(switchId))?.name}</Chip>}
          {siteId && <Chip label="localidade" onClear={() => set({ siteId: '' })}>{sites.find((s) => s.id === Number(siteId))?.name}</Chip>}
          {vlan != null && <Chip label="VLAN" onClear={() => set({ vlan: null })}>{vlan ? `VLAN ${vlan}` : 'Sem tag'}</Chip>}
          {service && <Chip label="aplicação" onClear={() => set({ service: '' })}>{data?.service_label || service}</Chip>}
          {ip && (
            <Chip label="host" onClear={() => set({ ip: '', peer: '' })}>
              {data?.ip_name && !peer ? `${data.ip_name} ` : ''}{ip}{peer && ` com ${peer}`}
            </Chip>
          )}
          {ip && !peer && data && <span className="text-xs"><Place location={data.location} network={data.network} /></span>}
          <button onClick={() => onFilter({ ...FLOW_FILTER, compare })} className={`${BTN.ghost} !py-1`}>Limpar tudo</button>
        </div>
      )}

      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {data?.aggregated && (
        <p className="text-xs text-slate-500 dark:text-slate-400">Neste período os dados são resumidos: só as maiores conversas aparecem com nome, e as demais entram somadas nos totais.</p>
      )}
      {data && !comparable && (
        <p className="text-xs text-slate-500 dark:text-slate-400">Ainda não há coleta suficiente para comparar com {data.compare.mode === 'week' ? 'a' : 'o'} {against}.</p>
      )}

      {!data ? (
        !error && <div className={`${CARD} h-56 animate-pulse`} />
      ) : data.exporters.length === 0 && !filtered ? (
        <SetupGuide collectorHint="o IP deste servidor" />
      ) : (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
            <KpiCard
              label="Tráfego estimado"
              value={formatBytes(totals.bytes)}
              color="var(--viz-1)"
              values={throughput}
              sub={
                comparable && (
                  <span className="font-medium">
                    {totals.previous_bytes ? `${changeText(totals.bytes, totals.previous_bytes)} vs. ${against}` : `Sem tráfego ${data.compare.mode === 'week' ? 'na' : 'no'} ${against}`}
                  </span>
                )
              }
            />
            {data.link ? (
              <StatPill
                label="Medido no link"
                value={data.link.measured_bytes == null ? '–' : formatBytes(data.link.measured_bytes)}
                glow="var(--viz-3)"
                note={data.link.measured_bytes == null ? 'Sem contadores neste período' : 'Volume total do link pelos contadores, sem estimativa'}
              />
            ) : (
              <StatPill label="Pacotes estimados" value={compact(totals.packets)} glow="var(--viz-3)" note={totals.packets > 0 && `Média de ${formatNumber(totals.bytes / totals.packets, 0)} bytes por pacote`} />
            )}
            <StatPill label="Hosts de origem" value={formatNumber(totals.hosts, 0)} glow="var(--viz-4)" note={`${data.exporters.length} ${data.exporters.length === 1 ? 'switch enviando' : 'switches enviando'} sFlow`} />
            <StatPill label="Amostras recebidas" value={compact(totals.samples)} glow="var(--viz-5)" note={totals.samples > 0 && `Cada amostra representa cerca de ${formatNumber(totals.packets / totals.samples, 0)} pacotes`} />
          </div>

          {data.suspects.length > 0 && !filtered && (
            <section className={`${CARD} p-4 border-amber-300 dark:border-amber-500/40`} style={{ '--glow': 'var(--viz-warning)' }}>
              <h3 className="text-[13px] font-semibold">Comportamento de varredura nas últimas 24h</h3>
              <ul className="mt-2 space-y-1 text-xs">
                {data.suspects.map((s) => (
                  <li key={s.ip}>
                    <IpButton ip={s.ip} onSelect={pickIp} />{' '}
                    <span className="text-slate-600 dark:text-slate-300">
                      {s.kind === 'ports' ? `acessou ${s.count} serviços diferentes` : `contatou ${s.count} hosts na porta ${s.port}`}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <Panel
            title="Vazão por aplicação"
            hint="Média em Mbit/s em cada intervalo, estimada pela taxa de amostragem"
            action={<Legend items={[...series, ...(comparable ? [{ label: `Total ${data.compare.mode === 'week' ? 'na' : 'no'} ${against}`, color: 'var(--viz-reference)' }] : [])]} />}
          >
            <StackedBars
              data={data.timeline}
              series={series}
              line={comparable ? { key: 'reference', label: `Total ${data.compare.mode === 'week' ? 'na' : 'no'} ${against}` } : null}
              bucketSeconds={data.bucket_seconds}
              height={250}
              format={formatMbps}
              onRange={(from, to) => set({ start: from, end: to })}
            />
            <ChartHint>Arraste sobre um pico para ampliar e ver quem usou a rede naquele intervalo.</ChartHint>
          </Panel>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
            <Panel title="Quem mais envia" hint="Clique para ver só o tráfego do host">
              <RankBars items={hostBars(data.top_sources, 'destinos')} onSelect={pickIp} />
            </Panel>
            <Panel title="Quem mais recebe" hint="Clique para ver só o tráfego do host">
              <RankBars color="var(--viz-3)" items={hostBars(data.top_destinations, 'origens')} onSelect={pickIp} />
            </Panel>
            <Panel title="Aplicações" hint="Aproximação pela porta usada">
              <RankBars color="var(--viz-4)" items={data.services.map((s) => ({ key: s.key, label: s.label, value: s.bytes, text: formatBytes(s.bytes), aside: delta(s) }))} onSelect={pickService} />
            </Panel>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <Panel title="Maiores conversas" hint="Somando os dois sentidos" className="xl:col-span-8">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[620px] text-xs tabular-nums">
                  <thead className="text-[11px] text-slate-500 dark:text-slate-400">
                    <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                      <th className="pb-2 font-medium">Host A</th>
                      <th className="pb-2 font-medium">Host B</th>
                      <th className="pb-2 font-medium">Aplicação</th>
                      <th className="pb-2 font-medium text-right">Volume</th>
                      {comparable && <th className="pb-2 pl-3 font-medium text-right">Variação</th>}
                      <th className="pb-2" aria-label="Ações" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                    {data.conversations.map((c) => (
                      <tr key={`${c.a}-${c.b}-${c.service_key}-${c.service}`}>
                        <td className="py-2.5 pr-3"><IpButton ip={c.a} name={c.a_name} onSelect={pickIp} /></td>
                        <td className="py-2.5 pr-3"><IpButton ip={c.b} name={c.b_name} onSelect={pickIp} /></td>
                        <td className="py-2.5 text-slate-600 dark:text-slate-300">{c.service}</td>
                        <td className="py-2.5 text-right font-semibold">{formatBytes(c.bytes)}</td>
                        {comparable && <td className="py-2.5 pl-3 text-right text-slate-500 dark:text-slate-400">{delta(c)}</td>}
                        <td className="py-2.5 pl-3 text-right">
                          {!peer && (
                            <button onClick={() => set({ ip: c.a, peer: c.b, service: c.service_key })} className="font-semibold text-emerald-700 dark:text-emerald-400 hover:underline">
                              Ver
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
            <div className="xl:col-span-4 space-y-5">
              <Panel title="Localidades" hint="Enviado mais recebido pelos hosts de cada uma">
                <RankBars
                  color="var(--viz-2)"
                  items={data.sites.map((s) => ({
                    key: s.key,
                    label: s.name,
                    value: s.sent + s.received,
                    text: formatBytes(s.sent + s.received),
                    note: `${formatBytes(s.sent)} enviados, ${formatBytes(s.received)} recebidos`,
                    aside: delta(s),
                  }))}
                  onSelect={(key) => /^\d+$/.test(key) && set({ siteId: key })}
                />
              </Panel>
              <Panel title="VLANs">
                <RankBars
                  color="var(--viz-5)"
                  items={data.vlans.map((v) => ({ key: v.vlan ?? 0, label: v.vlan == null ? (data.aggregated ? 'Sem tag ou agrupado' : 'Sem tag') : `VLAN ${v.vlan}`, value: v.bytes, text: formatBytes(v.bytes), aside: delta(v) }))}
                  onSelect={(v) => set({ vlan: v })}
                />
              </Panel>
            </div>
          </div>

          {!peer && <FlowRadar data={data} onSelect={pickIp} onService={pickService} />}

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
