import React, { useEffect, useState } from 'react';
import { AlertOctagon, AlertTriangle, BellRing, ChevronDown, GraduationCap, ShieldAlert, ShieldCheck, Trash2, WifiOff } from 'lucide-react';
import FirewallMatch from './FirewallMatch';
import IncidentTimeline from './IncidentTimeline';
import LinkChart from './LinkChart';
import SecurityRules, { SAMPLING_NOTE } from './SecurityRules';
import { RankBars, formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const when = (value) => new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });

function amount(value, metric) {
  if (metric.endsWith('pps')) return `${formatNumber(value, 0)} pacotes/s`;
  return value >= 1e9 ? `${formatNumber(value / 1e9, 2)} Gbit/s` : `${formatNumber(value / 1e6, 1)} Mbit/s`;
}

function duration(from, to) {
  const minutes = Math.max(0, Math.round((new Date(`${to}Z`) - new Date(`${from}Z`)) / 60000));
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  return h < 24 ? `${h}h${minutes % 60 ? ` ${minutes % 60}min` : ''}` : `${Math.floor(h / 24)}d ${h % 24}h`;
}

const hostRows = (hosts) =>
  hosts.map((h) => ({
    key: h.ip,
    label: h.name ? <>{h.name} <span className="font-mono text-slate-500 dark:text-slate-400">{h.ip}</span></> : <span className="font-mono">{h.ip}</span>,
    value: h.pct,
    text: `${formatNumber(h.pct, 0)}%`,
    note: h.place || '',
  }));

function Evidence({ evidence, onIp }) {
  if (!evidence.samples) return null;
  return (
    <>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-x-8 gap-y-5">
        <div>
          <h4 className="eyebrow mb-3">Principais origens</h4>
          <RankBars items={hostRows(evidence.sources)} onSelect={onIp} />
        </div>
        <div>
          <h4 className="eyebrow mb-3">Principais destinos</h4>
          <RankBars color="var(--viz-3)" items={hostRows(evidence.destinations)} onSelect={onIp} />
        </div>
        <div>
          <h4 className="eyebrow mb-3">Serviços</h4>
          <RankBars color="var(--viz-4)" items={evidence.services.map((s) => ({ key: s.label, label: s.label, value: s.pct, text: `${formatNumber(s.pct, 0)}%` }))} />
        </div>
      </div>
      <p className="text-[11px] text-slate-500 dark:text-slate-400">
        Percentuais estimados a partir de {formatNumber(evidence.samples, 0)} amostras. Clique em um IP para ver o tráfego dele no link durante o alerta.
      </p>
    </>
  );
}

function AlertCard({ alert, expanded, onToggle, onUsage, onJudge, authFetch, isAdmin }) {
  const [linkId, setLinkId] = useState(alert.links[0].interface_id);
  const link = alert.links.find((k) => k.interface_id === linkId) || alert.links[0];
  const main = alert.links[0];
  const usage = () => ({
    interfaceId: link.interface_id,
    direction: link.metric.split('_')[0],
    start: Date.parse(`${link.started_at}Z`) / 1000,
    end: (link.ended_at ? Date.parse(`${link.ended_at}Z`) : Date.now()) / 1000,
  });
  const critical = alert.severity === 'critical';
  const Icon = critical ? AlertOctagon : AlertTriangle;
  return (
    <section className={`${CARD} p-5`} style={{ '--glow': critical ? 'var(--viz-critical)' : 'var(--viz-warning)' }}>
      <button onClick={onToggle} aria-expanded={expanded} className="w-full text-left flex items-start gap-3">
        <Icon className={`w-5 h-5 mt-0.5 shrink-0 ${critical ? 'text-rose-500' : 'text-amber-500'}`} />
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">
            {main.name} de {main.switch_name}
            {main.site_name && <span className="font-normal text-slate-500 dark:text-slate-400"> ({main.site_name})</span>}
          </span>
          <span className="block mt-1 text-xs text-slate-600 dark:text-slate-300">{alert.hypothesis}</span>
          <span className="block mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
            {critical ? 'Crítico' : 'Atenção'}. Início {when(alert.started_at)}
            {alert.ended_at ? `, fim ${when(alert.ended_at)}, durou ${duration(alert.started_at, alert.ended_at)}` : `, há ${duration(alert.started_at, new Date().toISOString().slice(0, -1))}`}
            {alert.links.length > 1 && `, ${alert.links.length} links afetados`}
            {alert.verdict && (alert.verdict === 'anomaly' ? ', confirmado como anomalia' : ', marcado como esperado')}
          </span>
        </span>
        <span className="text-right shrink-0 tabular-nums">
          <span className="block text-lg font-bold">{amount(alert.ended_at ? main.peak : main.current, main.metric)}</span>
          <span className="block text-[11px] text-slate-500 dark:text-slate-400">
            {alert.ended_at ? 'pico' : 'agora'}, normal {amount(main.expected, main.metric)}
          </span>
        </span>
        <ChevronDown className={`w-4 h-4 mt-1 shrink-0 text-slate-400 transition ${expanded ? 'rotate-180' : ''}`} />
      </button>
      {expanded && (
        <div className="mt-5 pt-5 border-t border-slate-100 dark:border-slate-700/60 space-y-5">
          <Evidence evidence={alert.evidence} onIp={(ip) => onUsage({ ...usage(), ip })} />
          {alert.links.length > 1 && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-xs tabular-nums">
                <thead className="text-[11px] text-slate-500 dark:text-slate-400">
                  <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                    <th className="pb-2 font-medium">Link afetado</th>
                    <th className="pb-2 font-medium">Sentido</th>
                    <th className="pb-2 font-medium text-right">Normal</th>
                    <th className="pb-2 font-medium text-right">Pico</th>
                    <th className="pb-2 font-medium text-right">Situação</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {alert.links.map((k) => (
                    <tr key={k.interface_id}>
                      <td className="py-2.5">
                        <button onClick={() => setLinkId(k.interface_id)} className={`font-semibold hover:underline ${k === link ? 'text-emerald-600 dark:text-emerald-400' : ''}`}>
                          {k.name} de {k.switch_name}
                        </button>
                      </td>
                      <td className="py-2.5">{k.metric_label}</td>
                      <td className="py-2.5 text-right">{amount(k.expected, k.metric)}</td>
                      <td className="py-2.5 text-right font-semibold">{amount(k.peak, k.metric)}</td>
                      <td className="py-2.5 text-right">{k.ended_at ? 'normalizado' : 'acima do normal'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <LinkChart interfaceId={link.interface_id} name={link.name} place={link.switch_name} direction={link.metric.split('_')[0]} authFetch={authFetch} onUsage={onUsage} />
          <IncidentTimeline alertId={alert.id} authFetch={authFetch} />
          <FirewallMatch alertId={alert.id} authFetch={authFetch} />
          <button onClick={() => onUsage(usage())} className={BTN.secondary}>Ver quem usou o link durante o alerta</button>
          {isAdmin && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-slate-500 dark:text-slate-400 mr-1">Este tráfego era:</span>
              {[['anomaly', 'Anomalia, não aprender'], ['expected', 'Esperado, aprender como normal']].map(([value, label]) => (
                <button
                  key={value}
                  aria-pressed={alert.verdict === value}
                  onClick={() => onJudge(alert, alert.verdict === value ? null : value)}
                  className={alert.verdict === value ? BTN.primary : BTN.ghost}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function SecurityCard({ alert, expanded, onToggle, onUsage, onJudge, onExcept, authFetch, isAdmin }) {
  const critical = alert.severity === 'critical';
  const { facts, lists, samples } = alert.evidence;
  const usage = (ip) => onUsage({ ip, start: Date.parse(`${alert.started_at}Z`) / 1000, end: (alert.ended_at ? Date.parse(`${alert.ended_at}Z`) + 60000 : Date.now()) / 1000 });
  return (
    <section className={`${CARD} p-5`} style={{ '--glow': critical ? 'var(--viz-critical)' : 'var(--viz-warning)' }}>
      <button onClick={onToggle} aria-expanded={expanded} className="w-full text-left flex items-start gap-3">
        <ShieldAlert className={`w-5 h-5 mt-0.5 shrink-0 ${critical ? 'text-rose-500' : 'text-amber-500'}`} />
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">
            {alert.title}: {alert.subject_name && `${alert.subject_name} `}<span className="font-mono">{alert.subject}</span>
          </span>
          <span className="block mt-1 text-xs text-slate-600 dark:text-slate-300">{alert.hypothesis}</span>
          <span className="block mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
            {critical ? 'Crítico' : 'Atenção'}, indício a investigar. Início {when(alert.started_at)}
            {alert.ended_at ? `, fim ${when(alert.ended_at)}` : `, há ${duration(alert.started_at, new Date().toISOString().slice(0, -1))}`}
            {alert.verdict && (alert.verdict === 'anomaly' ? ', confirmado' : ', marcado como falso positivo')}
          </span>
        </span>
        <ChevronDown className={`w-4 h-4 mt-1 shrink-0 text-slate-400 transition ${expanded ? 'rotate-180' : ''}`} />
      </button>
      {expanded && (
        <div className="mt-5 pt-5 border-t border-slate-100 dark:border-slate-700/60 space-y-5">
          <dl className="flex flex-wrap gap-x-10 gap-y-3">
            {facts.map((f) => (
              <div key={f.label}>
                <dt className="text-[11px] text-slate-500 dark:text-slate-400">{f.label}</dt>
                <dd className="text-lg font-bold tabular-nums">{f.text}</dd>
              </div>
            ))}
          </dl>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-x-8 gap-y-5">
            {lists.map((l, n) => {
              const hosts = l.rows.some((r) => r.ip);
              return (
                <div key={l.title}>
                  <h4 className="eyebrow mb-3">{l.title}</h4>
                  <RankBars
                    color={n ? 'var(--viz-4)' : 'var(--viz-1)'}
                    items={l.rows.map((r, i) => ({
                      key: hosts ? `${r.ip}#${i}` : `${r.label}#${i}`,
                      label: r.ip ? <>{r.name && `${r.name} `}<span className="font-mono font-normal">{r.ip}</span></> : r.label,
                      value: r.value,
                      text: r.text,
                    }))}
                    onSelect={hosts ? (key) => usage(key.split('#')[0]) : undefined}
                  />
                </div>
              );
            })}
          </div>
          <IncidentTimeline alertId={alert.id} authFetch={authFetch} />
          <FirewallMatch alertId={alert.id} authFetch={authFetch} />
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Baseado em {formatNumber(samples, 0)} {samples === 1 ? 'amostra' : 'amostras'}. {SAMPLING_NOTE}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={() => usage(alert.subject)} className={BTN.secondary}>Ver tráfego do host</button>
            {isAdmin && (
              <>
                {[['anomaly', 'Confirmar ataque'], ['expected', 'Falso positivo']].map(([value, label]) => (
                  <button key={value} aria-pressed={alert.verdict === value} onClick={() => onJudge(alert, alert.verdict === value ? null : value)} className={alert.verdict === value ? BTN.primary : BTN.ghost}>
                    {label}
                  </button>
                ))}
                <button onClick={() => onExcept({ cidr: alert.subject, name: alert.subject_name || '', rule: alert.kind })} className={BTN.ghost}>Criar exceção</button>
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

function ApCard({ alert, expanded, onToggle, authFetch }) {
  const critical = alert.severity === 'critical';
  return (
    <section className={`${CARD} p-5`} style={{ '--glow': critical ? 'var(--viz-critical)' : 'var(--viz-warning)' }}>
      <button onClick={onToggle} aria-expanded={expanded} className="w-full text-left flex items-start gap-3">
        <WifiOff className={`w-5 h-5 mt-0.5 shrink-0 ${critical ? 'text-rose-500' : 'text-amber-500'}`} />
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">{alert.title}: {alert.subject_name}</span>
          <span className="block mt-1 text-xs text-slate-600 dark:text-slate-300">{alert.hypothesis}</span>
          <span className="block mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
            {critical ? 'Crítico' : 'Atenção'}. Início {when(alert.started_at)}{alert.ended_at ? `, fim ${when(alert.ended_at)}` : `, há ${duration(alert.started_at, new Date().toISOString().slice(0, -1))}`}
          </span>
        </span>
        <ChevronDown className={`w-4 h-4 mt-1 shrink-0 text-slate-400 transition ${expanded ? 'rotate-180' : ''}`} />
      </button>
      {expanded && (
        <div className="mt-5 pt-5 border-t border-slate-100 dark:border-slate-700/60 space-y-5 text-xs">
          <p><b>O que fazer:</b> {alert.evidence.action}</p>
          <dl className="flex flex-wrap gap-x-10 gap-y-3">
            {[...alert.evidence.facts, { label: 'MAC', text: alert.subject }].map((f) => <div key={f.label} className="max-w-xl"><dt className="text-[11px] text-slate-500 dark:text-slate-400">{f.label}</dt><dd className="font-semibold break-words">{f.text}</dd></div>)}
          </dl>
          <IncidentTimeline alertId={alert.id} authFetch={authFetch} />
        </div>
      )}
    </section>
  );
}

const EMPTY = { kind: 'maintenance', name: '', starts_at: '', ends_at: '', switch_id: '' };

function Calendar({ request, switches, isAdmin }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState('');
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  const load = () => request('/calendar').then(setRows).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const run = (path, options) => request(path, options).then(() => { setError(''); load(); return true; }).catch((e) => { setError(e.message); return false; });
  const save = async (e) => {
    e.preventDefault();
    const body = {
      ...form,
      starts_at: new Date(form.starts_at).toISOString(),
      ends_at: new Date(form.ends_at).toISOString(),
      switch_id: form.switch_id ? Number(form.switch_id) : null,
    };
    if (await run('/calendar', { method: 'POST', body })) setForm(EMPTY);
  };

  return (
    <Panel title="Feriados e manutenções" hint="Ficam fora do aprendizado. Durante uma manutenção, nenhum alerta novo é aberto.">
      {isAdmin && (
        <form onSubmit={save} className="flex flex-wrap items-end gap-2 mb-4 text-xs">
          <select value={form.kind} onChange={set('kind')} aria-label="Tipo" className={INPUT}>
            <option value="maintenance">Manutenção</option>
            <option value="holiday">Feriado</option>
          </select>
          <input required value={form.name} maxLength={120} onChange={set('name')} placeholder="Nome" aria-label="Nome" className={`${INPUT} w-40`} />
          <label className="text-[11px] text-slate-500 dark:text-slate-400">Início<input required type="datetime-local" value={form.starts_at} onChange={set('starts_at')} className={`${INPUT} block mt-1`} /></label>
          <label className="text-[11px] text-slate-500 dark:text-slate-400">Fim<input required type="datetime-local" value={form.ends_at} onChange={set('ends_at')} className={`${INPUT} block mt-1`} /></label>
          <select value={form.switch_id} onChange={set('switch_id')} aria-label="Switch" className={INPUT}>
            <option value="">Todos os switches</option>
            {switches.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <button className={BTN.primary}>Adicionar</button>
        </form>
      )}
      {error && <p role="alert" className="mb-3 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400">Nada cadastrado.</p>
      ) : (
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((c) => (
            <li key={c.id} className="py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-semibold">{c.name}</span>
              <span className="text-slate-500 dark:text-slate-400">
                {c.kind === 'holiday' ? 'Feriado' : 'Manutenção'}, {when(c.starts_at)} a {when(c.ends_at)}, {switches.find((s) => s.id === c.switch_id)?.name || 'todos os switches'}
              </span>
              {isAdmin && (
                <button onClick={() => window.confirm(`Remover ${c.name}?`) && run(`/calendar/${c.id}`, { method: 'DELETE' })} aria-label={`Remover ${c.name}`} className="ml-auto p-1.5 text-slate-400 hover:text-rose-600">
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

const NUMBERS = [
  ['learning_days', 'Aprendizado (dias)', 'Histórico mínimo antes de alertar'],
  ['deviations', 'Sensibilidade (desvios)', 'Menor alerta mais, maior alerta menos'],
  ['mad_floor_pct', 'Variação mínima (%)', 'Usada quando o tráfego é muito constante'],
  ['open_windows', 'Janelas para abrir', 'De 5 minutos cada, seguidas'],
  ['close_windows', 'Janelas para encerrar', 'De 5 minutos cada, seguidas'],
  ['min_excess_mbps', 'Excesso mínimo (Mbit/s)', 'Acima do normal para valer um alerta'],
  ['min_excess_pps', 'Excesso mínimo (pacotes/s)', 'Acima do normal para valer um alerta'],
  ['critical_usage_pct', 'Crítico a partir de (% do link)', 'Abaixo disso o alerta é de atenção'],
];

function Settings({ request, isAdmin, onSaved }) {
  const [saved, setSaved] = useState(null);
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  const accept = (d) => {
    setSaved(d);
    setForm(d);
  };
  useEffect(() => {
    request('/settings').then(accept).catch((e) => setMessage(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!form) return null;
  const save = (e) => {
    e.preventDefault();
    const body = { ...form, ...Object.fromEntries(NUMBERS.map(([f]) => [f, Number(form[f])])) };
    request('/settings', { method: 'PUT', body }).then((d) => { accept(d); setMessage('Alterações salvas.'); onSaved(); }).catch((err) => setMessage(err.message));
  };
  return (
    <form onSubmit={save}>
      <Panel
        title="Ajustes da detecção"
        hint="Pontos de partida para calibrar com o tráfego da sua rede"
        action={
          <div className="flex items-center gap-3">
            {message && <span role="status" className="text-xs text-slate-500 dark:text-slate-400">{message}</span>}
            {isAdmin && <button disabled={JSON.stringify(form) === JSON.stringify(saved)} className={BTN.primary}>Salvar ajustes</button>}
          </div>
        }
      >
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <label className="flex items-center gap-2 text-[13px] font-medium">
            <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} className="w-4 h-4 accent-emerald-600" />
            Detecção ativada
          </label>
          <label className="text-xs font-semibold">
            Fuso horário
            <input required value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} className={`${INPUT} block w-full mt-1.5 font-normal`} />
          </label>
          {NUMBERS.map(([field, label, hint]) => (
            <label key={field} className="text-xs font-semibold">
              {label}
              <input required type="number" min="0" step={['deviations', 'mad_floor_pct', 'min_excess_mbps', 'critical_usage_pct'].includes(field) ? 'any' : 1} value={form[field]} onChange={(e) => setForm({ ...form, [field]: e.target.value })} className={`${INPUT} block w-full mt-1.5 font-normal`} />
              <span className="block mt-1 text-[11px] font-normal text-slate-500 dark:text-slate-400">{hint}</span>
            </label>
          ))}
        </fieldset>
      </Panel>
    </form>
  );
}

function Learning({ learning }) {
  if (!learning.interfaces || learning.learned === learning.interfaces) return null;
  return (
    <div className={`${CARD} px-5 py-4 flex items-start gap-3 text-xs`}>
      <GraduationCap className="w-5 h-5 shrink-0 text-emerald-500" />
      <p className="leading-relaxed">
        <b>Em aprendizado:</b> {learning.learned} de {learning.interfaces} interfaces já têm {learning.learning_days} dias de histórico. As demais ainda não geram alerta.
        {learning.first_ready_at && ` A próxima fica pronta em ${when(learning.first_ready_at)}.`}
      </p>
    </div>
  );
}

export default function AlertsView({ authFetch, isAdmin, switches, onUsage }) {
  const [status, setStatus] = useState('open'); // open | closed | config
  const [group, setGroup] = useState('');
  const [draft, setDraft] = useState(null);
  const [data, setData] = useState(null);
  const [expanded, setExpanded] = useState(null);
  const [error, setError] = useState('');

  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/alerts${path}`, {
      ...options,
      ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(Array.isArray(detail) ? detail[0].msg.replace('Value error, ', '') : detail || 'Não foi possível concluir.');
    }
    return res.status === 204 ? null : res.json();
  };
  const load = () => request(`?status=${status === 'closed' ? 'closed' : 'open'}${group && `&group=${group}`}`).then((d) => { setData({ ...d, view: status + group }); setError(''); }).catch((e) => setError(e.message));

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, group]);

  const judge = (alert, verdict) => request(`/${alert.id}`, { method: 'PATCH', body: { verdict } }).then(load).catch((e) => setError(e.message));
  const alerts = data?.view === status + group ? data.alerts : null;
  const except = (values) => {
    setDraft(values);
    setStatus('config');
  };

  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={BellRing} title="Alertas" subtitle="Links acima do normal e indícios de ataque no tráfego">
        {status !== 'config' && <Segmented options={[{ value: '', label: 'Todos' }, { value: 'traffic', label: 'Links' }, { value: 'security', label: 'Segurança' }, { value: 'wifi', label: 'Wi-Fi' }]} value={group} onChange={setGroup} />}
        <Segmented
          options={[{ value: 'open', label: `Abertos${data ? ` ${data.open_count}` : ''}` }, { value: 'closed', label: 'Encerrados' }, { value: 'config', label: 'Configuração' }]}
          value={status}
          onChange={(v) => {
            setDraft(null);
            setStatus(v);
          }}
        />
      </PageHeader>
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {data && !data.enabled && <p className="text-xs text-amber-700 dark:text-amber-400">A detecção de tráfego anormal nos links está desativada na configuração.</p>}
      {data && !['security', 'wifi'].includes(group) && status !== 'closed' && <Learning learning={data.learning} />}
      {status === 'config' ? (
        <>
          <SecurityRules request={request} isAdmin={isAdmin} draft={draft} />
          <Calendar request={request} switches={switches} isAdmin={isAdmin} />
          <Settings request={request} isAdmin={isAdmin} onSaved={load} />
        </>
      ) : !alerts ? (
        <div className={`${CARD} h-28 animate-pulse`} />
      ) : alerts.length === 0 ? (
        <div className={`${CARD} p-6 flex items-center gap-3 text-sm`}>
          <ShieldCheck className="w-5 h-5 text-emerald-500" />
          {status === 'open' ? 'Nenhum alerta aberto agora.' : 'Nenhum alerta encerrado ainda.'}
        </div>
      ) : (
        alerts.map((a, i) => {
          const open = expanded == null ? i === 0 && status === 'open' : expanded === a.id;
          const Card = a.kind === 'traffic' ? AlertCard : a.kind === 'wifi-ap-down' ? ApCard : SecurityCard;
          return (
            <Card
              key={a.id}
              alert={a}
              expanded={open}
              onToggle={() => setExpanded(open ? 0 : a.id)}
              onUsage={onUsage}
              onJudge={judge}
              onExcept={except}
              authFetch={authFetch}
              isAdmin={isAdmin}
            />
          );
        })
      )}
    </div>
  );
}
