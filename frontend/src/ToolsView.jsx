import React, { useEffect, useState } from 'react';
import { Copy, Globe, PlugZap, Search, Wrench } from 'lucide-react';
import PortTester from './PortTester';
import TraceroutePanel from './TraceroutePanel';
import { formatNumber } from './charts';
import { BTN, PageHeader, Panel, Segmented } from './ui';

const MUTED = 'text-slate-500 dark:text-slate-400';
const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const TABS = [
  { value: 'ports', label: 'Portas e ping' },
  { value: 'traceroute', label: 'Traceroute / MTR' },
  { value: 'dns', label: 'DNS' },
  { value: 'whois', label: 'IP e WHOIS' },
];
const TYPES = ['A', 'AAAA', 'CNAME', 'MX', 'NS', 'TXT', 'SOA', 'SRV', 'CAA'];
const SERVERS = [['cloudflare', 'Cloudflare (1.1.1.1)'], ['google', 'Google (8.8.8.8)'], ['quad9', 'Quad9 (9.9.9.9)']];
const DNS_STATUS = { NOERROR: 'Respondeu', NXDOMAIN: 'O nome não existe', SERVFAIL: 'O servidor falhou ao resolver', REFUSED: 'O servidor recusou a consulta' };
const ROLES = { abuse: 'Abuso', registrant: 'Titular', technical: 'Técnico', administrative: 'Administrativo', noc: 'NOC', registrar: 'Registrador' };
const SCOPE = { public: 'IP público', private: 'IP interno', special: 'Endereço especial' };

const country = (code) => {
  try {
    return new Intl.DisplayNames(['pt-BR'], { type: 'region' }).of(code.toUpperCase());
  } catch {
    return code;
  }
};
const date = (iso) => (iso && !Number.isNaN(new Date(iso).getTime()) ? new Date(iso).toLocaleDateString('pt-BR') : null);
const Failure = ({ text }) => text && <p role="alert" className="mt-4 text-xs text-rose-600 dark:text-rose-400">{text}</p>;

function CopyButton({ text, children }) {
  const [state, setState] = useState('');
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState('Copiado');
    } catch {
      setState('Não foi possível copiar');
    }
    setTimeout(() => setState(''), 2000);
  };
  return <button type="button" onClick={copy} className={BTN.ghost}><Copy className="w-3.5 h-3.5" /> {state || children}</button>;
}

function Dns({ request, external }) {
  const [form, setForm] = useState({ q: '', type: 'A', server: 'system', custom: '' });
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const run = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setData(null);
    try {
      setData(await request(`/dns?${new URLSearchParams({ q: form.q.trim(), type: form.type, server: form.server === 'custom' ? form.custom.trim() : form.server })}`));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  const dig = data && [`;; ${data.query} (${data.types.join(', ')}) @${data.server}`, `;; status: ${data.status}${data.authoritative ? ', aa' : ''}, ${data.ms} ms`, '', ...data.answers.map((a) => `${a.name}\t${a.ttl}\tIN\t${a.type}\t${a.data}`)].join('\n');
  return (
    <Panel title="Consulta DNS" hint="Digite um IP para a consulta reversa. Compare servidores para achar respostas diferentes.">
      <form onSubmit={run} className="flex flex-wrap items-center gap-2">
        <input required maxLength={253} value={form.q} onChange={set('q')} placeholder="Nome ou IP" aria-label="Nome ou IP" spellCheck={false} className={`${INPUT} w-64 font-mono`} />
        <select value={form.type} onChange={set('type')} aria-label="Tipo de registro" className={INPUT}>{TYPES.map((t) => <option key={t}>{t}</option>)}<option value="ALL">Todos</option></select>
        <select value={form.server} onChange={set('server')} aria-label="Servidor DNS" className={INPUT}>
          <option value="system">DNS da aplicação</option>
          <option value="custom">Outro servidor</option>
          {SERVERS.map(([v, l]) => <option key={v} value={v} disabled={!external}>{l}{external ? '' : ', não autorizado'}</option>)}
        </select>
        {form.server === 'custom' && <input required value={form.custom} onChange={set('custom')} placeholder="IP do servidor" aria-label="IP do servidor DNS" className={`${INPUT} w-40 font-mono`} />}
        <button disabled={busy} className={BTN.primary}><Search className="w-3.5 h-3.5" /> {busy ? 'Consultando…' : 'Consultar'}</button>
      </form>
      <Failure text={error} />
      {data && (
        <div className="mt-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3 text-xs">
            <span>
              <span className={`font-semibold ${data.status === 'NOERROR' ? '' : 'text-rose-600 dark:text-rose-400'}`}>{DNS_STATUS[data.status] || data.status}</span>
              <span className={MUTED}> em {formatNumber(data.ms)} ms, servidor {data.server}{data.authoritative && ', resposta autoritativa'}</span>
            </span>
            <CopyButton text={dig}>Copiar como dig</CopyButton>
          </div>
          {data.answers.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-xs">
                <thead className={`text-[11px] ${MUTED}`}><tr className="border-b border-slate-200 dark:border-slate-700">{['Nome', 'Tipo', 'Valor', 'Validade (TTL)'].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {data.answers.map((a) => <tr key={`${a.name}${a.type}${a.data}`}><td className="py-2 pr-3 font-mono">{a.name}</td><td className="py-2 pr-3 font-semibold">{a.type}</td><td className="py-2 pr-3 font-mono break-all">{a.data}</td><td className="py-2 pr-3 tabular-nums">{a.ttl} s</td></tr>)}
                </tbody>
              </table>
            </div>
          ) : <p className={`text-xs ${MUTED}`}>Nenhum registro desse tipo.</p>}
        </div>
      )}
    </Panel>
  );
}

function facts(r) {
  const rd = r.rdap;
  return [
    ['Nome conhecido na aplicação', r.known_name],
    ['Rede cadastrada', r.known_network],
    ['DNS reverso', r.reverse_dns],
    ['Organização', rd?.organization || rd?.name || r.asn_org],
    ['ASN', r.asn && `AS${r.asn}${r.asn_org ? `, ${r.asn_org}` : ''}`],
    ['País do registro', r.country && country(r.country)],
    ['Bloco', rd?.cidr.length ? rd.cidr.join(', ') : r.prefix],
    ['Faixa', rd?.range],
    ['Rede', rd?.name],
    ['Anunciado na internet', r.announced == null ? null : r.announced ? 'Sim' : 'Não'],
    ['Registrado em', date(rd?.registered_at)],
    ['Última alteração', date(rd?.changed_at)],
    ['Contato de abuso', rd?.contacts.find((c) => c.role === 'abuse' && c.email)?.email],
    ['Fonte', rd?.source],
  ].filter(([, v]) => v);
}

function Whois({ request, external, onTest }) {
  const [query, setQuery] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (q) => {
    setQuery(q);
    setBusy(true);
    setError('');
    setData(null);
    try {
      setData(await request(`/whois?${new URLSearchParams({ q: q.trim() })}`));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-5">
      <Panel title="De quem é este IP" hint="IP ou domínio. Endereços internos nunca são enviados para fora.">
        <form onSubmit={(e) => { e.preventDefault(); run(query); }} className="flex flex-wrap items-center gap-2">
          <input required maxLength={253} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="IP ou domínio" aria-label="IP ou domínio" spellCheck={false} className={`${INPUT} w-64 font-mono`} />
          <button disabled={busy} className={BTN.primary}><Globe className="w-3.5 h-3.5" /> {busy ? 'Consultando…' : 'Consultar'}</button>
        </form>
        <Failure text={error} />
      </Panel>
      {data && (
        <Panel
          title={SCOPE[data.scope]}
          action={
            <div className="flex flex-wrap gap-2">
              <CopyButton text={[`IP: ${data.ip}`, ...facts(data).map(([k, v]) => `${k}: ${v}`)].join('\n')}>Copiar resumo</CopyButton>
              <button onClick={() => onTest(data.ip)} className={BTN.ghost}><PlugZap className="w-3.5 h-3.5" /> Testar portas</button>
            </div>
          }
        >
          <div className="text-2xl font-bold tracking-tight font-mono text-slate-900 dark:text-white break-all">{data.ip}</div>
          {data.resolved.length > 1 && (
            <p className={`mt-1 text-xs ${MUTED}`}>
              {data.query} tem {data.resolved.length} endereços: {data.resolved.slice(0, 8).map((a) => <button key={a} onClick={() => run(a)} className="mr-2 font-mono text-emerald-700 dark:text-emerald-400 hover:underline">{a}</button>)}
            </p>
          )}
          <dl className="mt-5 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-x-6 gap-y-4 text-xs">
            {facts(data).map(([k, v]) => <div key={k} className="min-w-0"><dt className={`text-[11px] ${MUTED}`}>{k}</dt><dd className="font-semibold break-words">{v}</dd></div>)}
          </dl>
          {data.scope === 'public' && !external && <p className={`mt-4 text-xs ${MUTED}`}>Dono, ASN e contatos dependem de consulta externa, que está desligada.</p>}
          {data.scope !== 'public' && !facts(data).length && <p className={`mt-4 text-xs ${MUTED}`}>Endereço interno: não há registro público, e a aplicação ainda não conhece um nome para ele.</p>}
          {data.errors.length > 0 && <p className="mt-4 text-xs text-amber-700 dark:text-amber-400">Não responderam: {data.errors.join(', ')}. A saída do servidor para a internet pode estar bloqueada.</p>}
          {data.rdap?.contacts.length > 0 && (
            <details className="mt-5 text-xs"><summary className="cursor-pointer font-semibold">Contatos do registro</summary>
              <ul className="mt-2 space-y-1">{data.rdap.contacts.map((c) => <li key={`${c.role}${c.name}${c.email}`}><span className={MUTED}>{ROLES[c.role] || c.role}:</span> {[c.name, c.email].filter(Boolean).join(', ')}</li>)}</ul>
            </details>
          )}
          {data.raw && <details className="mt-3 text-xs"><summary className="cursor-pointer font-semibold">Texto completo do WHOIS ({data.raw_server})</summary><pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap font-mono text-[11px]">{data.raw}</pre></details>}
        </Panel>
      )}
    </div>
  );
}

export default function ToolsView({ authFetch, isAdmin }) {
  const [tab, setTab] = useState('ports');
  const [hosts, setHosts] = useState('');
  const [settings, setSettings] = useState(null);
  const [error, setError] = useState('');
  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/tools${path}`, { ...options, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(typeof detail === 'string' ? detail : 'Não foi possível concluir. Confira os campos.');
    }
    return res.json();
  };
  useEffect(() => {
    request('/settings').then(setSettings).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const change = (key) => (e) => request('/settings', { method: 'PUT', body: { ...settings, [key]: e.target.checked } }).then((d) => { setSettings(d); setError(''); }).catch((err) => setError(err.message));
  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={Wrench} title="Ferramentas" subtitle="Testes sob demanda de portas, ping, traceroute/MTR, DNS e dono de IP">
        <Segmented options={TABS} value={tab} onChange={setTab} />
      </PageHeader>
      <Failure text={error} />
      {settings && tab === 'ports' && <PortTester authFetch={authFetch} isAdmin={isAdmin} allowed={isAdmin || settings.analysts_can_test} hosts={hosts} onHosts={setHosts} />}
      {settings && tab === 'traceroute' && <TraceroutePanel request={request} allowed={isAdmin || settings.analysts_can_test} />}
      {settings && tab === 'dns' && <Dns request={request} external={settings.external_lookups} />}
      {settings && tab === 'whois' && <Whois request={request} external={settings.external_lookups} onTest={(ip) => { setHosts(ip); setTab('ports'); }} />}
      {settings && isAdmin && (
        <Panel title="Permissões">
          <div className="space-y-3 text-xs">
            <label className="flex items-start gap-2.5"><input type="checkbox" checked={settings.external_lookups} onChange={change('external_lookups')} className="w-4 h-4 mt-0.5 accent-emerald-600" /><span><span className="block font-semibold">Permitir consultas a serviços externos</span><span className={MUTED}>O IP público ou nome pesquisado é enviado aos registros da internet (ARIN, LACNIC e outros), ao RIPEstat ou ao DNS público escolhido. Ligue só com a autorização do cliente.</span></span></label>
            <label className="flex items-start gap-2.5"><input type="checkbox" checked={settings.analysts_can_test} onChange={change('analysts_can_test')} className="w-4 h-4 mt-0.5 accent-emerald-600" /><span><span className="block font-semibold">Analistas podem testar portas e ping</span><span className={MUTED}>Cada teste fica registrado nos Logs da aplicação, com o nome de quem fez.</span></span></label>
          </div>
        </Panel>
      )}
    </div>
  );
}
