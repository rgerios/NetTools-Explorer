import React, { useEffect, useState } from 'react';
import { AlertTriangle, Check, CircleHelp, Pencil, RadioTower, Star, Trash2, VolumeX, X } from 'lucide-react';
import LinkChart from './LinkChart';
import { AppRules, DnsNames } from './NamesPanels';
import { formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const PERIODS = [
  { value: 1, label: '1h' },
  { value: 6, label: '6h' },
  { value: 24, label: '24h' },
];
const ROLES = { access: 'Acesso', internal: 'Entre switches monitorados', edge: 'Saída da área monitorada' };
const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs';
const HEAD = 'pb-2 pr-3 font-medium';

const when = (value) => (value ? new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'nunca');
const int = (v) => formatNumber(v, 0);
const EMPTY = { cidr: '', name: '', site_id: '', critical: false, vlan: '' };

function rate(bps) {
  if (bps == null) return '–';
  if (bps >= 1e9) return `${formatNumber(bps / 1e9, 2)} Gbit/s`;
  if (bps >= 1e6) return `${formatNumber(bps / 1e6, 1)} Mbit/s`;
  return `${formatNumber(bps / 1e3, 0)} kbit/s`;
}

function State({ icon: Icon, tone, children }) {
  const color = { good: 'text-emerald-600 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: 'text-slate-500 dark:text-slate-400' }[tone];
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold whitespace-nowrap ${color}`}>
      <Icon className="w-3.5 h-3.5 shrink-0" />
      {children}
    </span>
  );
}

const EXPORTER_STATE = {
  ok: <State icon={Check} tone="good">Recebendo</State>,
  silent: <State icon={VolumeX} tone="bad">Silencioso</State>,
  pending: <State icon={AlertTriangle} tone="warn">Aguardando autorização</State>,
  blocked: <State icon={X} tone="muted">Bloqueado</State>,
};

function CheckResult({ check }) {
  if (check.result === 'no-counters') return <State icon={CircleHelp} tone="muted">Sem contadores</State>;
  if (check.result === 'few-samples') return <State icon={CircleHelp} tone="muted">Poucas amostras</State>;
  const diff = `${check.diff_pct > 0 ? '+' : ''}${formatNumber(check.diff_pct, 1)}%`;
  return (
    <span title={`A amostragem e o horário das leituras explicam até ±${formatNumber(check.margin_pct, 0)}%`}>
      {check.result === 'ok' ? <State icon={Check} tone="good">{diff}</State> : <State icon={AlertTriangle} tone="warn">{diff}</State>}
      <span className="block text-[11px] text-slate-500 dark:text-slate-400">margem ±{formatNumber(check.margin_pct, 0)}%</span>
    </span>
  );
}

function Exporters({ rows, isAdmin, switches, onAuthorize, onLink }) {
  return (
    <Panel title="Switches exportadores" hint="Perda e amostras das últimas 24 horas">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-xs tabular-nums">
          <thead className="text-[11px] text-slate-500 dark:text-slate-400">
            <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
              <th className={HEAD}>Exportador</th>
              <th className={HEAD}>Situação</th>
              <th className={HEAD}>Último dado</th>
              <th className={`${HEAD} text-right`}>Amostragem</th>
              <th className={`${HEAD} text-right`}>Datagramas perdidos</th>
              <th className={`${HEAD} text-right`}>Amostras / contadores</th>
              {isAdmin && <th className="pb-2" />}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
            {rows.map((e) => (
              <tr key={e.id}>
                <td className="py-2.5 pr-3">
                  {isAdmin && !e.registered ? (
                    <select
                      value={e.switch_id || ''}
                      onChange={(x) => onLink(e, x.target.value ? Number(x.target.value) : null)}
                      aria-label={`Switch de ${e.agent_ip}`}
                      className={`${INPUT} !py-1.5 max-w-[220px] font-semibold`}
                    >
                      <option value="">Qual é o switch?</option>
                      {switches.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                    </select>
                  ) : (
                    <span className="font-semibold">{e.switch_name || 'Não identificado'}</span>
                  )}
                  <span className="block font-mono text-slate-500 dark:text-slate-400">{e.agent_ip}</span>
                </td>
                <td className="py-2.5 pr-3">{EXPORTER_STATE[e.status]}</td>
                <td className="py-2.5 pr-3 text-slate-600 dark:text-slate-300">{when(e.last_seen)}</td>
                <td className="py-2.5 pr-3 text-right">{e.sampling_rate ? `1:${int(e.sampling_rate)}` : '–'}</td>
                <td className="py-2.5 pr-3 text-right">
                  {e.accepted ? (
                    <>
                      <span className={e.lost_pct >= 1 ? 'font-semibold text-amber-700 dark:text-amber-400' : 'font-semibold'}>{formatNumber(e.lost_pct, 1)}%</span>
                      {(e.agent_drops > 0 || e.restarts > 0) && (
                        <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                          {[e.agent_drops > 0 && `${int(e.agent_drops)} descartadas no switch`, e.restarts > 0 && `${e.restarts} ${e.restarts === 1 ? 'reinício' : 'reinícios'}`].filter(Boolean).join(', ')}
                        </span>
                      )}
                    </>
                  ) : (
                    '–'
                  )}
                </td>
                <td className="py-2.5 pr-3 text-right">
                  {int(e.flow_samples)} / {e.accepted && e.counter_samples === 0 ? <span className="font-semibold text-amber-700 dark:text-amber-400">nenhum</span> : int(e.counter_samples)}
                </td>
                {isAdmin && (
                  <td className="py-2.5 text-right">
                    <button onClick={() => onAuthorize(e, !e.accepted)} className={`${e.accepted ? BTN.ghost : BTN.secondary} !py-1.5`}>
                      {e.accepted ? 'Bloquear' : 'Autorizar'}
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.some((e) => !e.switch_id) && (
        <p className="mt-4 text-xs text-amber-700 dark:text-amber-300">
          Há sFlow de um endereço que não é o do cadastro de nenhum switch. {isAdmin ? 'Escolha' : 'Peça a um administrador para escolher'} o switch na coluna Exportador, para que as interfaces apareçam com o nome delas.
        </p>
      )}
    </Panel>
  );
}

function InterfaceName({ item, isAdmin, selected, onSelect, onSave }) {
  const [draft, setDraft] = useState(null);
  if (draft != null) {
    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSave({ name: draft });
          setDraft(null);
        }}
        className="flex items-center gap-1"
      >
        <input autoFocus value={draft} maxLength={64} onChange={(e) => setDraft(e.target.value)} aria-label="Nome da interface" placeholder="Vazio = automático" className={`${INPUT} w-36 !py-1`} />
        <button aria-label="Salvar nome" className="p-1 text-emerald-600"><Check className="w-4 h-4" /></button>
        <button type="button" aria-label="Cancelar" onClick={() => setDraft(null)} className="p-1 text-slate-400"><X className="w-4 h-4" /></button>
      </form>
    );
  }
  return (
    <div className="flex items-center gap-1.5">
      <button onClick={onSelect} aria-pressed={selected} className={`font-semibold hover:underline ${selected ? 'text-emerald-600 dark:text-emerald-400' : ''}`}>
        {item.name || `Interface ${item.if_index}`}
      </button>
      {isAdmin && (
        <button onClick={() => setDraft(item.name || '')} aria-label={`Renomear ${item.name || item.if_index}`} className="p-0.5 text-slate-400 hover:text-emerald-600">
          <Pencil className="w-3 h-3" />
        </button>
      )}
    </div>
  );
}

const NAME_SOURCE = { snmp: 'nome lido por SNMP', order: 'nome deduzido pela sequência das portas', mac: 'nome achado pela tabela MAC', sflow: 'nome enviado pelo switch', manual: 'nome definido aqui' };

function Interfaces({ rows, period, onPeriod, isAdmin, selected, onSelect, onSave }) {
  const [agent, setAgent] = useState('');
  const agents = [...new Map(rows.map((r) => [r.agent_ip, r.switch_name || r.agent_ip]))];
  const shown = rows.filter((r) => !agent || r.agent_ip === agent);
  return (
    <Panel
      title="Contador x estimativa por interface"
      hint="O contador é o volume real. A estimativa vem das amostras e deve ficar dentro da margem."
      action={
        <div className="flex flex-wrap items-center gap-2">
          <select value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Filtrar por switch" className={`${INPUT} font-semibold`}>
            <option value="">Todos os switches</option>
            {agents.map(([ip, name]) => (
              <option key={ip} value={ip}>{name}</option>
            ))}
          </select>
          <Segmented options={PERIODS} value={period} onChange={onPeriod} />
        </div>
      }
    >
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Nenhuma interface ainda. Elas aparecem até dois minutos depois do primeiro sFlow recebido.
        </p>
      ) : (
        <div className="overflow-auto max-h-[560px]">
          <table className="w-full min-w-[980px] text-xs tabular-nums">
            <thead className="text-[11px] text-slate-500 dark:text-slate-400 sticky top-0 z-10 bg-white dark:bg-slate-800">
              <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                <th className={HEAD}>Interface</th>
                <th className={HEAD}>Função</th>
                <th className={`${HEAD} text-right`}>Entrada (contador)</th>
                <th className={`${HEAD} text-right`}>Entrada (estimada)</th>
                <th className={HEAD}>Diferença</th>
                <th className={`${HEAD} text-right`}>Saída (contador)</th>
                <th className={`${HEAD} text-right`}>Pico de uso</th>
                <th className={`${HEAD} text-right`}>Erros / descartes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {shown.map((i) => (
                <tr key={i.id}>
                  <td className="py-2.5 pr-3">
                    <InterfaceName item={i} isAdmin={isAdmin} selected={selected === i.id} onSelect={() => onSelect(i.id)} onSave={(body) => onSave(i, body)} />
                    <span className="block text-[11px] text-slate-500 dark:text-slate-400" title={NAME_SOURCE[i.name_source] || 'número interno do switch; o nome ainda não foi descoberto'}>
                      {i.switch_name || i.agent_ip}, {i.speed_bps ? rate(i.speed_bps).replace(',00', '').replace(',0', '') : 'velocidade desconhecida'}
                      {i.oper_up === false && ', desligada'}
                      {i.name_source === 'order' && ', nome deduzido'}
                    </span>
                  </td>
                  <td className="py-2.5 pr-3">
                    {isAdmin ? (
                      <select
                        value={i.role_manual || ''}
                        onChange={(e) => onSave(i, { role: e.target.value || null })}
                        aria-label={`Função de ${i.name || i.if_index}`}
                        className={`${INPUT} !py-1.5 max-w-[190px]`}
                      >
                        <option value="">Automática{i.role_auto ? `: ${ROLES[i.role_auto]}` : ''}</option>
                        {Object.entries(ROLES).map(([value, label]) => (
                          <option key={value} value={value}>{label}</option>
                        ))}
                      </select>
                    ) : (
                      ROLES[i.role] || 'Não identificada'
                    )}
                  </td>
                  <td className="py-2.5 pr-3 text-right font-semibold">{rate(i.in_bps)}</td>
                  <td className="py-2.5 pr-3 text-right">{i.in_bps == null ? '–' : rate(i.est_in_bps)}</td>
                  <td className="py-2.5 pr-3"><CheckResult check={i.check} /></td>
                  <td className="py-2.5 pr-3 text-right">{rate(i.out_bps)}</td>
                  <td className="py-2.5 pr-3 text-right">{i.peak_pct == null ? '–' : `${formatNumber(i.peak_pct, 0)}%`}</td>
                  <td className="py-2.5 pr-3 text-right">{int(i.errors)} / {int(i.discards)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 text-xs text-slate-500 dark:text-slate-400">
        Links entre switches monitorados ficam fora dos totais do Tráfego, para que cada pacote conte uma vez só. Mudar a função vale para os dados recebidos a partir de agora.
      </p>
    </Panel>
  );
}

function Networks({ request, isAdmin, sites }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState('');

  const load = () => request('/networks').then(setRows).catch(() => setError('Não foi possível carregar as redes.'));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = async (path, options) => {
    try {
      await request(path, options);
      setError('');
      load();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  const save = async (e) => {
    e.preventDefault();
    const { id, ...fields } = form;
    const body = { ...fields, site_id: fields.site_id ? Number(fields.site_id) : null, vlan: fields.vlan ? Number(fields.vlan) : null };
    if (await run(id ? `/networks/${id}` : '/networks', { method: id ? 'PUT' : 'POST', body })) setForm(EMPTY);
  };

  return (
    <Panel title="Redes e ativos conhecidos" hint="Dão nome aos IPs na tela de Tráfego. Para um único servidor, use /32.">
      {isAdmin && (
        <form onSubmit={save} className="flex flex-wrap items-center gap-2 mb-4">
          <input required value={form.cidr} onChange={(e) => setForm({ ...form, cidr: e.target.value })} placeholder="10.0.0.0/24" aria-label="Rede" className={`${INPUT} font-mono w-40`} />
          <input required value={form.name} maxLength={120} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Nome" aria-label="Nome da rede" className={`${INPUT} w-52`} />
          <select value={form.site_id} onChange={(e) => setForm({ ...form, site_id: e.target.value })} aria-label="Localidade" className={INPUT}>
            <option value="">Sem localidade</option>
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <input type="number" min="1" max="4094" value={form.vlan} onChange={(e) => setForm({ ...form, vlan: e.target.value })} placeholder="VLAN" title="Opcional. Usada em Dependências quando a rede fica em um switch sem sFlow" aria-label="VLAN da rede" className={`${INPUT} w-24`} />
          <label className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" checked={form.critical} onChange={(e) => setForm({ ...form, critical: e.target.checked })} className="w-4 h-4 accent-emerald-600" />
            Crítico
          </label>
          <button className={BTN.primary}>{form.id ? 'Salvar' : 'Adicionar'}</button>
          {form.id && <button type="button" onClick={() => setForm(EMPTY)} className={BTN.ghost}>Cancelar</button>}
        </form>
      )}
      {error && <p role="alert" className="mb-3 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400">Nenhuma rede cadastrada.</p>
      ) : (
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((n) => (
            <li key={n.id} className="py-2.5 flex items-center gap-3">
              <span className="font-semibold">{n.name}</span>
              <span className="font-mono text-slate-500 dark:text-slate-400">{n.cidr}</span>
              {n.site_id && <span className="text-slate-500 dark:text-slate-400">{sites.find((s) => s.id === n.site_id)?.name}</span>}
              {n.vlan && <span className="text-slate-500 dark:text-slate-400">VLAN {n.vlan}</span>}
              {n.critical && <State icon={Star} tone="warn">Crítico</State>}
              {isAdmin && (
                <span className="ml-auto flex gap-1">
                  <button onClick={() => setForm({ ...n, site_id: n.site_id || '', vlan: n.vlan || '' })} aria-label={`Editar ${n.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                  <button
                    onClick={() => window.confirm(`Remover ${n.name}?`) && run(`/networks/${n.id}`, { method: 'DELETE' })}
                    aria-label={`Remover ${n.name}`}
                    className="p-1.5 text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export default function SflowView({ authFetch, isAdmin, sites, switches, onUsage }) {
  const [hours, setHours] = useState(1);
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState('');

  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/sflow${path}`, {
      ...options,
      ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(Array.isArray(detail) ? detail[0].msg.replace('Value error, ', '') : detail || 'Não foi possível concluir.');
    }
    return res.status === 204 ? null : res.json();
  };
  const load = () => request(`/health?hours=${hours}`).then((d) => {
    setData(d);
    setError('');
  }).catch((e) => setError(e.message));

  useEffect(() => {
    load();
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hours]);

  const change = (path, body) => request(path, { method: 'PATCH', body }).then(load).catch((e) => setError(e.message));

  const accepted = (data?.exporters || []).filter((e) => e.accepted);
  const active = accepted.filter((e) => e.status === 'ok');
  const received = accepted.reduce((n, e) => n + e.datagrams, 0);
  const lost = accepted.reduce((n, e) => n + e.lost, 0);
  const lostPct = received + lost ? (100 * lost) / (received + lost) : 0;
  const compared = (data?.interfaces || []).filter((i) => ['ok', 'off'].includes(i.check.result));
  const off = compared.filter((i) => i.check.result === 'off').length;
  const current = data?.interfaces.find((i) => i.id === selected) || data?.interfaces.find((i) => i.in_bps != null);

  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={RadioTower} title="Coleta sFlow" subtitle="Saúde da coleta e confiança nos números de tráfego" />
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {!data ? (
        <div className={`${CARD} h-56 animate-pulse`} />
      ) : (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
            <StatPill label="Exportadores ativos" value={`${active.length} de ${accepted.length}`} glow="var(--viz-1)" note={`Avisa após ${data.silent_minutes} minutos de silêncio`} />
            <StatPill label="Perda em 24h" value={received ? `${formatNumber(lostPct, 1)}%` : '–'} glow="var(--viz-3)" note={`${int(lost)} datagramas não chegaram`} />
            <StatPill label="Amostras por segundo" value={formatNumber(data.samples_per_second, 1)} glow="var(--viz-4)" note="Média recente, com contadores" />
            <StatPill label="Fora da margem" value={compared.length ? `${off} de ${compared.length}` : '–'} glow="var(--viz-5)" note="Interfaces em que a estimativa não bate com o contador" />
          </div>
          {data.exporters.length > 0 ? (
            <Exporters rows={data.exporters} isAdmin={isAdmin} switches={switches} onLink={(e, switch_id) => change(`/exporters/${e.id}`, { switch_id })} onAuthorize={(e, authorized) => change(`/exporters/${e.id}`, { authorized })} />
          ) : (
            <Panel title="Switches exportadores">
              <p className="text-xs text-slate-500 dark:text-slate-400">Nenhum sFlow recebido ainda. Os comandos para cada switch estão na tela Tráfego.</p>
            </Panel>
          )}
          <Interfaces rows={data.interfaces} period={hours} onPeriod={setHours} isAdmin={isAdmin} selected={current?.id} onSelect={setSelected} onSave={(i, body) => change(`/interfaces/${i.id}`, body)} />
          {current && <LinkChart interfaceId={current.id} name={current.name || `Interface ${current.if_index}`} place={current.switch_name || current.agent_ip} authFetch={authFetch} onUsage={onUsage} />}
          <Networks request={request} isAdmin={isAdmin} sites={sites} />
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
            <AppRules request={request} isAdmin={isAdmin} />
            <DnsNames request={request} isAdmin={isAdmin} />
          </div>
        </>
      )}
    </div>
  );
}
