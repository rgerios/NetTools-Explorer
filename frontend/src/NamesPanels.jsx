import React, { useEffect, useState } from 'react';
import { Pencil, Trash2 } from 'lucide-react';
import { formatNumber } from './charts';
import { BTN, Panel } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const EMPTY = { name: '', protocol: '', port_from: '', port_to: '' };
const PROTOCOLS = { 6: 'TCP', 17: 'UDP' };

/** Names the user gives to ranges of ports. */
export function AppRules({ request, isAdmin }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState('');
  const set = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  const load = () => request('/apps').then(setRows).catch((e) => setError(e.message));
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
    const body = { name: form.name, protocol: form.protocol ? Number(form.protocol) : null, port_from: Number(form.port_from), port_to: Number(form.port_to || form.port_from) };
    if (await run(form.id ? `/apps/${form.id}` : '/apps', { method: form.id ? 'PUT' : 'POST', body })) setForm(EMPTY);
  };

  return (
    <Panel title="Aplicações por porta" hint="Dão nome às portas dos seus sistemas. É uma aproximação: o sFlow não identifica a aplicação, só a porta.">
      {isAdmin && (
        <form onSubmit={save} className="flex flex-wrap items-center gap-2 mb-4">
          <input required value={form.name} maxLength={80} onChange={set('name')} placeholder="Nome da aplicação" aria-label="Nome da aplicação" className={`${INPUT} w-44`} />
          <select value={form.protocol} onChange={set('protocol')} aria-label="Protocolo" className={INPUT}>
            <option value="">TCP e UDP</option>
            <option value="6">TCP</option>
            <option value="17">UDP</option>
          </select>
          <input required type="number" min="1" max="65535" value={form.port_from} onChange={set('port_from')} placeholder="Porta" aria-label="Porta inicial" className={`${INPUT} w-24`} />
          <input type="number" min="1" max="65535" value={form.port_to} onChange={set('port_to')} placeholder="até (opcional)" aria-label="Porta final" className={`${INPUT} w-32`} />
          <button className={BTN.primary}>{form.id ? 'Salvar' : 'Adicionar'}</button>
          {form.id && <button type="button" onClick={() => setForm(EMPTY)} className={BTN.ghost}>Cancelar</button>}
        </form>
      )}
      {error && <p role="alert" className="mb-3 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500 dark:text-slate-400">Nenhuma regra. As portas mais comuns já têm nome.</p>
      ) : (
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((r) => (
            <li key={r.id} className="py-2.5 flex items-center gap-3">
              <span className="font-semibold">{r.name}</span>
              <span className="text-slate-500 dark:text-slate-400">
                {PROTOCOLS[r.protocol] || 'TCP e UDP'} {r.port_from}{r.port_to !== r.port_from && ` a ${r.port_to}`}
              </span>
              {isAdmin && (
                <span className="ml-auto flex gap-1">
                  <button onClick={() => setForm({ ...r, protocol: r.protocol || '' })} aria-label={`Editar ${r.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                  <button onClick={() => window.confirm(`Remover ${r.name}?`) && run(`/apps/${r.id}`, { method: 'DELETE' })} aria-label={`Remover ${r.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

/** Reverse DNS of the hosts seen in the traffic. */
export function DnsNames({ request, isAdmin }) {
  const [saved, setSaved] = useState(null);
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  const accept = ({ counts, ...settings }) => {
    setSaved({ counts, settings });
    setForm(settings);
  };
  useEffect(() => {
    request('/dns').then(accept).catch((e) => setMessage(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!form) return null;
  const save = (e) => {
    e.preventDefault();
    request('/dns', { method: 'PUT', body: { ...form, cache_hours: Number(form.cache_hours) } })
      .then((d) => {
        accept(d);
        setMessage('Alterações salvas.');
      })
      .catch((err) => setMessage(err.message));
  };
  const { found, missing, failed } = saved.counts;
  return (
    <form onSubmit={save}>
      <Panel
        title="Nomes por DNS"
        hint={`Consulta o DNS reverso dos IPs vistos no tráfego. ${formatNumber(found, 0)} com nome, ${formatNumber(missing, 0)} sem registro, ${formatNumber(failed, 0)} sem resposta do servidor.`}
        action={
          <div className="flex items-center gap-3">
            {message && <span role="status" className="text-xs text-slate-500 dark:text-slate-400">{message}</span>}
            {isAdmin && <button disabled={JSON.stringify(form) === JSON.stringify(saved.settings)} className={BTN.primary}>Salvar DNS</button>}
          </div>
        }
      >
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="text-xs font-semibold">
            Servidores DNS
            <input value={form.servers} maxLength={255} placeholder="10.0.0.10 10.0.0.11" onChange={(e) => setForm({ ...form, servers: e.target.value })} className={`${INPUT} block w-full mt-1.5 font-mono font-normal`} />
            <span className="block mt-1 text-[11px] font-normal text-slate-500 dark:text-slate-400">Use o DNS interno da rede. Vazio usa o do servidor.</span>
          </label>
          <label className="text-xs font-semibold">
            Guardar cada nome por (horas)
            <input required type="number" min="1" max="720" value={form.cache_hours} onChange={(e) => setForm({ ...form, cache_hours: e.target.value })} className={`${INPUT} block w-full mt-1.5 font-normal`} />
          </label>
          <label className="flex items-center gap-2 text-xs font-medium">
            <input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} className="w-4 h-4 accent-emerald-600" />
            Consultar nomes
          </label>
          <label className="flex items-center gap-2 text-xs font-medium">
            <input type="checkbox" checked={form.resolve_public} onChange={(e) => setForm({ ...form, resolve_public: e.target.checked })} className="w-4 h-4 accent-emerald-600" />
            Consultar também IPs da internet
          </label>
        </fieldset>
      </Panel>
    </form>
  );
}
