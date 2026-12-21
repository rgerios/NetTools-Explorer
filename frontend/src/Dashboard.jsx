import React, { useState } from 'react';
import { AlertOctagon, AlertTriangle, ArrowDownRight, ArrowUpRight, ChevronRight, Info, Maximize2, Minimize2, RefreshCw, ShieldCheck } from 'lucide-react';
import {
  EventHeatmap,
  Legend,
  ScoreGauge,
  SegmentedBar,
  Sparkline,
  StackedBars,
  UptimeStrip,
  formatNumber,
  scoreColor,
} from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented, severityClass } from './ui';

const PERIODS = [
  { value: 6, label: '6h' },
  { value: 24, label: '24h' },
  { value: 168, label: '7 dias' },
  { value: 720, label: '30 dias' },
];

const SEVERITY = {
  critical: { label: 'Críticos', icon: AlertOctagon, color: 'var(--viz-critical)' },
  warning: { label: 'Atenção', icon: AlertTriangle, color: 'var(--viz-warning)' },
  info: { label: 'Melhorias', icon: Info, color: 'var(--viz-neutral)' },
};

const EVENT_SERIES = [
  { key: 'info', label: 'Informativos', color: 'var(--viz-neutral)' },
  { key: 'warning', label: 'Avisos', color: 'var(--viz-warning)' },
  { key: 'critical', label: 'Erros e críticos', color: 'var(--viz-critical)' },
];

const PORT_SEGMENTS = [
  { key: 'uplink', label: 'Uplinks', color: 'var(--viz-1)' },
  { key: 'host', label: 'Estações', color: 'var(--viz-2)' },
  { key: 'phone', label: 'Telefones', color: 'var(--viz-3)' },
  { key: 'other', label: 'Outros ativos', color: 'var(--viz-4)' },
  { key: 'error', label: 'Err-disabled', color: 'var(--viz-critical)' },
  { key: 'free', label: 'Livres', color: 'var(--viz-empty)' },
];

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite';
}

function Delta({ now, before, unit = '', higherIsBetter, digits = 1 }) {
  if (now == null || before == null) return <span className="text-[11px] text-slate-400 whitespace-nowrap">sem comparação</span>;
  const diff = now - before;
  if (Math.abs(diff) < 0.5 * 10 ** -digits) return <span className="text-[11px] text-slate-400">estável</span>;
  const good = diff > 0 === higherIsBetter;
  const Icon = diff > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-0.5 text-[11px] font-medium whitespace-nowrap ${good ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`} title="Comparado ao período anterior de mesma duração">
      <Icon className="w-3 h-3" />
      {diff > 0 ? '+' : '−'}
      {formatNumber(Math.abs(diff), digits)}
      {unit}
    </span>
  );
}

function Kpi({ label, value, unit, delta, values, color }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-slate-500 dark:text-slate-400">{label}</div>
      <div className="mt-1 text-[28px] leading-none font-bold tracking-tight text-slate-900 dark:text-white">
        {value}
        {unit && <span className="text-sm font-medium text-slate-400 ml-1">{unit}</span>}
      </div>
      <div className="mt-2 h-4">{delta}</div>
      <div className="mt-2 h-[30px]">{values && <Sparkline values={values} color={color} width={130} />}</div>
    </div>
  );
}

function headline(data) {
  const critical = data.findings.filter((f) => f.severity === 'critical');
  const warnings = data.findings.filter((f) => f.severity === 'warning');
  if (data.totals.switches === 0) return ['Nenhum switch cadastrado ainda', 'Cadastre um switch ou carregue a demonstração na tela Switches.'];
  if (critical.length) return [`${plural(critical.length, 'problema pede', 'problemas pedem')} ação agora`, critical.map((f) => f.title).slice(0, 2).join('. ') + '.'];
  if (warnings.length) return [`Rede estável, com ${plural(warnings.length, 'ponto', 'pontos')} de atenção`, `${warnings[0].title}.`];
  return ['Rede saudável', 'Nenhum problema detectado no período analisado.'];
}

function averageSeries(switches, key) {
  if (!switches.length) return [];
  return switches[0][key].map((_, i) => {
    const values = switches.map((s) => s[key][i]).filter((v) => v != null);
    return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  });
}

function Hero({ data }) {
  const [title, detail] = headline(data);
  const { current, previous, totals, score_parts: parts } = data;
  return (
    <section className={`${CARD} nt-hero p-6 grid grid-cols-1 xl:grid-cols-[auto_1fr] gap-x-10 gap-y-6 items-center`}>
      <div className="flex items-center gap-6">
        <ScoreGauge score={data.score} />
        <div className="max-w-[270px]">
          <div className="text-xs text-slate-500 dark:text-slate-400">Saúde da rede</div>
          <h3 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white mt-1 leading-snug text-balance">{title}</h3>
          <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-300 mt-2">{detail}</p>
          {data.score != null && (
            <p className="text-[11px] text-slate-400 mt-2" title="70% da média dos switches + 30% do pior switch, menos os pontos dos problemas gerais">
              Média {parts.average}, pior switch {parts.worst}
              {parts.shared_penalty > 0 && `, −${parts.shared_penalty} por problemas gerais`}
            </p>
          )}
        </div>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-6 xl:border-l xl:pl-10 border-slate-200 dark:border-slate-700">
        <Kpi
          label="Disponibilidade"
          value={formatNumber(current.availability_pct, 2)}
          unit="%"
          delta={<Delta now={current.availability_pct} before={previous.availability_pct} unit=" p.p." higherIsBetter digits={2} />}
          values={averageSeries(data.switches, 'uptime')}
          color="var(--viz-good)"
        />
        <Kpi
          label="Latência média"
          value={formatNumber(current.latency_ms)}
          unit="ms"
          delta={<Delta now={current.latency_ms} before={previous.latency_ms} unit=" ms" />}
          values={averageSeries(data.switches, 'latency_series')}
          color="var(--viz-1)"
        />
        <Kpi
          label="Erros no syslog"
          value={formatNumber(current.critical_events, 0)}
          delta={<Delta now={current.critical_events} before={previous.critical_events} digits={0} />}
          values={data.timeline.map((t) => t.critical)}
          color="var(--viz-critical)"
        />
        <div>
          <div className="text-xs text-slate-500 dark:text-slate-400">Switches online</div>
          <div className="mt-1 text-[28px] leading-none font-bold tracking-tight text-slate-900 dark:text-white">
            {totals.online}
            <span className="text-sm font-medium text-slate-400 ml-1">de {totals.switches}</span>
          </div>
          <div className="mt-2 h-4 text-[11px] text-slate-400">
            {totals.ports_up}/{totals.ports_total} portas em uso
          </div>
        </div>
      </div>
    </section>
  );
}

function Findings({ findings, onOpen }) {
  const [filter, setFilter] = useState('all');
  const shown = findings.filter((f) => filter === 'all' || f.severity === filter);
  const count = (s) => findings.filter((f) => f.severity === s).length;
  return (
    <Panel
      title="O que precisa de atenção"
      hint="Problemas encontrados cruzando syslog, ping, portas, MACs, STP e configuração"
      className="xl:col-span-7"
      action={
        <Segmented
          value={filter}
          onChange={setFilter}
          options={[
            { value: 'all', label: `Todos ${findings.length}` },
            ...Object.entries(SEVERITY).map(([key, s]) => ({ value: key, label: `${s.label} ${count(key)}` })),
          ]}
        />
      }
    >
      <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 -mx-2 max-h-[432px] overflow-y-auto">
        {shown.map((f) => {
          const { icon: Icon, color, label } = SEVERITY[f.severity];
          return (
            <li key={f.id}>
              <button onClick={() => onOpen(f)} className="group w-full text-left flex items-start gap-3 px-2 py-3 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-700/30 transition">
                <Icon className="w-4 h-4 mt-0.5 shrink-0" style={{ color }} aria-label={label} />
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold text-slate-900 dark:text-slate-50">{f.title}</span>
                  <span className="block text-xs text-slate-600 dark:text-slate-300 mt-0.5">{f.detail}</span>
                  <span className="block text-xs text-slate-500 dark:text-slate-400 mt-1">{f.action}</span>
                </span>
                <ChevronRight className="w-4 h-4 mt-0.5 shrink-0 text-slate-300 dark:text-slate-600 group-hover:text-emerald-500 transition" />
              </button>
            </li>
          );
        })}
        {shown.length === 0 && (
          <li className="py-14 flex flex-col items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
            <ShieldCheck className="w-7 h-7 text-emerald-500" />
            Nada nesta categoria.
          </li>
        )}
      </ul>
    </Panel>
  );
}

function SwitchHealth({ data, onOpenSwitch }) {
  const rows = [...data.switches].sort((a, b) => a.score - b.score);
  return (
    <Panel title="Saúde por switch" hint="Do pior para o melhor. Cada traço da disponibilidade é um intervalo do período.">
      <div className="overflow-x-auto -mx-5 px-5">
        <table className="w-full min-w-[860px] text-left text-xs">
          <thead className="text-[11px] text-slate-500 dark:text-slate-400">
            <tr className="border-b border-slate-200 dark:border-slate-700">
              <th className="pb-2 font-medium">Switch</th>
              <th className="pb-2 font-medium w-24">Saúde</th>
              <th className="pb-2 font-medium">Disponibilidade</th>
              <th className="pb-2 pl-5 font-medium">Latência</th>
              <th className="pb-2 font-medium text-right">CPU</th>
              <th className="pb-2 font-medium text-right">Portas</th>
              <th className="pb-2 font-medium text-right">Erros</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50 tabular-nums">
            {rows.map((s) => (
              <tr key={s.id} onClick={() => onOpenSwitch(s.id)} className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-700/30 transition">
                <td className="py-3 pr-4">
                  <div className="flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full shrink-0" style={{ background: s.status === 'online' ? 'var(--viz-good)' : s.status === 'offline' ? 'var(--viz-critical)' : 'var(--viz-neutral)' }} title={s.status} />
                    <span className="font-semibold text-slate-900 dark:text-slate-50 whitespace-nowrap">{s.name}</span>
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400 pl-4">{s.site_name}</div>
                </td>
                <td className="py-3 pr-4">
                  <div className="font-bold text-slate-900 dark:text-slate-50">{s.score}</div>
                  <div className="h-1 mt-1 rounded-full overflow-hidden" style={{ background: 'var(--viz-empty)' }}>
                    <div className="h-full rounded-full" style={{ width: `${s.score}%`, background: scoreColor(s.score) }} />
                  </div>
                </td>
                <td className="py-3">
                  <div className="flex items-center gap-3">
                    <UptimeStrip values={s.uptime} buckets={data.buckets} bucketSeconds={data.bucket_seconds} />
                    <span className="w-14 text-right text-slate-700 dark:text-slate-200">{s.availability_pct == null ? '–' : `${formatNumber(s.availability_pct, 1)}%`}</span>
                  </div>
                </td>
                <td className="py-3 pl-5">
                  <div className="flex items-center gap-3">
                    <Sparkline values={s.latency_series} width={96} height={26} />
                    <span className="whitespace-nowrap text-slate-700 dark:text-slate-200">{s.latency_ms == null ? '–' : `${formatNumber(s.latency_ms)} ms`}</span>
                  </div>
                </td>
                <td className="py-3 text-right text-slate-700 dark:text-slate-200">{s.cpu_pct == null ? '–' : `${formatNumber(s.cpu_pct, 0)}%`}</td>
                <td className="py-3 text-right text-slate-700 dark:text-slate-200 whitespace-nowrap">{s.ports_up}/{s.ports_total}</td>
                <td className="py-3 text-right font-semibold text-slate-900 dark:text-slate-50">{s.critical_events}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function BarList({ items, color, onSelect }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="space-y-3">
      {items.map((i) => (
        <li key={i.key} className="text-xs">
          <button disabled={!onSelect} onClick={() => onSelect?.(i.key)} className="w-full text-left enabled:hover:opacity-75 transition">
            <span className="flex justify-between gap-3">
              <span className="font-medium text-slate-700 dark:text-slate-200 truncate">{i.label}</span>
              <span className="tabular-nums font-semibold text-slate-900 dark:text-slate-50">{i.value}</span>
            </span>
            <span className="block h-1.5 mt-1.5 rounded-r-full overflow-hidden" style={{ background: 'var(--viz-empty)' }}>
              <span className="block h-full rounded-r-full" style={{ width: `${(100 * i.value) / max}%`, background: color }} />
            </span>
            {i.note && <span className="block mt-1 text-[11px] text-slate-500 dark:text-slate-400 truncate">{i.note}</span>}
          </button>
        </li>
      ))}
      {items.length === 0 && <li className="text-xs text-slate-400 py-6 text-center">Sem dados no período.</li>}
    </ul>
  );
}

export default function Dashboard({ data, username, hours, onHours, loading, onRefresh, tvMode, onToggleTv, onOpenFinding, onOpenSwitch }) {
  const impact = data ? [...data.switches].filter((s) => s.ports_affected > 0).sort((a, b) => b.ports_affected - a.ports_affected).slice(0, 5) : [];
  return (
    <div className="space-y-5 animate-view">
      <PageHeader
        title={`${greeting()}, ${username}`}
        subtitle={data ? `Atualizado às ${new Date(`${data.generated_at}Z`).toLocaleTimeString('pt-BR')}, renova a cada minuto` : 'Carregando análise…'}
      >
        <Segmented options={PERIODS} value={hours} onChange={onHours} />
        <button onClick={onToggleTv} className={BTN.ghost} title="Tela cheia, para monitor de NOC">
          {tvMode ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          {tvMode ? 'Sair do modo TV' : 'Modo TV'}
        </button>
        <button onClick={onRefresh} disabled={loading} className={BTN.ghost} aria-label="Atualizar">
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </PageHeader>

      {!data ? (
        <div className={`${CARD} h-56 animate-pulse`} />
      ) : (
        <>
          <Hero data={data} />

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <Findings findings={data.findings} onOpen={onOpenFinding} />
            <div className="xl:col-span-5 grid gap-5 content-start min-w-0">
              <Panel title="Eventos de syslog" hint={`${formatNumber(data.current.events, 0)} mensagens no período`}>
                <StackedBars data={data.timeline} series={EVENT_SERIES} bucketSeconds={data.bucket_seconds} height={190} />
                <div className="mt-3">
                  <Legend items={EVENT_SERIES} />
                </div>
                {data.unknown_source_events > 0 && (
                  <p className="mt-3 text-[11px] text-slate-500 dark:text-slate-400">
                    {plural(data.unknown_source_events, 'mensagem veio', 'mensagens vieram')} de equipamentos não cadastrados.
                  </p>
                )}
              </Panel>
              <Panel title="Uso das portas" hint={`${data.totals.ports_up} em uso de ${data.totals.ports_total} documentadas`}>
                <SegmentedBar segments={PORT_SEGMENTS.map((s) => ({ ...s, value: data.port_usage[s.key] }))} />
                <div className="mt-4">
                  <Legend items={PORT_SEGMENTS.map((s) => ({ ...s, value: data.port_usage[s.key] }))} />
                </div>
              </Panel>
            </div>
          </div>

          {data.switches.length > 0 && <SwitchHealth data={data} onOpenSwitch={onOpenSwitch} />}

          {data.switches.length > 0 && (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
              <Panel title="Quando e onde os eventos acontecem" hint="Quanto mais forte a cor, mais mensagens. Colunas coloridas em vários switches sugerem causa comum." className="xl:col-span-8">
                <EventHeatmap rows={data.switches} buckets={data.buckets} bucketSeconds={data.bucket_seconds} onSelect={onOpenSwitch} />
              </Panel>
              <Panel title="Impacto se o switch cair" hint="Portas ativas que perdem conexão" className="xl:col-span-4">
                <BarList
                  color="var(--viz-1)"
                  onSelect={onOpenSwitch}
                  items={impact.map((s) => ({
                    key: s.id,
                    label: s.name,
                    value: s.ports_affected,
                    note: s.isolates.length ? `Isola ${plural(s.isolates.length, 'switch', 'switches')}` : null,
                  }))}
                />
              </Panel>
            </div>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <Panel title="Localidades" className="xl:col-span-4">
              <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 -my-2">
                {data.sites.map((s) => (
                  <li key={s.name} className="py-3 flex items-center gap-4">
                    <span className="text-xl font-bold tabular-nums w-10 text-slate-900 dark:text-white">{s.score}</span>
                    <span className="w-1 h-9 rounded-full" style={{ background: scoreColor(s.score) }} />
                    <span className="min-w-0">
                      <span className="block text-[13px] font-semibold text-slate-900 dark:text-slate-50">{s.name}</span>
                      <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                        {s.online}/{s.switches} online, {s.ports_up}/{s.ports_total} portas
                        {s.availability_pct != null && `, ${formatNumber(s.availability_pct, 1)}% disponível`}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel title="Tipos de evento mais comuns" className="xl:col-span-3">
              <BarList color="var(--viz-1)" items={data.top_mnemonics.slice(0, 6).map((m) => ({ key: m.mnemonic, label: m.mnemonic, value: m.count }))} />
            </Panel>
            <Panel title="Últimos avisos e erros" className="xl:col-span-5">
              <ul className="space-y-2.5 max-h-64 overflow-y-auto">
                {data.headline_events.map((e) => (
                  <li key={e.id} className="flex items-start gap-3 text-xs">
                    <span className={`w-12 text-center py-0.5 rounded-md border text-[10px] font-semibold shrink-0 ${severityClass(e.severity_label)}`}>{e.severity_label}</span>
                    <span className="min-w-0">
                      <span className="font-semibold text-slate-800 dark:text-slate-100">{e.switch_name}</span>
                      <span className="text-slate-400 ml-2 tabular-nums">
                        {new Date(`${e.received_at}Z`).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}
                      </span>
                      <span className="block text-slate-600 dark:text-slate-300 break-words">{e.message}</span>
                    </span>
                  </li>
                ))}
                {data.headline_events.length === 0 && <li className="text-xs text-slate-400 py-6 text-center">Nenhum aviso ou erro no período.</li>}
              </ul>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
