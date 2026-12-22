import React, { useEffect, useState } from 'react';
import { AlertOctagon, AlertTriangle, ArrowRight, Download, Presentation } from 'lucide-react';
import { formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs';
const MUTED = 'text-slate-500 dark:text-slate-400';
const PERIODS = [{ value: 7, label: '7 dias' }, { value: 30, label: '30 dias' }, { value: 90, label: '90 dias' }];
const PRIORITY = { high: ['Alta', 'text-rose-600 dark:text-rose-400'], medium: ['Média', 'text-amber-700 dark:text-amber-400'], low: ['Baixa', MUTED] };
const STATE = { saturated: 'No limite', peaks: 'Picos acima do limite', ok: 'Normal', idle: 'Ocioso', 'few-data': 'Poucos dados', 'no-speed': 'Velocidade desconhecida' };
const when = (v) => new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
const span = (m) => (m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)} h` : `${Math.floor(m / 1440)} d ${Math.floor((m % 1440) / 60)} h`);

function lastMonths() {
  const now = new Date();
  return Array.from({ length: 13 }, (_, n) => {
    const d = new Date(now.getFullYear(), now.getMonth() - n, 1);
    const label = d.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' });
    return { value: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, label: n ? label : `${label}, até agora` };
  });
}

function MonthReport({ authFetch }) {
  const months = lastMonths();
  const [month, setMonth] = useState(months[1].value);
  const [details, setDetails] = useState(true);
  const [state, setState] = useState('');
  const download = async () => {
    setState('busy');
    try {
      const res = await authFetch(`/api/reports/month.pdf?month=${month}&details=${details}`);
      if (!res.ok) throw new Error();
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `relatorio-${month}.pdf`;
      link.click();
      URL.revokeObjectURL(url);
      setState('');
    } catch {
      setState('error');
    }
  };
  return (
    <Panel title="Relatório mensal" hint="PDF com resumo em linguagem simples e anexo técnico. O envio automático por e-mail fica em Notificações.">
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <select value={month} onChange={(e) => setMonth(e.target.value)} aria-label="Mês" className={INPUT}>
          {months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={details} onChange={(e) => setDetails(e.target.checked)} className="w-4 h-4 accent-emerald-600" />
          Incluir IPs e nomes
        </label>
        <button disabled={state === 'busy'} onClick={download} className={BTN.primary}><Download className="w-3.5 h-3.5" />{state === 'busy' ? 'Gerando…' : 'Baixar PDF'}</button>
        {state === 'error' && <span role="alert" className="text-rose-600 dark:text-rose-400">Não foi possível gerar o relatório. Tente novamente.</span>}
      </div>
    </Panel>
  );
}

export default function ExecutiveView({ authFetch, onTab }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [score, setScore] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    const get = (url) => authFetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error())));
    get(`/api/reports/summary?days=${days}`)
      .then((d) => alive && (setData(d), setError('')))
      .catch(() => alive && setError('Não foi possível montar o resumo. Tente novamente.'));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);
  useEffect(() => {
    let alive = true;
    authFetch('/api/insights/overview?hours=24').then((r) => (r.ok ? r.json() : null)).then((d) => alive && setScore(d?.score ?? null)).catch(() => {});
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const i = data?.incidents;
  return (
    <div className="space-y-6">
      <PageHeader icon={Presentation} title="Resumo executivo" subtitle={data?.client_name ? `A rede de ${data.client_name} em linguagem simples` : 'A rede em linguagem simples'}>
        <Segmented options={PERIODS} value={days} onChange={setDays} />
      </PageHeader>
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {!data ? (
        !error && <div className={`${CARD} h-80 animate-pulse`} />
      ) : (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
            <StatPill label="Saúde agora" value={score ?? '–'} note="De 0 a 100, nas últimas 24 horas" />
            <StatPill label="Disponibilidade" value={data.availability_pct == null ? '–' : `${formatNumber(data.availability_pct, 2)}%`} note={`Meta: ${formatNumber(data.availability_goal, 1)}%`} />
            <StatPill label="Incidentes" value={i.total} note={`${i.critical} ${i.critical === 1 ? 'crítico' : 'críticos'}, ${i.open} em aberto`} />
            <StatPill label="Links que pedem atenção" value={data.links_measured ? data.critical_links.length : '–'} note={`De ${data.links.length} medidos`} />
          </div>
          <Panel title="Em poucas palavras">
            <div className="space-y-1.5 text-sm leading-relaxed max-w-3xl">{data.story.map((t) => <p key={t}>{t}</p>)}</div>
            {data.measured_since && new Date(data.measured_since) - new Date(data.start) > 86400000 && <p className={`mt-3 text-[11px] ${MUTED}`}>As medições deste período começam em {when(data.measured_since)}.</p>}
          </Panel>
          <Panel title="O que recomendamos">
            {!data.recommendations.length ? (
              <p className={`text-xs ${MUTED}`}>Nenhuma ação recomendada neste período.</p>
            ) : (
              <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
                {data.recommendations.map((r) => (
                  <li key={r.title} className="py-3 flex items-start gap-4">
                    <span className={`w-12 shrink-0 font-semibold ${PRIORITY[r.priority][1]}`}>{PRIORITY[r.priority][0]}</span>
                    <span className="flex-1"><b>{r.title}</b><span className={`block mt-0.5 ${MUTED}`}>{r.why}</span></span>
                    <button onClick={() => onTab(r.tab)} className={`${BTN.ghost} !py-1`}>Abrir<ArrowRight className="w-3 h-3" /></button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <Panel title="Principais incidentes" action={<button onClick={() => onTab('alerts')} className={`${BTN.ghost} !py-1`}>Ver alertas</button>}>
              {!data.incident_list.length ? (
                <p className={`text-xs ${MUTED}`}>Nenhum incidente no período.</p>
              ) : (
                <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
                  {data.incident_list.map((a) => {
                    const critical = a.severity === 'critical';
                    const Icon = critical ? AlertOctagon : AlertTriangle;
                    return (
                      <li key={a.id} className="py-2.5 flex items-start gap-3">
                        <Icon aria-label={critical ? 'Crítico' : 'Atenção'} className={`w-4 h-4 shrink-0 ${critical ? 'text-rose-500' : 'text-amber-500'}`} />
                        <span className="min-w-0"><b className="break-words">{a.title}</b><span className={`block mt-0.5 ${MUTED}`}>{when(a.started_at)}, {a.ended_at ? `durou ${span(a.minutes)}` : `em aberto há ${span(a.minutes)}`}</span></span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Panel>
            <Panel title="Links críticos" action={<button onClick={() => onTab('capacity')} className={`${BTN.ghost} !py-1`}>Ver capacidade</button>}>
              {!data.critical_links.length ? (
                <p className={`text-xs ${MUTED}`}>{data.links_measured ? 'Nenhum link perto do limite.' : 'Ainda não há medições dos links.'}</p>
              ) : (
                <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
                  {data.critical_links.map((l) => (
                    <li key={l.id} className="py-2.5 flex items-start justify-between gap-3">
                      <span><b>{l.name} de {l.switch_name}</b><span className={`block mt-0.5 ${MUTED}`}>{l.projection?.status === 'growing' ? `Chega a ${formatNumber(l.limit_pct, 0)}% por volta de ${new Date(`${l.projection.date}T12:00:00`).toLocaleDateString('pt-BR')}` : STATE[l.state]}</span></span>
                      <span className="text-right tabular-nums"><b>{formatNumber(l.p95_pct, 0)}%</b><span className={`block ${MUTED}`}>pico {formatNumber(l.peak_pct, 0)}%</span></span>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>
        </>
      )}
      <MonthReport authFetch={authFetch} />
    </div>
  );
}
