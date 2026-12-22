import React, { useEffect, useState } from 'react';
import { AlertTriangle, Check, CircleHelp, Hourglass, Pencil, ShieldHalf, Trash2, VolumeX, X } from 'lucide-react';
import { FirewallAction } from './FirewallMatch';
import { formatNumber } from './charts';
import { BTN, PageHeader, Panel, Segmented } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs';
const HEAD = 'pb-2 pr-3 font-medium';
const MUTED = 'text-slate-500 dark:text-slate-400';
const VENDORS = [['fortigate', 'FortiGate'], ['sonicwall', 'SonicWall']];
const when = (value) => (value ? new Date(`${value}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'medium' }) : 'nunca');

const TONE = { good: 'text-emerald-700 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: MUTED };
const State = ({ icon: Icon, tone, children }) => (
  <span className={`inline-flex items-center gap-1.5 font-semibold ${TONE[tone]}`}>
    <Icon className="w-3.5 h-3.5 shrink-0" />
    {children}
  </span>
);

const STATUS = {
  ok: <State icon={Check} tone="good">Recebendo</State>,
  silent: <State icon={VolumeX} tone="bad">Sem logs há mais de 10 min</State>,
  waiting: <State icon={Hourglass} tone="warn">Aguardando o primeiro log</State>,
  'no-traffic': <State icon={AlertTriangle} tone="warn">Chega syslog, mas nenhum log de tráfego</State>,
  pending: <State icon={AlertTriangle} tone="warn">Aguardando autorização</State>,
  blocked: <State icon={X} tone="muted">Bloqueado</State>,
};

function offset(seconds) {
  const s = Math.abs(seconds);
  const text = s < 120 ? `${formatNumber(s, s < 10 ? 1 : 0)} s` : s < 7200 ? `${formatNumber(s / 60, 0)} min` : `${formatNumber(s / 3600, 1)} h`;
  return `${text} ${seconds >= 0 ? 'atrasado' : 'adiantado'}`;
}

function Clock({ row }) {
  if (row.clock === 'unknown') return <State icon={CircleHelp} tone="muted">Sem medida</State>;
  if (row.clock === 'ok') return <State icon={Check} tone="good">Sincronizado</State>;
  return (
    <>
      <State icon={AlertTriangle} tone="bad">{offset(row.clock_offset)}</State>
      <span className={`block text-[11px] ${MUTED}`}>{row.clock === 'timezone' ? 'Parece fuso horário errado' : 'Verifique o NTP do firewall'}</span>
    </>
  );
}

const NEW = { name: '', source_ip: '', vendor: 'fortigate', timezone: 'America/Sao_Paulo' };

function Sources({ rows, isAdmin, run }) {
  const [form, setForm] = useState(NEW);
  const [editing, setEditing] = useState(null);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const change = (key) => (e) => setEditing({ ...editing, [key]: e.target.value });
  const put = (r, changes) => run(`/${r.id}`, { method: 'PUT', body: { name: r.name, timezone: r.timezone, authorized: r.authorized, ...changes } });
  const add = async (e) => {
    e.preventDefault();
    if (await run('', { method: 'POST', body: { ...form, authorized: true } })) setForm(NEW);
  };
  const save = async (e) => {
    e.preventDefault();
    // Editing does not decide a pending one.
    if (await put(editing, { authorized: Boolean(editing.authorized) })) setEditing(null);
  };
  return (
    <Panel title="Firewalls" hint="Um firewall que já envia syslog para cá aparece sozinho e só é usado depois de autorizado.">
      {isAdmin && (
        <form onSubmit={add} className="flex flex-wrap items-center gap-2 mb-4">
          <input required value={form.name} maxLength={120} onChange={set('name')} placeholder="Nome" aria-label="Nome do firewall" className={`${INPUT} w-40`} />
          <input required value={form.source_ip} onChange={set('source_ip')} placeholder="IP que envia o syslog" aria-label="IP do firewall" className={`${INPUT} w-44 font-mono`} />
          <select value={form.vendor} onChange={set('vendor')} aria-label="Fabricante" className={INPUT}>
            {VENDORS.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
          <button className={BTN.primary}>Adicionar firewall</button>
        </form>
      )}
      {rows.length === 0 ? (
        <p className={`text-xs ${MUTED}`}>Nenhum firewall ainda. Siga os passos abaixo para enviar os logs.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-xs tabular-nums">
            <thead className={`text-[11px] ${MUTED}`}>
              <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                {['Firewall', 'Situação', 'Último log de tráfego', 'Relógio'].map((h) => <th key={h} className={HEAD}>{h}</th>)}
                {isAdmin && <th className="pb-2" />}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="py-2.5 pr-3">
                    <span className="font-semibold">{r.name}</span>
                    <span className={`block ${MUTED}`}>{r.vendor_label}, <span className="font-mono">{r.source_ip}</span></span>
                  </td>
                  <td className="py-2.5 pr-3">{STATUS[r.status]}</td>
                  <td className="py-2.5 pr-3">{when(r.last_log_at)}</td>
                  <td className="py-2.5 pr-3"><Clock row={r} /></td>
                  {isAdmin && (
                    <td className="py-2.5 text-right whitespace-nowrap">
                      <button onClick={() => put(r, { authorized: !r.authorized })} className={`${r.authorized ? BTN.ghost : BTN.secondary} !py-1.5`}>{r.authorized ? 'Bloquear' : 'Autorizar'}</button>
                      <button onClick={() => setEditing(r)} aria-label={`Editar ${r.name}`} className="ml-1 p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                      <button
                        onClick={() => window.confirm(`Remover ${r.name} e todos os logs guardados dele?`) && run(`/${r.id}`, { method: 'DELETE' })}
                        aria-label={`Remover ${r.name}`}
                        className="p-1.5 text-slate-400 hover:text-rose-600"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing && (
        <form onSubmit={save} className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-700/60 flex flex-wrap items-end gap-2 text-xs font-semibold">
          <label>Nome<input required maxLength={120} value={editing.name} onChange={change('name')} className={`${INPUT} block mt-1.5 w-48 font-normal`} /></label>
          <label title="Usado quando o log não informa o fuso">Fuso horário do firewall<input required value={editing.timezone} onChange={change('timezone')} className={`${INPUT} block mt-1.5 w-52 font-normal`} /></label>
          <button className={BTN.primary}>{editing.authorized ? 'Salvar' : 'Salvar sem autorizar'}</button>
          <button type="button" onClick={() => setEditing(null)} className={BTN.ghost}>Cancelar</button>
        </form>
      )}
    </Panel>
  );
}

const FIELDS = [
  ['tolerance_seconds', 'Tolerância de horário (segundos)', 0, 'Diferença aceita entre o log e a amostra do switch'],
  ['max_clock_skew_seconds', 'Desvio máximo do relógio (segundos)', 1, 'Acima disso a hora do firewall é ignorada e a confiança diminui'],
];

function Settings({ values, isAdmin, run }) {
  const [form, setForm] = useState(values);
  const [saved, setSaved] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setSaved(await run('/settings', { method: 'PUT', body: Object.fromEntries(FIELDS.map(([k]) => [k, Number(form[k])])) }));
  };
  return (
    <Panel title="Correlação" hint="Como os logs são comparados com o tráfego visto pelos switches">
      <form onSubmit={save}>
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          {FIELDS.map(([key, label, min, hint]) => (
            <label key={key} className="text-xs font-semibold">
              {label}
              <input required type="number" min={min} max="3600" value={form[key]} onChange={(e) => { setSaved(false); setForm({ ...form, [key]: e.target.value }); }} className={`${INPUT} block w-full mt-1.5 font-normal`} />
              <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>
            </label>
          ))}
        </fieldset>
        {isAdmin && (
          <div className="mt-4 flex items-center gap-3">
            <button className={BTN.primary}>Salvar ajustes</button>
            {saved && <span role="status" className={`text-xs ${MUTED}`}>Alterações salvas.</span>}
          </div>
        )}
      </form>
    </Panel>
  );
}

function Guide() {
  const [vendor, setVendor] = useState('fortigate');
  return (
    <Panel title="Como enviar os logs" action={<Segmented options={VENDORS.map(([value, label]) => ({ value, label }))} value={vendor} onChange={setVendor} />}>
      {vendor === 'fortigate' ? (
        <div className="space-y-3 text-xs text-slate-600 dark:text-slate-300">
          <p>No console do FortiGate, troque o IP pelo deste servidor:</p>
          <pre className="overflow-x-auto rounded-xl bg-slate-100 dark:bg-slate-900 p-3 font-mono">{`config log syslogd setting
    set status enable
    set server "IP_DESTE_SERVIDOR"
    set mode udp
    set port 5514
    set format default
end`}</pre>
          <p>Em cada política que interessa, ative o registro de todas as sessões (Log Allowed Traffic: All Sessions). Ative também o registro da política de bloqueio implícito.</p>
        </div>
      ) : (
        <ol className="list-decimal pl-5 space-y-2 text-xs text-slate-600 dark:text-slate-300">
          <li>Em Device, Log, Syslog, adicione este servidor na porta 5514, com o formato Enhanced Syslog.</li>
          <li>Nos ajustes de horário do equipamento, ative a opção de mostrar UTC nos logs. Sem ela, confira o fuso horário do firewall no cadastro acima.</li>
          <li>Nas regras de acesso que interessam, ative o registro de log. Nas categorias de log, envie por syslog as conexões abertas, encerradas e descartadas.</li>
        </ol>
      )}
    </Panel>
  );
}

function Logs({ request }) {
  const [ip, setIp] = useState('');
  const [query, setQuery] = useState('');
  const [action, setAction] = useState('');
  const [rows, setRows] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    const params = new URLSearchParams({ ...(query && { ip: query }), ...(action && { action }) });
    request(`/logs?${params}`)
      .then((d) => alive && (setRows(d), setError('')))
      .catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, action]);
  return (
    <Panel
      title="Conexões registradas"
      hint="As 100 mais recentes das últimas 24 horas, somadas por minuto"
      action={
        <div className="flex flex-wrap items-center gap-2">
          <Segmented options={[{ value: '', label: 'Todas' }, { value: 'allowed', label: 'Permitidas' }, { value: 'blocked', label: 'Bloqueadas' }, { value: 'detected', label: 'Detectadas' }]} value={action} onChange={setAction} />
          <form onSubmit={(e) => { e.preventDefault(); setQuery(ip.trim()); }}>
            <input type="search" value={ip} onChange={(e) => { setIp(e.target.value); if (!e.target.value) setQuery(''); }} placeholder="Buscar IP e Enter" aria-label="Buscar IP nos logs do firewall" className={`${INPUT} w-44 font-mono`} />
          </form>
        </div>
      }
    >
      {error ? (
        <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>
      ) : !rows?.length ? (
        <p className={`text-xs ${MUTED}`}>{rows ? 'Nenhuma conexão encontrada.' : 'Carregando…'}</p>
      ) : (
        <div className="overflow-x-auto max-h-[480px]">
          <table className="w-full min-w-[860px] text-xs tabular-nums">
            <thead className={`text-[11px] ${MUTED}`}>
              <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                {['Horário', 'Ação', 'Origem', 'Destino', 'Serviço', 'Usuário', 'Regra'].map((h) => <th key={h} className={HEAD}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="py-2 pr-3 whitespace-nowrap">{when(r.last_at)}{r.records > 1 && <span className={MUTED}> ({formatNumber(r.records, 0)}×)</span>}</td>
                  <td className="py-2 pr-3"><FirewallAction action={r.action} /></td>
                  {[[r.src_ip, r.nat_src_ip], [r.dst_ip, r.nat_dst_ip]].map(([address, nat], i) => (
                    <td key={i} className="py-2 pr-3 font-mono">{address}{nat && <span className={`block text-[11px] ${MUTED}`}>NAT {nat}</span>}</td>
                  ))}
                  <td className="py-2 pr-3">{r.service || '–'}</td>
                  <td className="py-2 pr-3">{r.user || '–'}</td>
                  <td className="py-2 pr-3">{r.rule || '–'}<span className={`block text-[11px] ${MUTED}`}>{r.firewall}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

export default function FirewallsView({ authFetch, isAdmin }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const request = async (path, options = {}) => {
    const res = await authFetch(`/api/firewalls${path}`, options.body ? { ...options, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options.body) } : options);
    const body = await res.json().catch(() => null);
    if (!res.ok) {
      const detail = body?.detail;
      throw new Error(typeof detail === 'string' ? detail : detail?.[0]?.msg?.replace('Value error, ', '') || 'Não foi possível concluir. Tente novamente.');
    }
    return body;
  };
  const run = async (path, options) => {
    try {
      setData(await request(path, options));
      setError('');
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  useEffect(() => {
    run('');
    const timer = setInterval(() => run(''), 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="space-y-6">
      <PageHeader icon={ShieldHalf} title="Firewalls" subtitle="Usuário, regra e ação do firewall para o tráfego dos alertas. A aplicação só lê os logs." />
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {data && (
        <>
          {data.server_clock_synced === false && (
            <p role="status" className="text-xs text-amber-700 dark:text-amber-400">
              O relógio deste servidor não indica sincronismo com NTP. Verifique com timedatectl, pois ele é a referência para o firewall e o sFlow.
            </p>
          )}
          <Sources rows={data.firewalls} isAdmin={isAdmin} run={run} />
          <Logs request={request} />
          <Guide />
          <Settings values={data.settings} isAdmin={isAdmin} run={run} />
        </>
      )}
    </div>
  );
}
