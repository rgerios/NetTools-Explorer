import React, { useEffect, useState } from 'react';
import { AlertOctagon, AlertTriangle, Check as CheckIcon, CheckCircle2, ChevronDown, CircleHelp, Copy, Info, Pencil, Stethoscope, Terminal, Trash2 } from 'lucide-react';
import PingTable, { PingWarning } from './PingPanel';
import Stp from './StpPanels';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const MUTED = 'text-slate-500 dark:text-slate-400';
const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const PERIODS = [{ value: 24, label: '24h' }, { value: 168, label: '7 dias' }, { value: 720, label: '30 dias' }];
const PING_PERIODS = [{ value: 6, label: '6h' }, { value: 12, label: '12h' }, ...PERIODS];
const TABS = [{ value: 'checks', label: 'Riscos' }, { value: 'stp', label: 'Spanning-tree' }, { value: 'ping', label: 'Ping' }, { value: 'limits', label: 'Limites' }];
const STATUS = {
  critical: [AlertOctagon, 'var(--viz-critical)', 'Crítico'],
  warning: [AlertTriangle, 'var(--viz-warning)', 'Atenção'],
  info: [Info, 'var(--viz-neutral)', 'Melhoria'],
  ok: [CheckCircle2, 'var(--viz-good)', 'Sem problema'],
  no_data: [CircleHelp, 'var(--viz-neutral)', 'Sem dados'],
};
const LIMITS = [
  ['loss_warn_pct', 'Perda de pacotes: atenção (%)', 0.1, 100, 'Média da última hora'],
  ['loss_critical_pct', 'Perda de pacotes: crítica (%)', 0.1, 100, 'Média da última hora'],
  ['latency_limit_ms', 'Latência máxima (ms)', 1, 10000, 'Cada destino pode ter o seu limite'],
  ['jitter_limit_ms', 'Variação máxima da latência (ms)', 1, 10000, 'Acima de 30 ms a voz já sofre'],
  ['stp_changes_per_hour', 'Mudanças de topologia por hora', 0.1, 10000, 'Contador do spanning-tree entre duas coletas'],
  ['port_errors_pct', 'Erros por porta (%)', 0.001, 100, 'Parte dos pacotes, nas últimas 24h'],
  ['port_discards_pct', 'Descartes por porta (%)', 0.001, 100, 'Parte dos pacotes, nas últimas 24h'],
  ['port_min_events', 'Mínimo de erros ou descartes', 1, 1000000, 'Menos que isso é ignorado'],
  ['poe_used_pct', 'Uso da energia PoE (%)', 1, 100, 'Lido por SNMP'],
];

function FindingCli({ cli }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  if (!cli?.commands) return null;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(cli.commands);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };
  return (
    <div className="mt-1.5">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300 hover:text-emerald-600 dark:hover:text-emerald-400"
      >
        <Terminal className="w-3 h-3" />
        {open ? 'Ocultar comandos CLI' : `Ver comandos prontos (${cli.vendor_label})`}
      </button>
      {open && (
        <div className="mt-1.5 rounded-xl border border-slate-800 bg-slate-950 overflow-hidden">
          <div className="px-3 py-1.5 bg-slate-900 flex items-center justify-between text-[10px] text-slate-300">
            <span>{cli.vendor_label}</span>
            <button type="button" onClick={copy} className="inline-flex items-center gap-1 text-emerald-300 hover:text-emerald-200 font-semibold">
              {copied ? <CheckIcon className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
              {copied ? 'Copiado' : 'Copiar'}
            </button>
          </div>
          <pre className="p-2.5 text-[11px] font-mono text-emerald-200 overflow-x-auto whitespace-pre">{cli.commands}</pre>
        </div>
      )}
    </div>
  );
}

function Check({ check, onOpen }) {
  const [Icon, color, label] = STATUS[check.status];
  const [open, setOpen] = useState(check.status === 'critical' || check.status === 'warning');
  return (
    <li className="py-3">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-start gap-3 text-left">
        <Icon className="w-4 h-4 mt-0.5 shrink-0" style={{ color }} />
        <span className="min-w-0 flex-1">
          <span className="block text-[13px] font-semibold text-slate-900 dark:text-slate-50">{check.title}</span>
          <span className={`block text-[11px] ${MUTED}`}>{label}. {check.coverage}</span>
        </span>
        <ChevronDown className={`w-4 h-4 mt-0.5 shrink-0 text-slate-400 transition ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="pl-7 mt-1.5 text-xs">
          <p className={MUTED}>{check.why}</p>
          {check.findings.map((f) => (
            <div key={f.id} className="mt-2.5">
              <span className="block font-semibold text-slate-800 dark:text-slate-100">{f.title}</span>
              <span className="block text-slate-600 dark:text-slate-300">{f.detail}</span>
              <span className={`block mt-0.5 ${MUTED}`}>{f.action}</span>
              <div className="flex flex-wrap items-center gap-3 mt-1">
                {f.tab !== 'diagnostics' && <button onClick={() => onOpen(f)} className="font-semibold text-emerald-700 dark:text-emerald-400 hover:underline">Ver detalhes</button>}
              </div>
              <FindingCli cli={f.cli} />
            </div>
          ))}
        </div>
      )}
    </li>
  );
}

function Checks({ checks, onOpen }) {
  const count = (...s) => checks.filter((c) => s.includes(c.status)).length;
  const groups = [...new Set(checks.map((c) => c.group))];
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatPill label="Com problema" value={count('critical', 'warning')} glow="var(--viz-critical)" note="Verificações críticas ou de atenção" />
        <StatPill label="Melhorias" value={count('info')} note="Não é falha, mas reduz o risco" />
        <StatPill label="Sem problema" value={count('ok')} glow="var(--viz-good)" note="Havia dados e nada foi encontrado" />
        <StatPill label="Sem dados" value={count('no_data')} note="Não dá para afirmar que está tudo bem" />
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5 items-start">
        {groups.map((g) => (
          <Panel key={g} title={g}>
            <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 -my-3">
              {checks.filter((c) => c.group === g).sort((a, b) => Object.keys(STATUS).indexOf(a.status) - Object.keys(STATUS).indexOf(b.status)).map((c) => <Check key={`${c.id}-${c.status}`} check={c} onOpen={onOpen} />)}
            </ul>
          </Panel>
        ))}
      </div>
    </div>
  );
}

const EMPTY = { name: '', address: '', latency_limit_ms: '' };

function Ping({ data, request, isAdmin, onSaved }) {
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState('');
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const run = async (path, options) => {
    try {
      await request(path, options);
      setError('');
      onSaved();
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  const save = async (e) => {
    e.preventDefault();
    const body = { name: form.name, address: form.address, enabled: form.enabled ?? true, latency_limit_ms: form.latency_limit_ms ? Number(form.latency_limit_ms) : null };
    if (await run(form.id ? `/targets/${form.id}` : '/targets', { method: form.id ? 'PUT' : 'POST', body })) setForm(EMPTY);
  };
  const toggle = (r) => run(`/targets/${r.id}`, { method: 'PUT', body: { name: r.name, address: r.address, latency_limit_ms: r.latency_limit_ms, enabled: !r.enabled } });
  const remove = (r) => window.confirm(`Excluir ${r.name} e o histórico de medições dele?`) && run(`/targets/${r.id}`, { method: 'DELETE' });
  return (
    <Panel title="Latência e perda por destino" hint="O servidor envia 5 pacotes por minuto a cada um. “Agora” é a média dos últimos 15 minutos. Clique em um destino para ver o histórico.">
      <PingWarning data={data} />
      {isAdmin && (
        <form onSubmit={save} className="flex flex-wrap items-center gap-2 mb-5">
          <input required maxLength={120} value={form.name} onChange={set('name')} placeholder="Nome, ex.: Gateway" aria-label="Nome do destino" className={`${INPUT} w-48`} />
          <input required maxLength={253} value={form.address} onChange={set('address')} placeholder="IP ou nome" aria-label="IP ou nome" className={`${INPUT} w-48`} />
          <input type="number" min="1" max="10000" step="any" value={form.latency_limit_ms} onChange={set('latency_limit_ms')} placeholder="Limite em ms (opcional)" aria-label="Limite de latência em ms" className={`${INPUT} w-48`} />
          <button className={BTN.primary}>{form.id ? 'Salvar destino' : 'Adicionar destino'}</button>
          {form.id && <button type="button" onClick={() => setForm(EMPTY)} className={BTN.ghost}>Cancelar</button>}
        </form>
      )}
      {error && <p role="alert" className="mb-4 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {!data.items.some((i) => i.kind === 'target') && (
        <p className={`mb-4 text-xs ${MUTED}`}>Os switches já são medidos. Adicione também o gateway, um endereço da internet, servidores e filiais para saber de que lado está um problema.</p>
      )}
      <PingTable
        items={data.items}
        bucketSeconds={data.bucket_seconds}
        actions={isAdmin && ((r) => r.kind === 'target' && (
          <span className="inline-flex items-center gap-1">
            <button onClick={() => toggle(r)} className={`${BTN.ghost} !py-1`}>{r.enabled ? 'Pausar' : 'Retomar'}</button>
            <button onClick={() => setForm({ id: r.id, name: r.name, address: r.address, enabled: r.enabled, latency_limit_ms: r.latency_limit_ms ?? '' })} aria-label={`Editar ${r.name}`} className="p-1.5"><Pencil className="w-3.5 h-3.5" /></button>
            <button onClick={() => remove(r)} aria-label={`Excluir ${r.name}`} className="p-1.5 text-rose-600 dark:text-rose-400"><Trash2 className="w-3.5 h-3.5" /></button>
          </span>
        ))}
      />
    </Panel>
  );
}

function Limits({ request, isAdmin }) {
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  useEffect(() => {
    request('/settings').then(setForm).catch((e) => setMessage(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!form) return message ? <p role="alert" className="text-xs">{message}</p> : null;
  const save = (e) => {
    e.preventDefault();
    request('/settings', { method: 'PUT', body: Object.fromEntries(LIMITS.map(([k]) => [k, Number(form[k])])) })
      .then((d) => { setForm(d); setMessage('Alterações salvas.'); })
      .catch((err) => setMessage(err.message));
  };
  return (
    <Panel title="Limites das verificações" hint="Os valores iniciais são um ponto de partida. Ajuste para a realidade desta rede.">
      <form onSubmit={save}>
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {LIMITS.map(([key, label, min, max, hint]) => (
            <label key={key} className="text-xs font-semibold">
              {label}
              <input required type="number" step="any" min={min} max={max} value={form[key]} onChange={(e) => { setMessage(''); setForm({ ...form, [key]: e.target.value }); }} className={`${INPUT} block w-full mt-1.5 font-normal`} />
              <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>
            </label>
          ))}
        </fieldset>
        <div className="mt-4 flex items-center gap-3">
          {isAdmin && <button className={BTN.primary}>Salvar limites</button>}
          {message && <span role="status" className={`text-xs ${MUTED}`}>{message}</span>}
        </div>
      </form>
    </Panel>
  );
}

export default function DiagnosticsView({ authFetch, isAdmin, tab, onTab, onOpenFinding }) {
  const [period, setHours] = useState(24);
  // The other tabs start at one day.
  const hours = tab === 'ping' ? period : Math.max(24, period);
  const [data, setData] = useState({});
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/diagnostics${path}`, { ...options, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(Array.isArray(detail) ? detail[0].msg.replace('Value error, ', '') : detail || 'Não foi possível concluir. Tente novamente.');
    }
    return res.json();
  };
  useEffect(() => {
    if (tab !== 'checks' && tab !== 'ping') return undefined;
    let alive = true;
    const load = () => request(`/${tab}?hours=${hours}`)
      .then((d) => alive && (setData((old) => ({ ...old, [tab]: d })), setError('')))
      .catch((e) => alive && setError(e.message));
    load();
    const timer = setInterval(load, 60000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, hours, version]);
  const loading = <div className={`${CARD} h-56 animate-pulse`} />;
  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={Stethoscope} title="Diagnóstico" subtitle="O que pode derrubar ou degradar a rede. Só leitura: nada é alterado nos equipamentos">
        {tab !== 'limits' && <Segmented options={tab === 'ping' ? PING_PERIODS : PERIODS} value={hours} onChange={setHours} />}
        <Segmented options={TABS} value={tab} onChange={onTab} />
      </PageHeader>
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {tab === 'checks' && (data.checks ? <Checks checks={data.checks} onOpen={onOpenFinding} /> : loading)}
      {tab === 'stp' && <Stp request={request} days={hours / 24} />}
      {tab === 'ping' && (data.ping ? <Ping data={data.ping} request={request} isAdmin={isAdmin} onSaved={() => setVersion((v) => v + 1)} /> : loading)}
      {tab === 'limits' && <Limits request={request} isAdmin={isAdmin} />}
    </div>
  );
}
