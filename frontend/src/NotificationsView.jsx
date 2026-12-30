import React, { useEffect, useState } from 'react';
import { BellOff, Check, Pencil, Send, Trash2, TriangleAlert } from 'lucide-react';
import { BTN, PageHeader, Panel } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const MUTED = 'text-slate-500 dark:text-slate-400';
const KINDS = { email: 'E-mail', teams: 'Teams', slack: 'Slack', webhook: 'Webhook' };
const GROUPS = { all: 'Todos os alertas', traffic: 'Só tráfego', security: 'Só segurança', wifi: 'Wi-Fi' };
const HOURS = [[1, '1 hora'], [4, '4 horas'], [24, '1 dia'], [168, '7 dias'], [720, '30 dias']];
const EMPTY = { name: '', kind: 'email', to: '', url: '', key: '', enabled: true, group: 'all', min_severity: 'warning', include_details: false, send_closed: true, send_report: false };
const when = (v) => new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
const Failure = ({ children }) => <p role="alert" className="mt-3 text-xs text-rose-600 dark:text-rose-400">{children}</p>;

function Field({ label, hint, className = '', ...props }) {
  return (
    <label className={`text-xs font-semibold ${className}`}>
      {label}
      <input {...props} className={`${INPUT} block w-full mt-1.5 font-normal`} />
      {hint && <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>}
    </label>
  );
}

function Choice({ label, options, ...props }) {
  return (
    <label className="text-xs font-semibold">
      {label}
      <select {...props} className={`${INPUT} block w-full mt-1.5 font-normal`}>{Object.entries(options).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>
    </label>
  );
}

function Toggle({ label, ...props }) {
  return <label className="flex items-start gap-2 text-xs"><input type="checkbox" {...props} className="w-4 h-4 mt-px accent-emerald-600" />{label}</label>;
}

function Channels({ request }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState('');
  const [tests, setTests] = useState({});
  const load = () => request('/channels').then(setRows).catch((e) => setError(e.message));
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
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });
  const mail = form.kind === 'email';
  const save = async (e) => {
    e.preventDefault();
    const { id, to, url, key, ...rest } = form;
    const body = { ...rest, ...(mail ? { to: to.split(/[\s,;]+/).filter(Boolean) } : { url: url || null, key: key || null }) };
    if (await run(id ? `/channels/${id}` : '/channels', { method: id ? 'PUT' : 'POST', body })) setForm(EMPTY);
  };
  const edit = (c) => setForm({ ...EMPTY, ...Object.fromEntries(Object.keys(EMPTY).filter((k) => k in c).map((k) => [k, c[k]])), id: c.id, to: c.kind === 'email' ? c.target : '' });
  const test = async (c) => {
    setTests({ ...tests, [c.id]: 'busy' });
    const result = await request(`/channels/${c.id}/test`, { method: 'POST' }).then(() => 'ok').catch((e) => e.message);
    setTests((t) => ({ ...t, [c.id]: result }));
  };
  return (
    <Panel title="Canais" hint="Cada canal recebe os alertas novos, agrupados, e o aviso de encerramento.">
      <form onSubmit={save} className="mb-5 pb-5 border-b border-slate-100 dark:border-slate-700/60">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
          <Field label="Nome" required maxLength={120} value={form.name} onChange={set('name')} placeholder="Equipe de redes" />
          <Choice label="Tipo" options={KINDS} value={form.kind} onChange={set('kind')} />
          {mail ? (
            <Field label="Destinatários" required value={form.to} onChange={set('to')} placeholder="noc@empresa.com.br" hint="Separe por vírgula" />
          ) : (
            <Field label="Endereço do webhook" type="url" required={!form.id} value={form.url} onChange={set('url')} placeholder={form.id ? 'manter o atual' : 'https://'} hint={{ teams: 'Do fluxo "Postar em um canal quando um webhook for recebido"', slack: 'De um Incoming Webhook', webhook: 'Recebe um POST com JSON' }[form.kind]} />
          )}
          <Choice label="Assunto" options={GROUPS} value={form.group} onChange={set('group')} />
          <Choice label="Gravidade" options={{ warning: 'Atenção e crítico', critical: 'Só crítico' }} value={form.min_severity} onChange={set('min_severity')} />
          {form.kind === 'webhook' && <Field label="Chave de assinatura" type="password" autoComplete="new-password" value={form.key} onChange={set('key')} hint="Opcional. Assina o corpo em X-Signature-SHA256" />}
        </div>
        <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2">
          <Toggle label="Ativo" checked={form.enabled} onChange={set('enabled')} />
          <Toggle label="Avisar o encerramento" checked={form.send_closed} onChange={set('send_closed')} />
          {mail && <Toggle label="Enviar o relatório mensal no dia 1º" checked={form.send_report} onChange={set('send_report')} />}
          <Toggle label="Incluir IPs e nomes de equipamentos" checked={form.include_details} onChange={set('include_details')} />
        </div>
        {form.include_details && <p className="mt-2 text-[11px] text-amber-700 dark:text-amber-400">Esses dados vão sair da sua rede para o serviço de destino. IPs e nomes podem ser dados pessoais (LGPD).</p>}
        <div className="mt-4 flex gap-2">
          <button className={BTN.primary}>{form.id ? 'Salvar canal' : 'Adicionar canal'}</button>
          {form.id && <button type="button" onClick={() => setForm(EMPTY)} className={BTN.ghost}>Cancelar</button>}
        </div>
        {error && <Failure>{error}</Failure>}
      </form>
      {!rows.length ? (
        <p className={`text-xs ${MUTED}`}>Nenhum canal. Os alertas aparecem só na aplicação.</p>
      ) : (
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((c) => (
            <li key={c.id} className="py-3 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="min-w-0">
                <b>{c.name}</b> <span className={MUTED}>{KINDS[c.kind]}, {c.target}</span>
                <span className={`block mt-0.5 text-[11px] ${MUTED}`}>
                  {[c.enabled ? null : 'Desativado', GROUPS[c.group], c.min_severity === 'critical' && 'só crítico', c.include_details ? 'com IPs e nomes' : 'sem IPs e nomes', c.send_report && 'relatório mensal', c.last_sent_at ? `último envio ${when(c.last_sent_at)}` : 'nenhum envio ainda'].filter(Boolean).join(', ')}
                </span>
                {c.last_error && <span className="flex items-center gap-1 mt-0.5 text-rose-600 dark:text-rose-400"><TriangleAlert className="w-3.5 h-3.5" />{c.last_error}. Nova tentativa automática.</span>}
                {tests[c.id] && tests[c.id] !== 'busy' && (
                  <span role="status" className={`flex items-center gap-1 mt-0.5 ${tests[c.id] === 'ok' ? 'text-emerald-700 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
                    {tests[c.id] === 'ok' ? <><Check className="w-3.5 h-3.5" />Teste enviado</> : <><TriangleAlert className="w-3.5 h-3.5" />{tests[c.id]}</>}
                  </span>
                )}
              </span>
              <span className="ml-auto flex items-center">
                <button disabled={tests[c.id] === 'busy'} onClick={() => test(c)} className={`${BTN.ghost} !py-1 mr-1`}><Send className="w-3 h-3" />{tests[c.id] === 'busy' ? 'Enviando…' : 'Enviar teste'}</button>
                <button onClick={() => edit(c)} aria-label={`Editar ${c.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                <button onClick={() => window.confirm(`Remover o canal ${c.name}?`) && run(`/channels/${c.id}`, { method: 'DELETE' })} aria-label={`Remover ${c.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Silences({ request, switches }) {
  const [rows, setRows] = useState([]);
  const [kinds, setKinds] = useState([]);
  const [form, setForm] = useState({ reason: '', hours: 4, kind: '', subject: '', switch_id: '' });
  const [error, setError] = useState('');
  const load = () => request('/silences').then(setRows).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    request('/kinds').then(setKinds).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const save = (e) => {
    e.preventDefault();
    request('/silences', { method: 'POST', body: { ...form, hours: Number(form.hours), switch_id: form.switch_id ? Number(form.switch_id) : null } })
      .then((d) => { setRows(d); setError(''); setForm({ ...form, reason: '', subject: '' }); })
      .catch((err) => setError(err.message));
  };
  const label = (kind) => kinds.find((k) => k.value === kind)?.label;
  return (
    <Panel title="Silenciar" hint="O alerta continua aparecendo na aplicação; só o aviso não é enviado.">
      <form onSubmit={save} className="flex flex-wrap items-end gap-3">
        <Field label="Motivo" required maxLength={120} value={form.reason} onChange={set('reason')} placeholder="Troca do switch" className="w-52" />
        <Choice label="Por" options={Object.fromEntries(HOURS)} value={form.hours} onChange={set('hours')} />
        <Choice label="Tipo de alerta" options={{ '': 'Todos', ...Object.fromEntries(kinds.map((k) => [k.value, k.label])) }} value={form.kind} onChange={set('kind')} />
        <Choice label="Switch" options={{ '': 'Todos', ...Object.fromEntries(switches.map((s) => [s.id, s.name])) }} value={form.switch_id} onChange={set('switch_id')} />
        <Field label="IP do host" maxLength={45} value={form.subject} onChange={set('subject')} placeholder="todos" className="w-36" />
        <button className={BTN.primary}><BellOff className="w-3.5 h-3.5" />Silenciar</button>
      </form>
      {error && <Failure>{error}</Failure>}
      {rows.length > 0 && (
        <ul className="mt-4 divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((s) => (
            <li key={s.id} className="py-2.5 flex items-center gap-3">
              <b>{s.reason}</b>
              <span className={MUTED}>{[label(s.kind) || (s.subject || s.switch_name ? null : 'Todos os alertas'), s.switch_name, s.subject, `até ${when(s.until)}`, `por ${s.created_by}`].filter(Boolean).join(', ')}</span>
              <button onClick={() => request(`/silences/${s.id}`, { method: 'DELETE' }).then(load).catch((e) => setError(e.message))} className={`${BTN.ghost} !py-1 ml-auto`}>Reativar</button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Settings({ request }) {
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  useEffect(() => {
    request('/settings').then(setForm).catch((e) => setMessage(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!form) return message ? <Failure>{message}</Failure> : null;
  const set = (key) => (e) => {
    setMessage('');
    setForm({ ...form, [key]: e.target.value });
  };
  const save = (e) => {
    e.preventDefault();
    const { has_password: _, ...body } = form;
    request('/settings', {
      method: 'PUT',
      body: { ...body, availability_goal: Number(form.availability_goal), group_minutes: Number(form.group_minutes), smtp_port: Number(form.smtp_port), quiet_start: form.quiet_start || null, quiet_end: form.quiet_end || null, smtp_password: form.smtp_password || null },
    })
      .then((d) => { setForm(d); setMessage('Alterações salvas.'); })
      .catch((err) => setMessage(err.message));
  };
  const text = (key) => ({ value: form[key] ?? '', onChange: set(key) });
  return (
    <form onSubmit={save} className="space-y-6">
      <Panel title="Avisos e relatório">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
          <Field label="Nome do cliente" maxLength={120} {...text('client_name')} hint="Aparece nos avisos e no PDF" />
          <Field label="Endereço da aplicação" type="url" maxLength={300} {...text('app_url')} placeholder="https://" hint="Vira o link dos avisos" />
          <Field label="Meta de disponibilidade (%)" required type="number" step="any" min="50" max="100" {...text('availability_goal')} hint="Usada no resumo e nas recomendações" />
          <Field label="Agrupar por (minutos)" required type="number" min="0" max="240" {...text('group_minutes')} hint="Alerta crítico sai na hora, se nada foi enviado há pouco" />
          <Field label="Silêncio a partir de" type="time" {...text('quiet_start')} hint="Alertas críticos são enviados mesmo assim" />
          <Field label="Silêncio até" type="time" {...text('quiet_end')} />
        </div>
      </Panel>
      <Panel title="Servidor de e-mail">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
          <Field label="Servidor" maxLength={255} {...text('smtp_host')} placeholder="smtp.empresa.com.br" />
          <Field label="Porta" required type="number" min="1" max="65535" {...text('smtp_port')} />
          <Choice label="Segurança" options={{ starttls: 'STARTTLS', ssl: 'SSL/TLS', none: 'Nenhuma' }} {...text('smtp_security')} />
          <Field label="Remetente" type="email" maxLength={255} {...text('smtp_from')} placeholder="rede@empresa.com.br" />
          <Field label="Usuário" maxLength={255} autoComplete="off" {...text('smtp_user')} />
          <Field label="Senha" type="password" maxLength={255} autoComplete="new-password" {...text('smtp_password')} placeholder={form.has_password ? 'manter a atual' : ''} hint="Guardada cifrada" />
        </div>
        {form.smtp_security === 'none' && <p className="mt-3 text-[11px] text-amber-700 dark:text-amber-400">Sem segurança, a senha e as mensagens passam abertas pela rede.</p>}
        <div className="mt-4 flex items-center gap-3">
          <button className={BTN.primary}>Salvar ajustes</button>
          {message && <span role="status" className={`text-xs ${MUTED}`}>{message}</span>}
        </div>
      </Panel>
    </form>
  );
}

export default function NotificationsView({ authFetch, switches }) {
  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/notifications${path}`, { ...options, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(Array.isArray(detail) ? detail[0].msg.replace('Value error, ', '') : detail || 'Não foi possível concluir. Tente novamente.');
    }
    return res.status === 204 ? null : res.json();
  };
  return (
    <div className="space-y-6">
      <PageHeader icon={Send} title="Notificações" subtitle="Quem é avisado, por onde e quando" />
      <Channels request={request} />
      <Silences request={request} switches={switches} />
      <Settings request={request} />
    </div>
  );
}
