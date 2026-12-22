import React, { useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { BTN, Panel } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const HINT = 'block mt-1 text-[11px] font-normal text-slate-500 dark:text-slate-400';
const STATUS = {
  active: ['Ativa', 'text-emerald-700 dark:text-emerald-400'],
  disabled: ['Desativada', 'text-slate-500 dark:text-slate-400'],
  learning: ['Em aprendizado', 'text-amber-700 dark:text-amber-400'],
  'needs-config': ['Aguardando os servidores DNS autorizados', 'text-amber-700 dark:text-amber-400'],
  error: ['Falhou na última execução', 'text-rose-600 dark:text-rose-400'],
};

const isList = (field) => field.kind !== 'number';
const toForm = (rule) => ({
  enabled: rule.enabled,
  severity: rule.severity,
  window_minutes: rule.window_minutes,
  ...Object.fromEntries(rule.fields.map((f) => [f.key, isList(f) ? f.value.join(' ') : f.value])),
});

function Rule({ rule, request, isAdmin, onSaved }) {
  const [form, setForm] = useState(() => toForm(rule));
  const [message, setMessage] = useState('');
  const set = (key, value) => setForm({ ...form, [key]: value });
  const changed = JSON.stringify(form) !== JSON.stringify(toForm(rule));
  const [status, tone] = STATUS[rule.status] || ['Avaliando no próximo minuto', 'text-slate-500 dark:text-slate-400'];
  const save = async (e) => {
    e.preventDefault();
    const { enabled, severity, window_minutes: minutes, ...rest } = form;
    const params = Object.fromEntries(rule.fields.map((f) => [f.key, isList(f) ? rest[f.key].split(/[\s,;]+/).filter(Boolean) : Number(rest[f.key])]));
    try {
      const saved = await request(`/rules/${rule.kind}`, { method: 'PUT', body: { enabled, severity, window_minutes: Number(minutes), params } });
      setForm(toForm(saved));
      onSaved(saved);
      setMessage('Alterações salvas.');
    } catch (err) {
      setMessage(err.message);
    }
  };
  return (
    <details className="group py-3">
      <summary className="cursor-pointer list-none flex flex-wrap items-baseline gap-x-3 gap-y-1 text-xs">
        <span className="font-semibold group-open:text-emerald-700 dark:group-open:text-emerald-400">{rule.title}</span>
        <span className="text-slate-500 dark:text-slate-400">{rule.about}</span>
        <span className={`ml-auto font-semibold ${tone}`}>
          {status}
          {rule.status === 'learning' && rule.ready_at && ` até ${new Date(`${rule.ready_at}Z`).toLocaleDateString('pt-BR')}`}
        </span>
      </summary>
      <form onSubmit={save} className="mt-4">
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          <label className="flex items-center gap-2 text-xs font-medium">
            <input type="checkbox" checked={form.enabled} onChange={(e) => set('enabled', e.target.checked)} className="w-4 h-4 accent-emerald-600" />
            Regra ativada
          </label>
          <label className="text-xs font-semibold">
            Severidade
            <select value={form.severity} onChange={(e) => set('severity', e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`}>
              <option value="warning">Atenção</option>
              <option value="critical">Crítico</option>
            </select>
          </label>
          <label className="text-xs font-semibold">
            Janela (minutos)
            <input required type="number" min="1" max="1440" value={form.window_minutes} onChange={(e) => set('window_minutes', e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`} />
            <span className={HINT}>Período analisado a cada minuto</span>
          </label>
          {rule.fields.map((f) => (
            <label key={f.key} className={`text-xs font-semibold ${isList(f) ? 'sm:col-span-2' : ''}`}>
              {f.label}
              {isList(f) ? (
                <input value={form[f.key]} placeholder={f.kind === 'networks' ? '10.0.0.10 1.1.1.1' : '53 443'} onChange={(e) => set(f.key, e.target.value)} className={`${INPUT} block w-full mt-1.5 font-mono font-normal`} />
              ) : (
                <input required type="number" step="any" min={f.min} max={f.max} value={form[f.key]} onChange={(e) => set(f.key, e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`} />
              )}
              <span className={HINT}>{f.hint}</span>
            </label>
          ))}
        </fieldset>
        <div className="mt-4 flex items-center gap-3">
          {isAdmin && <button disabled={!changed} className={BTN.primary}>Salvar regra</button>}
          {message && <span role="status" className="text-xs text-slate-500 dark:text-slate-400">{message}</span>}
        </div>
      </form>
    </details>
  );
}

const EMPTY = { cidr: '', name: '', rule: '' };

function Exceptions({ request, rules, isAdmin, draft }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState({ ...EMPTY, ...draft });
  const [error, setError] = useState('');
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const load = () => request('/exceptions').then(setRows).catch((e) => setError(e.message));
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
    if (await run('/exceptions', { method: 'POST', body: { cidr: form.cidr, name: form.name, rules: form.rule ? [form.rule] : [] } })) setForm(EMPTY);
  };
  return (
    <Panel title="Exceções" hint="Scanners, backup e monitoramento autorizados. O tráfego de ou para o endereço é ignorado pela regra, então prefira escolher só a regra necessária.">
      {isAdmin && (
        <form onSubmit={save} className="flex flex-wrap items-center gap-2 mb-4">
          <input required autoFocus={Boolean(draft)} value={form.cidr} onChange={set('cidr')} placeholder="10.0.0.50 ou 10.0.0.0/24" aria-label="Endereço da exceção" className={`${INPUT} w-48 font-mono`} />
          <input required value={form.name} maxLength={120} onChange={set('name')} placeholder="Motivo, como backup" aria-label="Motivo da exceção" className={`${INPUT} w-52`} />
          <select value={form.rule} onChange={set('rule')} aria-label="Regra da exceção" className={INPUT}>
            <option value="">Todas as regras</option>
            {rules.map((r) => <option key={r.kind} value={r.kind}>{r.title}</option>)}
          </select>
          <button className={BTN.primary}>Adicionar exceção</button>
        </form>
      )}
      {error && <p role="alert" className="mb-3 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400">Nenhuma exceção cadastrada.</p>
      ) : (
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((r) => (
            <li key={r.id} className="py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-semibold">{r.name}</span>
              <span className="font-mono text-slate-500 dark:text-slate-400">{r.cidr}</span>
              <span className="text-slate-500 dark:text-slate-400">{r.rules.length ? r.rules.map((k) => rules.find((x) => x.kind === k)?.title || k).join(', ') : 'Todas as regras'}</span>
              {isAdmin && (
                <button onClick={() => window.confirm(`Remover a exceção ${r.name}?`) && run(`/exceptions/${r.id}`, { method: 'DELETE' })} aria-label={`Remover exceção ${r.name}`} className="ml-auto p-1.5 text-slate-400 hover:text-rose-600">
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

export const SAMPLING_NOTE = 'O sFlow vê só uma amostra dos pacotes: varreduras lentas e volumes pequenos podem passar despercebidos, e a falta de alerta não prova que não houve ataque.';

/** `draft` fills the exception form when it is opened from an alert. */
export default function SecurityRules({ request, isAdmin, draft }) {
  const [rules, setRules] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    request('/rules').then(setRules).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!rules) return error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>;
  return (
    <>
      <Exceptions request={request} rules={rules} isAdmin={isAdmin} draft={draft} />
      <Panel title="Regras de segurança" hint={SAMPLING_NOTE}>
        <div className="divide-y divide-slate-100 dark:divide-slate-700/60">
          {rules.map((r) => (
            <Rule key={r.kind} rule={r} request={request} isAdmin={isAdmin} onSaved={(saved) => setRules(rules.map((x) => (x.kind === saved.kind ? saved : x)))} />
          ))}
        </div>
      </Panel>
    </>
  );
}
