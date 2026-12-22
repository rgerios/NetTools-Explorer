import React, { useEffect, useState } from 'react';
import { ArrowUp, Ban, Check, CircleHelp, Download, Pencil, Search, Sparkles, Trash2, TriangleAlert, Workflow, X } from 'lucide-react';
import DependencyGraph from './DependencyGraph';
import { formatNumber } from './charts';
import { formatBytes } from './format';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const MUTED = 'text-slate-500 dark:text-slate-400';
const HEAD = 'pb-2 pr-3 font-medium';
const PERIODS = [{ value: 1, label: 'Hoje' }, { value: 7, label: '7 dias' }, { value: 30, label: '30 dias' }, { value: 90, label: '90 dias' }];
const LEVELS = [{ value: 'site', label: 'Localidades' }, { value: 'network', label: 'Sub-redes' }, { value: 'asset', label: 'Ativos' }];
const PROTOCOLS = { 1: 'ICMP', 6: 'TCP', 17: 'UDP' };

const day = (d) => new Date(`${d}T12:00:00`).toLocaleDateString('pt-BR');
const when = (v) => new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
const many = (n, one, more) => `${formatNumber(n, 0)} ${n === 1 ? one : more}`;
const Failure = ({ children }) => <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{children}</p>;

function useData(request, path) {
  const [state, setState] = useState({ data: null, error: '' });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let alive = true;
    request(path).then((data) => alive && setState({ data, error: '' })).catch((e) => alive && setState({ data: null, error: e.message }));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, turn]);
  return [state.data, state.error, () => setTurn((n) => n + 1)];
}

/** What sampling may have missed. Shown wherever someone could take the list as complete. */
function RareNotice({ info }) {
  if (!info?.sampling_rate) return null;
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-amber-200 dark:border-amber-500/30 bg-amber-50 dark:bg-amber-500/10 p-4 text-xs text-amber-900 dark:text-amber-200">
      <TriangleAlert className="w-4 h-4 shrink-0 mt-0.5" />
      <p>
        <b>Fluxos raros podem faltar.</b>{' '}
        {info.sampling_rate > 1
          ? `Com amostragem de até 1 em ${formatNumber(info.sampling_rate, 0)}, uma conversa com menos de ${formatNumber(info.sure_packets, 0)} pacotes no período pode não aparecer. `
          : 'Só aparece o que passou pelos switches que enviam sFlow. '}
        Antes de bloquear ou migrar algo, confirme com o responsável pelo sistema e com os logs do firewall.
      </p>
    </div>
  );
}

function Badge({ icon: Icon, tone, children }) {
  const tones = { bad: 'text-rose-600 dark:text-rose-400', warn: 'text-amber-700 dark:text-amber-400', good: 'text-emerald-700 dark:text-emerald-400', muted: MUTED };
  return <span className={`inline-flex items-center gap-1 whitespace-nowrap font-semibold ${tones[tone]}`}><Icon className="w-3.5 h-3.5" />{children}</span>;
}

function Host({ host, onAsset }) {
  const detail = [host.name && host.ip, host.site, host.vlan && `VLAN ${host.vlan}`].filter(Boolean).join(', ');
  const name = host.name || host.ip;
  return (
    <td className="py-2 pr-3">
      {host.ip && !host.public ? <button onClick={() => onAsset(host.ip)} className="font-semibold text-left hover:underline">{name}</button> : <span className="font-semibold">{name}</span>}
      <span className={`block text-[11px] ${MUTED}`}>{detail}</span>
    </td>
  );
}

function Conversations({ data, onAsset }) {
  if (!data.rows.length) return <p className={`text-xs ${MUTED}`}>Nenhuma conversa neste filtro.</p>;
  return (
    <>
      <div className="overflow-auto max-h-[560px]">
        <table className="w-full min-w-[680px] text-xs tabular-nums">
          <thead className={`text-[11px] ${MUTED}`}>
            <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
              <th className={HEAD}>Quem inicia</th><th className={HEAD}>Quem atende</th><th className={HEAD}>Aplicação</th><th className={`${HEAD} text-right`}>Volume</th><th className={HEAD}>Última vez</th><th className={HEAD}>Observação</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
            {data.rows.map((r, n) => (
              <tr key={n}>
                <Host host={r.client} onAsset={onAsset} />
                <Host host={r.server} onAsset={onAsset} />
                <td className="py-2 pr-3">{r.app}{r.port == null && <span className={`block text-[11px] ${MUTED}`}>Sentido não identificado</span>}</td>
                <td className="py-2 pr-3 text-right whitespace-nowrap">{formatBytes(r.bytes)}<span className={`block text-[11px] ${MUTED}`}>{many(r.samples, 'amostra', 'amostras')}</span></td>
                <td className="py-2 pr-3 whitespace-nowrap">{when(r.last_seen)}</td>
                <td className="py-2 pr-3">
                  <span className="flex flex-wrap gap-x-3 gap-y-1">
                    {r.verdict === 'deny' && <Badge icon={Ban} tone="bad">Proibida: {r.rule}</Badge>}
                    {r.verdict === 'uncovered' && <Badge icon={CircleHelp} tone="muted">Sem regra</Badge>}
                    {r.new && <Badge icon={Sparkles} tone="warn">Nova</Badge>}
                    {r.attempt && <Badge icon={X} tone="muted">Só tentativas</Badge>}
                    {r.rare && !r.attempt && <Badge icon={TriangleAlert} tone="warn">Rara</Badge>}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.total > data.rows.length && <p className={`mt-3 text-[11px] ${MUTED}`}>Mostrando as {data.rows.length} maiores de {formatNumber(data.total, 0)}. O CSV traz todas.</p>}
    </>
  );
}

function AssetSearch({ request, days, onAsset }) {
  const [text, setText] = useState('');
  const [found, setFound] = useState(null);
  useEffect(() => {
    if (text.trim().length < 2) {
      setFound(null);
      return undefined;
    }
    let alive = true;
    const timer = setTimeout(() => request(`/assets?days=${days}&q=${encodeURIComponent(text)}`).then((d) => alive && setFound(d)).catch(() => alive && setFound([])), 300);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, days]);
  const pick = (ip) => {
    setText('');
    onAsset(ip);
  };
  return (
    <div className="relative">
      <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
      <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && found?.[0] && pick(found[0].ip)} placeholder="Servidor, por nome ou IP" aria-label="Buscar servidor" className={`${INPUT} !pl-9 w-64`} />
      {found && (
        <ul className="absolute z-20 mt-1 w-80 max-h-80 overflow-auto rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 shadow-xl p-1.5 text-xs">
          {found.map((a) => (
            <li key={a.ip}>
              <button onClick={() => pick(a.ip)} className="w-full text-left px-3 py-2 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-700">
                <b>{a.name || a.ip}</b> {a.name && <span className={`font-mono ${MUTED}`}>{a.ip}</span>}
                <span className={`block text-[11px] ${MUTED}`}>atende {a.serves}, usa {a.uses}, {formatBytes(a.bytes)}</span>
              </button>
            </li>
          ))}
          {!found.length && <li className={`px-3 py-2 ${MUTED}`}>Nenhum ativo com tráfego no período.</li>}
        </ul>
      )}
    </div>
  );
}

function DependencyMap({ request, download, days, asset, onAsset, only, onOnly }) {
  const [level, setLevel] = useState('site');
  const [focus, setFocus] = useState(null);
  const filter = `days=${days}&only=${only}`;
  const at = asset || focus;
  const [graph, graphError] = useData(request, `/graph?${filter}&level=${asset ? 'asset' : level}${at ? `&focus=${encodeURIComponent(at)}` : ''}`);
  const list = `${filter}${asset ? `&ip=${encodeURIComponent(asset)}` : ''}`;
  const [data, error] = useData(request, `/conversations?${list}`);
  const [failure, setFailure] = useState('');
  if (graphError || error) return <Failure>{graphError || error}</Failure>;
  if (!graph || !data) return <div className={`${CARD} h-80 animate-pulse`} />;
  if (!graph.first_day) return <Panel title="Mapa de dependências"><p className={`text-xs ${MUTED}`}>Ainda não há conversas. O mapa é montado a cada hora cheia, a partir do sFlow.</p></Panel>;
  const { counts } = data;
  const name = data.asset?.name || asset;
  const choose = (value) => (n) => (value === 'asset' ? /^[0-9a-f.:]+$/i.test(n.key) ? onAsset(n.key) : setFocus(focus === n.key ? null : n.key) : setFocus(focus === n.key ? null : n.key));
  const focusLabel = graph.nodes.find((n) => n.key === focus)?.label;
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <AssetSearch request={request} days={days} onAsset={onAsset} />
        <Segmented
          options={[
            { value: 'all', label: `Todas ${counts.all}` },
            { value: 'new', label: `Novas ${data.comparable ? counts.new : '–'}` },
            ...(data.has_policy ? [{ value: 'deny', label: `Proibidas ${counts.deny}` }, { value: 'uncovered', label: `Sem regra ${counts.uncovered}` }] : []),
            { value: 'rare', label: `Raras ${counts.rare}` },
            { value: 'attempt', label: `Só tentativas ${counts.attempt}` },
          ]}
          value={only}
          onChange={onOnly}
        />
      </div>
      <Panel
        title={asset ? `Dependências de ${name}` : 'Quem depende de quem'}
        hint={
          only === 'new' && !data.comparable
            ? `Para dizer o que é novo é preciso ${data.needed_days} dias de histórico; há ${data.history_days}.`
            : `De ${day(data.since)} a ${day(data.until)}, estimado pelo sFlow. A seta vai de quem inicia para quem atende.${data.comparable ? ` Nova: não vista de ${day(data.before)} até o início do período.` : ''}`
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            {asset ? (
              <button onClick={() => onAsset('')} className={BTN.ghost}>Voltar ao mapa</button>
            ) : (
              <>
                {focus && <button onClick={() => setFocus(null)} className={BTN.ghost}>Ver todos</button>}
                <Segmented options={LEVELS} value={level} onChange={(v) => { setLevel(v); setFocus(null); }} />
              </>
            )}
          </div>
        }
      >
        {focusLabel && !asset && <p className="mb-2 text-xs">Só as dependências de <b>{focusLabel}</b>.</p>}
        {graph.edges.length ? (
          <DependencyGraph data={graph} focus={at} onSelect={choose(asset ? 'asset' : level)} />
        ) : (
          <p className={`text-xs ${MUTED}`}>
            {graph.nodes.length ? `Todo o tráfego deste filtro fica dentro de ${graph.nodes[0].label}. Veja por sub-rede ou por ativo.` : 'Nenhuma conversa neste filtro.'}
          </p>
        )}
        {graph.more_nodes > 0 && <p className={`mt-3 text-[11px] ${MUTED}`}>Os {graph.nodes.length} com mais tráfego. {many(graph.more_nodes, 'outro ficou', 'outros ficaram')} de fora do desenho, mas estão na lista e no CSV.</p>}
      </Panel>
      <Panel
        title="Conversas"
        hint={data.asset ? [data.asset.name && asset, data.asset.site, data.asset.network, data.asset.vlan && `VLAN ${data.asset.vlan}`].filter(Boolean).join(', ') : 'Clique em um ativo para ver só as dependências dele'}
        action={
          <button onClick={() => download(`/conversations.csv?${list}`).then(() => setFailure('')).catch((e) => setFailure(e.message))} className={BTN.primary}>
            <Download className="w-3.5 h-3.5" />
            {asset ? 'Exportar dependências' : 'Exportar CSV'}
          </button>
        }
      >
        {failure && <Failure>{failure}</Failure>}
        <div className="mb-4"><RareNotice info={data} /></div>
        <Conversations data={data} onAsset={onAsset} />
      </Panel>
    </>
  );
}

function Matrix({ request, download, days, sites }) {
  const [site, setSite] = useState('');
  const [picked, setPicked] = useState(null);
  const [failure, setFailure] = useState('');
  const query = `days=${days}${site && `&site_id=${site}`}`;
  const [data, error] = useData(request, `/vlans?${query}`);
  if (error) return <Failure>{error}</Failure>;
  if (!data) return <div className={`${CARD} h-80 animate-pulse`} />;
  const cells = new Map(data.cells.map((c) => [`${c.client}>${c.server}`, c]));
  const max = Math.max(1, ...data.cells.map((c) => c.bytes));
  const label = (key) => data.vlans.find((v) => v.key === key)?.label;
  const chosen = picked && cells.get(picked);
  return (
    <Panel
      title="Matriz entre VLANs"
      hint="Linha: quem inicia. Coluna: quem atende. Quanto mais forte a cor, maior o volume."
      action={
        <div className="flex flex-wrap items-center gap-2">
          <select value={site} onChange={(e) => { setSite(e.target.value); setPicked(null); }} aria-label="Localidade" className={INPUT}>
            <option value="">Todas as localidades</option>
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <button onClick={() => download(`/vlans.csv?${query}`).then(() => setFailure('')).catch((e) => setFailure(e.message))} className={BTN.primary}><Download className="w-3.5 h-3.5" />Exportar CSV</button>
        </div>
      }
    >
      {failure && <Failure>{failure}</Failure>}
      {!data.vlans.length ? (
        <p className={`text-xs ${MUTED}`}>Nenhuma conversa no período.</p>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="text-xs tabular-nums border-separate border-spacing-0.5">
              <thead>
                <tr>
                  <td />
                  {data.vlans.map((v) => <th key={v.key} scope="col" className="px-2 pb-1 font-semibold text-[11px] max-w-32">{v.label}</th>)}
                </tr>
              </thead>
              <tbody>
                {data.vlans.map((a) => (
                  <tr key={a.key}>
                    <th scope="row" className="pr-3 text-left font-semibold text-[11px] whitespace-nowrap">{a.label}</th>
                    {data.vlans.map((b) => {
                      const key = `${a.key}>${b.key}`;
                      const c = cells.get(key);
                      return (
                        <td key={b.key} className="p-0">
                          {c ? (
                            <button
                              onClick={() => setPicked(picked === key ? null : key)}
                              title={`${a.label} → ${b.label}: ${formatBytes(c.bytes)}, ${many(c.conversations, 'conversa', 'conversas')}`}
                              aria-pressed={picked === key}
                              className={`w-full min-w-24 h-11 px-2 rounded-lg font-semibold text-slate-900 dark:text-white hover:ring-2 ring-emerald-500 ${picked === key ? 'ring-2' : ''}`}
                              style={{ background: `color-mix(in srgb, var(--viz-1) ${Math.round(8 + 42 * Math.sqrt(c.bytes / max))}%, transparent)` }}
                            >
                              {formatBytes(c.bytes)}
                              {c.deny > 0 && <Ban aria-label="Tem tráfego proibido" className="inline w-3 h-3 ml-1 text-rose-600 dark:text-rose-300" />}
                            </button>
                          ) : (
                            <span className="block min-w-24 h-11 rounded-lg bg-slate-100/60 dark:bg-slate-900/40" />
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {chosen && (
            <p className="mt-4 text-xs" aria-live="polite">
              <b>{label(chosen.client)} → {label(chosen.server)}:</b> {formatBytes(chosen.bytes)} em {many(chosen.conversations, 'conversa', 'conversas')}. Principais: {chosen.apps.join(', ')}.
              {chosen.new > 0 && ` Novas: ${chosen.new}.`}{chosen.deny > 0 && ` Proibidas pela política: ${chosen.deny}.`}
            </p>
          )}
          <p className={`my-4 text-[11px] ${MUTED}`}>
            A VLAN de um ativo vem da porta de acesso onde ele aparece. Para servidores ligados a switches sem sFlow, informe a VLAN da rede em Coleta sFlow, Redes e ativos conhecidos. Tentativas sem resposta ficam fora.
          </p>
          <RareNotice info={data} />
        </>
      )}
    </Panel>
  );
}

const SIDE = { kind: 'any', value: '' };
const RULE = { name: '', action: 'allow', src: SIDE, dst: SIDE, protocol: '', port_from: '', port_to: '' };
const zoneOf = ({ kind, value }) => (['any', 'internet', 'aws'].includes(kind) ? kind : `${kind}:${value}`);
const sideOf = (zone) => {
  const i = zone.indexOf(':');
  return i < 0 ? { kind: zone, value: '' } : { kind: zone.slice(0, i), value: zone.slice(i + 1) };
};

function Zone({ label, value, onChange, sites }) {
  return (
    <fieldset className="text-[11px]">
      <legend className="mb-1">{label}</legend>
      <span className="flex gap-1.5">
        <select aria-label={`${label}: tipo`} value={value.kind} onChange={(e) => onChange({ kind: e.target.value, value: e.target.value === 'site' ? String(sites[0]?.id || '') : '' })} className={INPUT}>
          <option value="any">Qualquer lugar</option>
          <option value="vlan">VLAN</option>
          <option value="net">Rede ou IP</option>
          <option value="site">Localidade</option>
          <option value="internet">Internet, com AWS</option>
          <option value="aws">Só AWS</option>
        </select>
        {value.kind === 'site' && (
          <select aria-label={`${label}: localidade`} value={value.value} onChange={(e) => onChange({ ...value, value: e.target.value })} className={INPUT}>
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        )}
        {['vlan', 'net'].includes(value.kind) && (
          <input required aria-label={`${label}: ${value.kind === 'vlan' ? 'número da VLAN' : 'rede ou IP'}`} value={value.value} onChange={(e) => onChange({ ...value, value: e.target.value })} placeholder={value.kind === 'vlan' ? '30' : '10.0.0.0/24'} className={`${INPUT} ${value.kind === 'vlan' ? 'w-20' : 'w-36'}`} />
        )}
      </span>
    </fieldset>
  );
}

function Policy({ request, days, isAdmin, sites, onShow }) {
  const [data, error, reload] = useData(request, `/policy?days=${days}`);
  const [form, setForm] = useState(RULE);
  const [failure, setFailure] = useState('');
  if (error) return <Failure>{error}</Failure>;
  if (!data) return <div className={`${CARD} h-80 animate-pulse`} />;
  const run = async (path, options) => {
    try {
      await request(path, options);
      setFailure('');
      reload();
      return true;
    } catch (e) {
      setFailure(e.message);
      return false;
    }
  };
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const number = (v) => (v === '' || v == null ? null : Number(v));
  const save = async (e) => {
    e.preventDefault();
    const { id, ...rest } = form;
    const body = { name: rest.name, action: rest.action, src: zoneOf(rest.src), dst: zoneOf(rest.dst), protocol: number(rest.protocol), port_from: number(rest.port_from), port_to: number(rest.port_to) };
    if (await run(id ? `/policy/${id}` : '/policy', { method: id ? 'PUT' : 'POST', body })) setForm(RULE);
  };
  const edit = (r) => setForm({ id: r.id, name: r.name, action: r.action, src: sideOf(r.src), dst: sideOf(r.dst), protocol: r.protocol ?? '', port_from: r.port_from ?? '', port_to: r.port_to === r.port_from ? '' : r.port_to });
  const ports = (r) => (r.port_from ? ` ${r.port_from}${r.port_to > r.port_from ? `-${r.port_to}` : ''}` : '');
  return (
    <Panel title="Política esperada" hint="Diga o que deveria e o que não deveria acontecer, e compare com o observado. É só uma comparação: nada é bloqueado.">
      {isAdmin && (
        <form onSubmit={save} className={`flex flex-wrap items-end gap-2 mb-5 ${MUTED}`}>
          <label className="text-[11px]">Nome<input required maxLength={120} value={form.name} onChange={set('name')} placeholder="Estações para o ERP" className={`${INPUT} block mt-1 w-44`} /></label>
          <label className="text-[11px]">
            Tráfego
            <select value={form.action} onChange={set('action')} className={`${INPUT} block mt-1`}><option value="allow">Esperado</option><option value="deny">Proibido</option></select>
          </label>
          <Zone label="Quem inicia" value={form.src} onChange={(src) => setForm({ ...form, src })} sites={sites} />
          <Zone label="Quem atende" value={form.dst} onChange={(dst) => setForm({ ...form, dst })} sites={sites} />
          <label className="text-[11px]">
            Protocolo
            <select value={form.protocol} onChange={(e) => setForm({ ...form, protocol: e.target.value, ...(e.target.value === '1' && { port_from: '', port_to: '' }) })} className={`${INPUT} block mt-1`}><option value="">Todos</option><option value="6">TCP</option><option value="17">UDP</option><option value="1">ICMP</option></select>
          </label>
          <label className="text-[11px]">Porta<input type="number" min="1" max="65535" disabled={String(form.protocol) === '1'} value={form.port_from} onChange={set('port_from')} placeholder="todas" className={`${INPUT} block mt-1 w-24`} /></label>
          <label className="text-[11px]">até<input type="number" min="1" max="65535" disabled={!form.port_from} value={form.port_to} onChange={set('port_to')} className={`${INPUT} block mt-1 w-24`} /></label>
          <button className={BTN.primary}>{form.id ? 'Salvar regra' : 'Adicionar regra'}</button>
          {form.id && <button type="button" onClick={() => setForm(RULE)} className={BTN.ghost}>Cancelar</button>}
        </form>
      )}
      {failure && <Failure>{failure}</Failure>}
      {!data.rules.length ? (
        <p className={`text-xs ${MUTED}`}>Nenhuma regra. Comece pelo que é proibido, como visitantes acessando servidores.</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-2 mb-3">
            <button onClick={() => onShow('deny')} className={data.counts.deny ? BTN.danger : BTN.ghost}>{many(data.counts.deny, 'conversa proibida observada', 'conversas proibidas observadas')}</button>
            <button onClick={() => onShow('uncovered')} className={BTN.ghost}>{many(data.counts.uncovered, 'conversa sem regra', 'conversas sem regra')}</button>
          </div>
          <p className={`mb-2 text-[11px] ${MUTED}`}>Vale a primeira regra que combinar, de cima para baixo.</p>
          <ol className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
            {data.rules.map((r, n) => (
              <li key={r.id} className="py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className={`w-5 tabular-nums ${MUTED}`}>{n + 1}</span>
                {r.action === 'deny' ? <Badge icon={Ban} tone="bad">Proibido</Badge> : <Badge icon={Check} tone="good">Esperado</Badge>}
                <span className="font-semibold">{r.name}</span>
                <span className={MUTED}>{r.src_label} → {r.dst_label}, {r.protocol ? PROTOCOLS[r.protocol] : 'todos os protocolos'}{ports(r)}</span>
                <span className="ml-auto tabular-nums">{r.conversations ? `${many(r.conversations, 'conversa', 'conversas')}, ${formatBytes(r.bytes)}` : 'Não observado no período'}</span>
                {isAdmin && (
                  <span className="flex">
                    <button disabled={!n} onClick={() => run(`/policy/${r.id}/up`, { method: 'POST' })} aria-label={`Subir ${r.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600 disabled:opacity-30"><ArrowUp className="w-3.5 h-3.5" /></button>
                    <button onClick={() => edit(r)} aria-label={`Editar ${r.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                    <button onClick={() => window.confirm(`Remover a regra ${r.name}?`) && run(`/policy/${r.id}`, { method: 'DELETE' })} aria-label={`Remover ${r.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
                  </span>
                )}
              </li>
            ))}
          </ol>
        </>
      )}
    </Panel>
  );
}

function Settings({ request, isAdmin }) {
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  useEffect(() => {
    request('/settings').then(setForm).catch((e) => setMessage(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!form) return message ? <Failure>{message}</Failure> : null;
  const save = (e) => {
    e.preventDefault();
    request('/settings', { method: 'PUT', body: { rare_samples: Number(form.rare_samples), internet_detail: Number(form.internet_detail) } })
      .then((d) => { setForm(d); setMessage('Alterações salvas.'); })
      .catch((err) => setMessage(err.message));
  };
  const field = (key, label, hint, min, max) => (
    <label className="text-xs font-semibold max-w-xs">
      {label}
      <input required type="number" min={min} max={max} value={form[key]} onChange={(e) => { setMessage(''); setForm({ ...form, [key]: e.target.value }); }} className={`${INPUT} block w-full mt-1.5 font-normal`} />
      <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>
    </label>
  );
  return (
    <Panel title="Ajustes" hint="O tempo de guarda fica em Automação.">
      <form onSubmit={save}>
        <fieldset disabled={!isAdmin} className="flex flex-wrap gap-5">
          {field('rare_samples', 'Conversa rara: até quantas amostras', 'Somadas no período escolhido', 1, 1000)}
          {field('internet_detail', 'IPs da internet guardados por ativo', 'Os mais usados de cada dia; o resto entra somado como Internet', 0, 500)}
        </fieldset>
        <div className="mt-4 flex items-center gap-3">
          {isAdmin && <button className={BTN.primary}>Salvar ajustes</button>}
          {message && <span role="status" className={`text-xs ${MUTED}`}>{message}</span>}
        </div>
      </form>
    </Panel>
  );
}

export default function DependenciesView({ authFetch, isAdmin, sites }) {
  const [tab, setTab] = useState('map');
  const [days, setDays] = useState(7);
  const [asset, setAsset] = useState('');
  const [only, setOnly] = useState('all');
  const send = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/dependencies${path}`, { ...options, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(Array.isArray(detail) ? detail[0].msg.replace('Value error, ', '') : detail || 'Não foi possível concluir. Tente novamente.');
    }
    return res;
  };
  const request = async (path, options) => {
    const res = await send(path, options);
    return res.status === 204 ? null : res.json();
  };
  const download = async (path) => {
    const res = await send(path);
    const url = URL.createObjectURL(await res.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = /filename="(.+)"/.exec(res.headers.get('Content-Disposition') || '')?.[1] || 'dependencias.csv';
    link.click();
    URL.revokeObjectURL(url);
  };
  const show = (filter) => {
    setOnly(filter);
    setAsset('');
    setTab('map');
  };
  return (
    <div className="space-y-6">
      <PageHeader icon={Workflow} title="Dependências" subtitle="Quem usa qual serviço, o que é novo e o que foge do esperado">
        <Segmented options={PERIODS} value={days} onChange={setDays} />
        <Segmented options={[{ value: 'map', label: 'Mapa' }, { value: 'vlans', label: 'VLANs' }, { value: 'policy', label: 'Política' }]} value={tab} onChange={setTab} />
      </PageHeader>
      {tab === 'map' && <DependencyMap request={request} download={download} days={days} asset={asset} onAsset={setAsset} only={only} onOnly={setOnly} />}
      {tab === 'vlans' && <Matrix request={request} download={download} days={days} sites={sites} />}
      {tab === 'policy' && (
        <>
          <Policy request={request} days={days} isAdmin={isAdmin} sites={sites} onShow={show} />
          <Settings request={request} isAdmin={isAdmin} />
        </>
      )}
    </div>
  );
}
