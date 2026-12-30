import React, { Fragment, useEffect, useState } from 'react';
import { Check, ChevronDown, CircleHelp, Hourglass, Pencil, RefreshCw, ShieldCheck, Trash2, TriangleAlert, Wifi, WifiOff } from 'lucide-react';
import { Legend, TimeSeries, formatNumber } from './charts';
import { errorText } from './errors';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const MUTED = 'text-slate-500 dark:text-slate-400';
const TONE = { good: 'text-emerald-700 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: MUTED };
const STATE = {
  online: [Check, 'good', 'No ar'],
  offline: [WifiOff, 'bad', 'Fora do ar'],
  updating: [Hourglass, 'warn', 'Atualizando ou configurando'],
  isolated: [TriangleAlert, 'warn', 'Isolado'],
  disabled: [CircleHelp, 'muted', 'Desativado'],
  other: [CircleHelp, 'warn', 'Estado não reconhecido'],
  unknown: [CircleHelp, 'muted', 'Desconhecido'],
};
const BAND_COLOR = { '2.4': 'var(--viz-1)', 5: 'var(--viz-2)', 6: 'var(--viz-4)' };
const when = (v) => (v ? new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'nunca');
const pct = (v) => (v == null ? '–' : `${formatNumber(v, 0)}%`);
const span = (s) => (s == null ? '–' : s >= 86400 ? `${Math.floor(s / 86400)} d` : s >= 3600 ? `${Math.floor(s / 3600)} h` : `${Math.floor(s / 60)} min`);

const State = ({ value }) => {
  const [Icon, tone, label] = STATE[value] || STATE.other;
  return <span className={`inline-flex items-center gap-1.5 font-semibold ${TONE[tone]}`}><Icon className="w-3.5 h-3.5 shrink-0" />{label}</span>;
};
const Failure = ({ children }) => (children ? <p role="alert" className="flex items-start gap-1.5 text-xs text-rose-600 dark:text-rose-400"><TriangleAlert className="w-3.5 h-3.5 mt-px shrink-0" />{children}</p> : null);
const Head = ({ cells }) => <thead className={`text-[11px] ${MUTED}`}><tr className="border-b border-slate-200 dark:border-slate-700 text-left">{cells.map((c, i) => <th key={i} className="pb-2 pr-3 font-medium">{c}</th>)}</tr></thead>;

function ApDetail({ ap, request }) {
  const [hours, setHours] = useState(24);
  const [metric, setMetric] = useState('busy');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    request(`/aps/${ap.id}/history?hours=${hours}`).then((d) => alive && (setData(d), setError(''))).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ap.id, hours]);
  return (
    <div className="py-4 space-y-5">
      {ap.problems.length > 0 && <p className={`text-xs ${TONE.warn}`}>{ap.problems.join('; ')}.</p>}
      <dl className="flex flex-wrap gap-x-8 gap-y-2 text-xs">
        {[['MAC', ap.mac], ['Firmware', ap.version], ['Ligado há', span(ap.uptime)], ['CPU', pct(ap.cpu_pct)], ['Memória', pct(ap.mem_pct)], ['Satisfação', pct(ap.satisfaction)], ['Controlador', ap.controller]].map(([k, v]) => <div key={k}><dt className={MUTED}>{k}</dt><dd className="font-semibold">{v || '–'}</dd></div>)}
      </dl>
      {ap.radios.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] text-xs tabular-nums">
            <Head cells={['Rádio', 'Canal', 'Largura', 'Clientes', 'Canal ocupado', 'Retransmissões']} />
            <tbody>
              {ap.radios.map((r) => (
                <tr key={r.band}><td className="py-1.5 pr-3 font-semibold">{r.band.replace('.', ',')} GHz</td><td className="pr-3">{r.channel ?? '–'}</td><td className="pr-3">{r.width ? `${r.width} MHz` : '–'}</td><td className="pr-3">{r.clients ?? '–'}</td><td className="pr-3">{pct(r.busy_pct)}</td><td>{pct(r.retries_pct)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div>
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <Segmented options={[{ value: 'busy', label: 'Canal ocupado' }, { value: 'retries', label: 'Retransmissões' }, { value: 'clients', label: 'Clientes' }]} value={metric} onChange={setMetric} />
          <Segmented options={[{ value: 24, label: '24 h' }, { value: 168, label: '7 dias' }, { value: 720, label: '30 dias' }]} value={hours} onChange={setHours} />
        </div>
        <Failure>{error}</Failure>
        {data && (data.bands.length ? (
          <>
          <Legend items={data.bands.map((b) => ({ label: `${b.replace('.', ',')} GHz`, color: BAND_COLOR[b] }))} />
          <TimeSeries key={metric} data={data.series} bucketSeconds={data.bucket_seconds} height={180} unit={metric === 'clients' ? '' : '%'} lines={data.bands.map((b) => ({ key: `${metric}_${b}`, label: `${b.replace('.', ',')} GHz`, color: BAND_COLOR[b] }))} />
          </>
        ) : <p className={`text-xs ${MUTED}`}>Sem medições neste período.</p>)}
      </div>
    </div>
  );
}

function Aps({ data, request, onOpenSwitch }) {
  const [filter, setFilter] = useState('all');
  const [text, setText] = useState('');
  const [open, setOpen] = useState(null);
  const wanted = text.trim().toLowerCase();
  const rows = data.aps
    .filter((a) => (filter === 'all' || (filter === 'offline' ? a.state !== 'online' : a.problems.length > 0)) && [a.name, a.ip, a.mac, a.site, a.model, a.switch_name].some((v) => v?.toLowerCase().includes(wanted)))
    .sort((a, b) => (a.state === 'online') - (b.state === 'online') || b.problems.length - a.problems.length || a.name.localeCompare(b.name));
  return (
    <Panel
      title="Pontos de acesso"
      hint="Os que precisam de atenção vêm primeiro"
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Segmented options={[{ value: 'all', label: 'Todos' }, { value: 'offline', label: 'Fora do normal' }, { value: 'problems', label: 'Com problemas' }]} value={filter} onChange={setFilter} />
          <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Nome, IP, MAC ou local" aria-label="Buscar AP" className={`${INPUT} w-48`} />
        </div>
      }
    >
      {!rows.length ? <p className={`text-xs ${MUTED}`}>{data.aps.length ? 'Nenhum AP com este filtro.' : 'Nenhum AP lido ainda.'}</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[860px] text-xs tabular-nums">
            <Head cells={['AP', 'Estado', 'Ligado em', 'Clientes', 'Canal ocupado', '']} />
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {rows.map((a) => (
                <Fragment key={a.id}>
                  <tr>
                    <td className="py-2.5 pr-3"><b>{a.name}</b><span className={`block ${MUTED}`}>{[a.site, a.model].filter(Boolean).join(', ')}{a.ip && <>, <span className="font-mono">{a.ip}</span></>}</span></td>
                    <td className="py-2.5 pr-3"><State value={a.state} />{a.state === 'offline' && <span className={`block ${MUTED}`}>desde {when(a.offline_since)}</span>}{a.problems.length > 0 && <span className={`block ${TONE.warn}`}>{a.problems.length === 1 ? '1 problema' : `${a.problems.length} problemas`}</span>}</td>
                    <td className="py-2.5 pr-3">
                      {a.mesh ? <>Sem fio{a.parent && `, por ${a.parent}`}</> : a.switch_id ? (
                        <><button onClick={() => onOpenSwitch(a.switch_id)} className="font-semibold text-emerald-700 dark:text-emerald-400 hover:underline">{a.switch_name}</button><span className={`block font-mono ${MUTED}`}>{a.switch_port}</span></>
                      ) : <span className={MUTED} title="O MAC do AP não apareceu na coleta dos switches">Porta não encontrada</span>}
                    </td>
                    <td className="py-2.5 pr-3">{a.state === 'online' ? a.clients ?? '–' : '–'}</td>
                    <td className="py-2.5 pr-3">{a.radios.length ? a.radios.map((r) => <span key={r.band} className="block">{r.band.replace('.', ',')} GHz: {pct(r.busy_pct)}</span>) : '–'}</td>
                    <td className="py-2.5 text-right"><button onClick={() => setOpen(open === a.id ? null : a.id)} aria-expanded={open === a.id} aria-label={`Detalhes de ${a.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><ChevronDown className={`w-4 h-4 transition ${open === a.id ? 'rotate-180' : ''}`} /></button></td>
                  </tr>
                  {open === a.id && <tr><td colSpan={6}><ApDetail ap={a} request={request} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

function Clients({ data, request }) {
  const [text, setText] = useState('');
  const [found, setFound] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    const timer = setTimeout(() => request(`/clients?q=${encodeURIComponent(text)}`).then((d) => alive && (setFound(d), setError(''))).catch((e) => alive && setError(e.message)), 300);
    return () => { alive = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, data]);
  const limit = data.settings.weak_signal_dbm;
  const stale = data.controllers.filter((c) => !c.fresh);
  return (
    <Panel title="Clientes conectados" hint="Os de sinal mais fraco vêm primeiro. Só a última leitura é guardada." action={<input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Nome, IP, MAC, rede ou AP" aria-label="Buscar cliente" className={`${INPUT} w-56`} />}>
      {stale.length > 0 && <p className={`mb-3 text-xs ${TONE.warn}`}>Sem leitura recente de {stale.map((c) => `${c.name} (última: ${when(c.last_ok_at)})`).join(', ')}. Os clientes dele podem ter mudado.</p>}
      <Failure>{error}</Failure>
      {!found?.clients.length ? <p className={`text-xs ${MUTED}`}>{found ? 'Nenhum cliente encontrado.' : 'Carregando…'}</p> : (
        <>
          <div className="overflow-x-auto max-h-[560px]">
            <table className="w-full min-w-[760px] text-xs tabular-nums">
              <Head cells={['Cliente', 'AP', 'Rede', 'Rádio', 'Sinal', 'Conectado há']} />
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                {found.clients.map((c) => (
                  <tr key={c.id}>
                    <td className="py-2 pr-3"><b>{c.name || 'Sem nome'}</b><span className={`block font-mono ${MUTED}`}>{[c.ip, c.mac].filter(Boolean).join(', ')}</span></td>
                    <td className="py-2 pr-3">{c.ap}</td>
                    <td className="py-2 pr-3">{c.ssid || '–'}{c.vlan && <span className={`block ${MUTED}`}>VLAN {c.vlan}</span>}</td>
                    <td className="py-2 pr-3">{c.band ? `${c.band.replace('.', ',')} GHz` : '–'}{c.channel && <span className={`block ${MUTED}`}>canal {c.channel}</span>}</td>
                    <td className={`py-2 pr-3 ${c.signal != null && c.signal <= limit ? `font-semibold ${TONE.warn}` : ''}`}>{c.signal == null ? '–' : `${c.signal} dBm`}{c.signal != null && c.signal <= limit && <span className="block">fraco</span>}</td>
                    <td className="py-2">{span(c.uptime)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {found.total > found.clients.length && <p className={`mt-3 text-[11px] ${MUTED}`}>Mostrando {found.clients.length} de {found.total}. Use a busca para achar os outros.</p>}
        </>
      )}
    </Panel>
  );
}

const NEW = { name: '', host: '', port: 8443, username: '', password: '', enabled: true };

function Controllers({ rows, isAdmin, run, busy }) {
  const [form, setForm] = useState(null);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const save = async (e) => {
    e.preventDefault();
    const { id, ...body } = form;
    if (await run(id ? `/controllers/${id}` : '/controllers', { method: id ? 'PUT' : 'POST', body: { ...body, port: Number(body.port), password: body.password || null } })) setForm(null);
  };
  const field = (key, label, props) => <label className="text-xs font-semibold">{label}<input required value={form[key]} onChange={set(key)} {...props} className={`${INPUT} block w-full mt-1.5 font-normal`} /></label>;
  return (
    <Panel title="Controladores UniFi" hint="A aplicação só lê: além de entrar e sair, não envia nenhum comando." action={isAdmin && !form && <button onClick={() => setForm(NEW)} className={BTN.primary}>Adicionar controlador</button>}>
      {!rows.length && !form && <p className={`text-xs ${MUTED}`}>Nenhum controlador cadastrado.</p>}
      <ul className="divide-y divide-slate-100 dark:divide-slate-700/60">
        {rows.map((c) => (
          <li key={c.id} className="py-3 first:pt-0 flex flex-wrap items-start justify-between gap-3 text-xs">
            <div className="min-w-0 space-y-1">
              <p><b>{c.name}</b> <span className={`font-mono ${MUTED}`}>{c.host}:{c.port}</span>{c.version && <span className={MUTED}>, versão {c.version}</span>}</p>
              <p className={c.fresh && !c.last_error ? TONE.good : c.enabled ? TONE.warn : MUTED}>{!c.enabled ? 'Coleta desligada' : c.demo ? 'Demonstração' : c.fresh ? 'Lendo' : 'Sem leitura'}, última leitura {when(c.last_ok_at)}</p>
              <Failure>{c.last_error}</Failure>
              {c.paused && <p className={TONE.warn}>A coleta está parada para não bloquear o usuário. Corrija a senha ou clique em Coletar agora.</p>}
              {c.read_only === false && <p className={TONE.warn}>Este usuário pode alterar o controlador. Troque por um só de leitura (View Only).</p>}
              {!c.clients_read && <p className={TONE.warn}>A lista de clientes não pôde ser lida.</p>}
              {c.fingerprint && <p className={`flex items-start gap-1.5 ${MUTED}`}><ShieldCheck className="w-3.5 h-3.5 shrink-0" /><span className="font-mono text-[10px] break-all">SHA-256 {c.fingerprint}</span></p>}
            </div>
            {isAdmin && !c.demo && (
              <div className="flex flex-wrap items-center gap-1">
                {c.last_error?.includes('certificado') && <button disabled={busy} onClick={() => window.confirm('Aceitar o novo certificado? A senha será enviada a este servidor.') && run(`/controllers/${c.id}/accept-certificate`, { method: 'POST' })} className={BTN.secondary}>Aceitar certificado</button>}
                {c.enabled && <button disabled={busy} onClick={() => run(`/controllers/${c.id}/collect`, { method: 'POST' })} className={BTN.ghost}><RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />Coletar agora</button>}
                <button onClick={() => setForm({ id: c.id, name: c.name, host: c.host, port: c.port, username: c.username, password: '', enabled: c.enabled })} aria-label={`Editar ${c.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                <button disabled={busy} onClick={() => window.confirm(`Remover ${c.name}, os APs dele e o histórico?`) && run(`/controllers/${c.id}`, { method: 'DELETE' })} aria-label={`Remover ${c.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {form && (
        <form onSubmit={save} className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-700/60 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {field('name', 'Nome', { maxLength: 120 })}
            {field('host', 'IP ou nome do servidor', { maxLength: 255, placeholder: '10.0.0.5' })}
            <label className="text-xs font-semibold">Porta<input required type="number" min="1" max="65535" value={form.port} onChange={set('port')} className={`${INPUT} block w-full mt-1.5 font-normal`} /><span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>8443 no UniFi Network, 11443 no UniFi OS Server</span></label>
            {field('username', 'Usuário', { maxLength: 120, autoComplete: 'off' })}
            {field('password', 'Senha', { type: 'password', maxLength: 300, autoComplete: 'new-password', required: !form.id, placeholder: form.id ? 'manter a atual' : '' })}
          </div>
          <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={form.enabled} onChange={set('enabled')} className="w-4 h-4 accent-emerald-600" />Coletar automaticamente</label>
          <p className={`text-[11px] ${MUTED}`}>No UniFi, crie um usuário local, sem conta na nuvem e só de leitura (View Only), com senha exclusiva. A senha fica cifrada no banco.</p>
          <div className="flex items-center gap-2"><button disabled={busy} className={BTN.primary}>{busy ? 'Conectando…' : 'Salvar e testar'}</button><button type="button" onClick={() => setForm(null)} className={BTN.ghost}>Cancelar</button></div>
        </form>
      )}
    </Panel>
  );
}

const LIMITS = [
  ['interval_seconds', 'Ler a cada (segundos)', 30, 3600],
  ['offline_minutes', 'Avisar AP fora do ar após (minutos)', 0, 1440],
  ['busy_pct', 'Canal ocupado acima de (%)', 1, 100, 'Média da última hora'],
  ['retries_pct', 'Retransmissões acima de (%)', 1, 100, 'Média da última hora'],
  ['max_clients', 'Clientes por AP acima de', 1, 1000, 'Média da última hora'],
  ['weak_signal_dbm', 'Sinal fraco a partir de (dBm)', -100, -30, 'Quanto mais negativo, mais fraco'],
  ['weak_clients', 'Clientes com sinal fraco para avisar', 1, 1000],
];

function Limits({ values, isAdmin, run }) {
  const [form, setForm] = useState(values);
  const [saved, setSaved] = useState(false);
  const change = (key, value) => { setSaved(false); setForm({ ...form, [key]: value }); };
  const save = async (e) => {
    e.preventDefault();
    setSaved(await run('/settings', { method: 'PUT', body: { ...Object.fromEntries(LIMITS.map(([k]) => [k, Number(form[k])])), offline_severity: form.offline_severity } }));
  };
  return (
    <Panel title="Limites e avisos">
      <form onSubmit={save}>
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {LIMITS.map(([key, label, min, max, hint]) => <label key={key} className="text-xs font-semibold">{label}<input required type="number" min={min} max={max} value={form[key]} onChange={(e) => change(key, e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`} />{hint && <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>}</label>)}
          <label className="text-xs font-semibold">Gravidade do AP fora do ar<select value={form.offline_severity} onChange={(e) => change('offline_severity', e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`}><option value="warning">Atenção</option><option value="critical">Crítico</option></select></label>
        </fieldset>
        {isAdmin && <div className="mt-4 flex items-center gap-3"><button className={BTN.primary}>Salvar limites</button>{saved && <span role="status" className={`text-xs ${MUTED}`}>Salvo</span>}</div>}
      </form>
    </Panel>
  );
}

export default function WifiView({ authFetch, isAdmin, onOpenSwitch }) {
  const [tab, setTab] = useState('aps');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/wifi${path}`, { ...options, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) throw new Error(await errorText(res, 'Não foi possível concluir. Tente novamente.'));
    return res.json();
  };
  const run = async (path, options) => {
    if (options) setBusy(true);
    try {
      setData(await request(path, options));
      setError('');
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      if (options) setBusy(false);
    }
  };
  useEffect(() => {
    run('');
    const timer = setInterval(() => run(''), 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const t = data?.totals;
  const failing = data?.controllers.filter((c) => c.enabled && c.last_error) || [];
  return (
    <div className="space-y-6 animate-view">
      <PageHeader icon={Wifi} title="Wi-Fi" subtitle="Pontos de acesso UniFi, onde cada um está ligado e a qualidade do sinal">
        <Segmented options={[{ value: 'aps', label: 'APs' }, { value: 'clients', label: 'Clientes' }, { value: 'config', label: 'Configuração' }]} value={tab} onChange={setTab} />
      </PageHeader>
      <Failure>{error}</Failure>
      {tab !== 'config' && failing.map((c) => <Failure key={c.id}>{c.name}: {c.last_error}</Failure>)}
      {data && tab === 'aps' && (data.controllers.length ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatPill label="APs no ar" value={`${t.online} de ${t.aps}`} note={t.unknown > 0 && `${t.unknown} sem leitura recente`} />
            <StatPill label="Fora do ar" value={t.offline} accent={t.offline ? TONE.bad : undefined} />
            <StatPill label="Com problemas" value={t.with_problems} accent={t.with_problems ? TONE.warn : undefined} />
            <StatPill label="Clientes" value={formatNumber(t.clients, 0)} />
          </div>
          <Aps data={data} request={request} onOpenSwitch={onOpenSwitch} />
        </>
      ) : (
        <div className={`${CARD} p-5 text-sm`}>
          <p className="font-semibold">Nenhum controlador UniFi cadastrado.</p>
          <p className={`mt-1 text-xs ${MUTED}`}>{isAdmin ? 'Cadastre o servidor do UniFi com um usuário só de leitura.' : 'Peça ao administrador para cadastrar.'}</p>
          {isAdmin && <button onClick={() => setTab('config')} className={`${BTN.primary} mt-4`}>Configurar</button>}
        </div>
      ))}
      {data && tab === 'clients' && <Clients data={data} request={request} />}
      {data && tab === 'config' && <><Controllers rows={data.controllers} isAdmin={isAdmin} run={run} busy={busy} /><Limits values={data.settings} isAdmin={isAdmin} run={run} /></>}
    </div>
  );
}
