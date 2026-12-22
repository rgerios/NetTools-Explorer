import React, { useEffect, useState } from 'react';
import { AlertTriangle, ArrowDownToLine, Check, ChevronDown, CircleHelp, Gauge, Hourglass, Moon, Trash2, Zap } from 'lucide-react';
import TrendChart from './TrendChart';
import { RankBars, formatNumber } from './charts';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const MUTED = 'text-slate-500 dark:text-slate-400';
const HEAD = 'pb-2 pr-3 font-medium';
const PERIODS = [{ value: 7, label: '7 dias' }, { value: 30, label: '30 dias' }, { value: 90, label: '90 dias' }];
const SIDE = { in: 'entrada', out: 'saída' };
const ROLES = { access: 'Acesso', internal: 'Entre switches', edge: 'Saída da rede' };
const TONE = { good: 'text-emerald-700 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: MUTED };
const STATE = {
  saturated: [AlertTriangle, 'bad', 'Saturado'],
  peaks: [Zap, 'warn', 'Picos acima do limite'],
  ok: [Check, 'good', 'Normal'],
  idle: [Moon, 'muted', 'Ocioso'],
  'few-data': [Hourglass, 'muted', 'Menos de 1 dia de dados'],
  'no-speed': [CircleHelp, 'muted', 'Velocidade desconhecida'],
};

const day = (d) => new Date(`${d}T12:00:00`).toLocaleDateString('pt-BR');
const when = (v) => (v ? new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : 'nunca');
const rate = (bps) => (bps >= 1e9 ? `${formatNumber(bps / 1e9, 2)} Gbit/s` : bps >= 1e6 ? `${formatNumber(bps / 1e6, 1)} Mbit/s` : `${formatNumber(bps / 1e3, 0)} kbit/s`);
const volume = (b) => (b >= 1e12 ? `${formatNumber(b / 1e12, 2)} TB` : b >= 1e9 ? `${formatNumber(b / 1e9, 1)} GB` : `${formatNumber(b / 1e6, 0)} MB`);

function State({ value }) {
  const [Icon, tone, label] = STATE[value];
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold ${TONE[tone]}`}>
      <Icon className="w-3.5 h-3.5 shrink-0" />
      {label}
    </span>
  );
}

function forecastText(p) {
  switch (p.status) {
    case 'learning': return { title: `Precisa de ${p.needed_days} dias`, note: `Histórico atual: ${p.history_days}` };
    case 'reached': return { title: 'Já no limite', tone: 'bad' };
    case 'growing': return { title: day(p.date), tone: 'warn', note: `Entre ${day(p.earliest)} e ${p.latest ? day(p.latest) : `depois de ${day(p.horizon)}`}` };
    case 'beyond': return { title: 'Crescendo, sem data', note: p.earliest ? `No pior caso, ${day(p.earliest)}` : `Não chega ao limite até ${day(p.horizon)}` };
    case 'stable': return { title: 'Sem crescimento claro' };
    case 'falling': return { title: 'Em queda' };
    default: return { title: '–' };
  }
}

function Usage({ bps, capacity }) {
  return (
    <td className="py-2.5 pr-3 text-right whitespace-nowrap">
      <span className="font-semibold">{capacity ? `${formatNumber((100 * bps) / capacity, bps / capacity < 0.1 ? 1 : 0)}%` : '–'}</span>
      <span className={`block text-[11px] ${MUTED}`}>{rate(bps)}</span>
    </td>
  );
}

function Details({ link, request, isAdmin, onUsage, onSaved }) {
  const [side, setSide] = useState(link.projection.side || link.worst);
  const [trend, setTrend] = useState(null);
  const [capacity, setCapacity] = useState(link.capacity_bps ? String(link.capacity_bps / 1e6) : '');
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    setTrend(null);
    request(`/links/${link.id}/trend?side=${side}`).then((d) => alive && setTrend(d)).catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [link.id, side, link.capacity_bps]);
  const save = async (e) => {
    e.preventDefault();
    try {
      await request(`/links/${link.id}`, { method: 'PATCH', body: { capacity_mbps: capacity ? Number(capacity) : null } });
      setError('');
      onSaved();
    } catch (err) {
      setError(err.message);
    }
  };
  const text = trend && forecastText(trend);
  const share = (v) => `${v >= 0 ? '+' : ''}${formatNumber(v / 1e6, 1)}`;
  return (
    <div className="py-4 space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented options={[{ value: 'in', label: 'Entrada' }, { value: 'out', label: 'Saída' }]} value={side} onChange={setSide} />
        <button onClick={() => onUsage({ interfaceId: link.id, direction: side, hours: 168 })} className={BTN.ghost}>Ver quem usa o link</button>
        {isAdmin && (
          <form onSubmit={save} className="flex flex-wrap items-center gap-2 ml-auto text-xs">
            <label className="flex items-center gap-2" title="Para links de internet ou de operadora, mais lentos que a porta do switch">
              Velocidade contratada (Mbit/s)
              <input type="number" min="0.1" step="any" value={capacity} onChange={(e) => setCapacity(e.target.value)} placeholder={link.speed_bps ? String(link.speed_bps / 1e6) : ''} className={`${INPUT} w-28`} />
            </label>
            <button className={BTN.secondary}>Salvar</button>
          </form>
        )}
      </div>
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {trend && (trend.points.length > 1 && trend.limit_bps ? <TrendChart points={trend.points} limit={trend.limit_bps} /> : <p className={`text-xs ${MUTED}`}>O gráfico de tendência aparece depois de duas semanas completas de coleta.</p>)}
      {trend && (
        <p className="text-xs text-slate-600 dark:text-slate-300">
          <b>{trend.status === 'growing' ? `Chega ao limite em ${text.title}` : text.title}.</b> {text.note && `${text.note}. `}
          {trend.used_from && (
            <>
              Ritmo de {share(trend.monthly_growth)} Mbit/s por mês (de {share(trend.monthly_growth - trend.monthly_margin)} a {share(trend.monthly_growth + trend.monthly_margin)}), calculado com {trend.history_days} dias, de {day(trend.used_from)} a {day(trend.used_until)}. Supõe que o ritmo atual continue.
            </>
          )}
        </p>
      )}
    </div>
  );
}

const FILTERS = { '': () => true, saturated: (l) => ['saturated', 'peaks'].includes(l.state), growing: (l) => ['growing', 'reached'].includes(l.projection.status), idle: (l) => l.state === 'idle' };

function Links({ request, days, isAdmin, onUsage }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('');
  const [access, setAccess] = useState(false);
  const [open, setOpen] = useState(null);
  const load = () => request(`/links?days=${days}`).then((d) => { setData(d); setError(''); }).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);
  if (error) return <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>;
  if (!data) return <div className={`${CARD} h-56 animate-pulse`} />;
  const pool = data.links.filter((l) => access || l.role !== 'access');
  const count = (key) => pool.filter(FILTERS[key]).length;
  const use = (l) => l.sides[l.worst].p95_bps / (l.capacity_bps || l.speed_bps || Infinity);
  const shown = pool.filter(FILTERS[filter]).sort((a, b) => use(b) - use(a));
  return (
    <Panel
      title="Uso dos links"
      hint={`Medido pelos contadores, no sentido mais usado. p95: em 95% do tempo o uso ficou abaixo disso, em médias de ${data.p95_minutes} minutos.`}
      action={
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" checked={access} onChange={(e) => setAccess(e.target.checked)} className="w-4 h-4 accent-emerald-600" />
            Incluir portas de acesso
          </label>
          <Segmented
            options={[{ value: '', label: `Todos ${count('')}` }, { value: 'saturated', label: `No limite ${count('saturated')}` }, { value: 'growing', label: `Com data prevista ${count('growing')}` }, { value: 'idle', label: `Ociosos ${count('idle')}` }]}
            value={filter}
            onChange={setFilter}
          />
        </div>
      }
    >
      {shown.length === 0 ? (
        <p className={`text-xs ${MUTED}`}>{data.links.length ? 'Nenhum link neste filtro.' : 'Ainda não há contadores sFlow no período.'}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[660px] text-xs tabular-nums">
            <thead className={`text-[11px] ${MUTED}`}>
              <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                <th className={HEAD}>Link</th>
                <th className={HEAD}>Situação</th>
                <th className={HEAD}>Chega a {formatNumber(data.limit_pct, 0)}% em</th>
                <th className={`${HEAD} text-right`}>Média</th>
                <th className={`${HEAD} text-right`}>p95</th>
                <th className={`${HEAD} text-right`}>Pico</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {shown.map((l) => {
                const s = l.sides[l.worst];
                const capacity = l.capacity_bps || l.speed_bps;
                const f = forecastText(l.projection);
                return (
                  <React.Fragment key={l.id}>
                    <tr>
                      <td className="py-2.5 pr-3">
                        <button onClick={() => setOpen(open === l.id ? null : l.id)} aria-expanded={open === l.id} className="font-semibold hover:underline text-left">{l.name} de {l.switch_name}</button>
                        <span className={`block text-[11px] ${MUTED}`}>
                          {[ROLES[l.role], l.site_name, capacity && `${rate(capacity)}${l.capacity_bps ? ' contratados' : ''}`].filter(Boolean).join(', ')}
                        </span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <State value={l.state} />
                        <span className={`block text-[11px] ${MUTED}`}>{SIDE[l.worst]}{s.above_pct > 0 && `, ${formatNumber(s.above_pct, s.above_pct < 1 ? 2 : 0)}% do tempo acima do limite`}</span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className={`font-semibold ${TONE[f.tone] || ''}`}>{f.title}</span>
                        {f.note && <span className={`block text-[11px] ${MUTED}`}>{f.note}{l.projection.side !== l.worst && ` (${SIDE[l.projection.side]})`}</span>}
                      </td>
                      <Usage bps={s.avg_bps} capacity={capacity} />
                      <Usage bps={s.p95_bps} capacity={capacity} />
                      <Usage bps={s.peak_bps} capacity={capacity} />
                      <td className="py-2.5 text-right">
                        <button onClick={() => setOpen(open === l.id ? null : l.id)} aria-label={`Tendência de ${l.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600">
                          <ChevronDown className={`w-4 h-4 transition ${open === l.id ? 'rotate-180' : ''}`} />
                        </button>
                      </td>
                    </tr>
                    {open === l.id && (
                      <tr>
                        <td colSpan={7}><Details link={l} request={request} isAdmin={isAdmin} onUsage={onUsage} onSaved={load} /></td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

const CATEGORIES = { between: 'Entre localidades', inside: 'Dentro da mesma localidade', internet: 'Internet', aws: 'AWS', unknown: 'Não identificado' };

function Traffic({ request, days, onConfig }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [category, setCategory] = useState('');
  useEffect(() => {
    let alive = true;
    request(`/traffic?days=${days}`).then((d) => alive && (setData(d), setError(''))).catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);
  if (error) return <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>;
  if (!data) return <div className={`${CARD} h-56 animate-pulse`} />;
  if (!data.total_bytes) return <Panel title="Para onde vai o tráfego"><p className={`text-xs ${MUTED}`}>Ainda não há tráfego resumido por hora no período.</p></Panel>;
  const share = (b) => `${volume(b)}, ${formatNumber((100 * b) / data.total_bytes, 1)}%`;
  const total = data.costs.reduce((sum, c) => sum + c.cost_month, 0);
  const money = (v) => `${data.currency} ${v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const pairs = data.pairs.filter((p) => !category || p.category === category);
  return (
    <>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Panel title="Para onde vai o tráfego" hint={`Volume estimado pelo sFlow em ${formatNumber(data.covered_days, 1)} dias. Clique para filtrar os trajetos.`}>
          <RankBars
            items={Object.entries(CATEGORIES).filter(([k]) => data.categories[k]).sort((a, b) => data.categories[b[0]] - data.categories[a[0]]).map(([k, label]) => ({ key: k, label, value: data.categories[k], text: share(data.categories[k]) }))}
            onSelect={(k) => setCategory(category === k ? '' : k)}
          />
          <p className={`mt-4 text-[11px] ${MUTED}`}>
            {data.small_bytes > 0 && `Do não identificado, ${volume(data.small_bytes)} são conversas pequenas, guardadas somadas. `}
            Para identificar mais, informe a localidade das redes em Coleta sFlow. Uma VPC da AWS acessada por VPN usa IPs privados: cadastre a rede dela lá também.
            {!data.aws_ready && ' As faixas da AWS ainda não foram carregadas, então a AWS aparece como internet.'}
          </p>
        </Panel>
        <Panel title="Custo estimado de transferência" hint="Por mês, mantendo o ritmo do período">
          {data.costs.length === 0 ? (
            <div className="space-y-3">
              <p className={`text-xs ${MUTED}`}>{data.covered_days < 1 ? 'Precisa de pelo menos um dia de coleta.' : 'Opcional. Cadastre os preços que você paga para ver a estimativa.'}</p>
              {data.covered_days >= 1 && <button onClick={onConfig} className={BTN.secondary}>Cadastrar preços</button>}
            </div>
          ) : (
            <>
              <div className="text-3xl font-bold tracking-tight tabular-nums mb-4">{money(total)}</div>
              <RankBars items={data.costs.map((c) => ({ key: String(c.id), label: c.name, value: c.cost_month, text: `${money(c.cost_month)}, ${formatNumber(c.gb_month, 0)} GB` }))} />
              <p className={`mt-4 text-[11px] ${MUTED}`}>Baseado em amostras e nos preços cadastrados; não substitui a fatura. 1 GB = 1024³ bytes, como na AWS. Cada volume usa só o preço mais específico.</p>
            </>
          )}
        </Panel>
      </div>
      <Panel title="Trajetos" hint={category ? CATEGORIES[category] : 'De onde sai e para onde vai cada volume'} action={category && <button onClick={() => setCategory('')} className={BTN.ghost}>Mostrar todos</button>}>
        <div className="overflow-x-auto max-h-[480px]">
          <table className="w-full min-w-[560px] text-xs tabular-nums">
            <thead className={`text-[11px] ${MUTED}`}>
              <tr className="border-b border-slate-200 dark:border-slate-700 text-left">
                <th className={HEAD}>De</th><th className={HEAD}>Para</th><th className={HEAD}>Tipo</th><th className={`${HEAD} text-right`}>Volume</th><th className={`${HEAD} text-right`}>Do total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {pairs.map((p) => (
                <tr key={`${p.src}>${p.dst}`}>
                  <td className="py-2 pr-3 font-semibold">{p.src}</td>
                  <td className="py-2 pr-3 font-semibold">{p.dst}</td>
                  <td className="py-2 pr-3">{CATEGORIES[p.category]}</td>
                  <td className="py-2 pr-3 text-right">{volume(p.bytes)}</td>
                  <td className="py-2 pr-3 text-right">{formatNumber(p.pct, 1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data.more_pairs > 0 && <p className={`mt-3 text-[11px] ${MUTED}`}>Mais {data.more_pairs} trajetos menores não listados.</p>}
      </Panel>
    </>
  );
}

const NUMBERS = [
  ['limit_pct', 'Limite de planejamento (%)', 10, 100, 'Do link. Acima dele o link é saturado, e é o alvo da projeção'],
  ['idle_pct', 'Ocioso abaixo de (%)', 0, 50, 'p95 do link'],
  ['min_history_days', 'Histórico mínimo (dias)', 28, 365, 'Antes disso nenhuma data é mostrada'],
  ['trend_days', 'Histórico usado (dias)', 28, 730, 'O mais antigo é ignorado na tendência'],
  ['horizon_factor', 'Alcance (vezes o histórico)', 0.5, 5, 'Projetar muito além do histórico engana'],
  ['horizon_days', 'Alcance máximo (dias)', 30, 1095, 'Mesmo com histórico longo'],
  ['min_day_coverage_pct', 'Cobertura mínima do dia (%)', 10, 100, 'Dias com menos coleta ficam fora'],
];

function Settings({ request, isAdmin }) {
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState('');
  useEffect(() => {
    request('/settings').then(setForm).catch((e) => setMessage(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!form) return null;
  const set = (key) => (e) => {
    setMessage('');
    setForm({ ...form, [key]: e.target.value });
  };
  const save = (e) => {
    e.preventDefault();
    request('/settings', { method: 'PUT', body: { ...form, ...Object.fromEntries(NUMBERS.map(([k]) => [k, Number(form[k])])) } })
      .then((d) => { setForm(d); setMessage('Alterações salvas.'); })
      .catch((err) => setMessage(err.message));
  };
  return (
    <Panel title="Limites e projeção">
      <form onSubmit={save}>
        <fieldset disabled={!isAdmin} className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {NUMBERS.map(([key, label, min, max, hint]) => (
            <label key={key} className="text-xs font-semibold">
              {label}
              <input required type="number" step="any" min={min} max={max} value={form[key]} onChange={set(key)} className={`${INPUT} block w-full mt-1.5 font-normal`} />
              <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>
            </label>
          ))}
          <label className="text-xs font-semibold">
            Moeda
            <input required maxLength={8} value={form.currency} onChange={set('currency')} className={`${INPUT} block w-full mt-1.5 font-normal`} />
            <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>Só o símbolo; os preços não são convertidos</span>
          </label>
        </fieldset>
        <div className="mt-4 flex items-center gap-3">
          {isAdmin && <button className={BTN.primary}>Salvar ajustes</button>}
          {message && <span role="status" className={`text-xs ${MUTED}`}>{message}</span>}
        </div>
      </form>
    </Panel>
  );
}

function Cloud({ request, isAdmin, data, onData }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (path, options) => {
    setBusy(true);
    try {
      onData(await request(path, options));
      setError('');
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const upload = (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    run('/cloud/upload', { method: 'POST', form });
  };
  return (
    <Panel title="Faixas de IP da AWS" hint="Lista pública usada para separar a AWS do resto da internet. O download não envia nenhum dado da sua rede.">
      <p className="text-xs">
        {data.count ? `${formatNumber(data.count, 0)} redes em ${data.regions.length} regiões, atualizadas em ${when(data.updated_at)}.` : 'Ainda não carregadas.'}
      </p>
      {(error || data.error) && <p role="alert" className="mt-2 text-xs text-rose-600 dark:text-rose-400">{error || data.error}</p>}
      {isAdmin && (
        <div className="mt-4 flex flex-wrap items-center gap-3 text-xs">
          <button disabled={busy} onClick={() => run('/cloud/download', { method: 'POST' })} className={BTN.primary}><ArrowDownToLine className="w-3.5 h-3.5" />{busy ? 'Carregando…' : 'Baixar da AWS'}</button>
          <label className={`${BTN.ghost} cursor-pointer`}>Enviar ip-ranges.json<input type="file" accept=".json,application/json" onChange={upload} className="sr-only" /></label>
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={data.auto_update} disabled={busy} onChange={(e) => run('/cloud', { method: 'PUT', body: { auto_update: e.target.checked } })} className="w-4 h-4 accent-emerald-600" />
            Atualizar todo dia
          </label>
        </div>
      )}
    </Panel>
  );
}

const PRICE = { name: '', src: 'aws', dst: 'any', price_per_gb: '', free_gb: '' };

function Zone({ value, onChange, label, sites, regions }) {
  return (
    <label className="text-[11px]">
      {label}
      <select value={value} onChange={onChange} className={`${INPUT} block mt-1 max-w-[200px]`}>
        <option value="any">Qualquer lugar</option>
        <option value="internet">Internet, fora da AWS</option>
        <option value="aws">AWS, qualquer região</option>
        {regions.map((r) => <option key={r} value={`aws:${r}`}>AWS {r}</option>)}
        <option value="site">Qualquer localidade</option>
        {sites.map((s) => <option key={s.id} value={`site:${s.id}`}>{s.name}</option>)}
      </select>
    </label>
  );
}

function Prices({ request, isAdmin, sites, regions }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState(PRICE);
  const [error, setError] = useState('');
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });
  const run = async (path, options) => {
    try {
      setRows(await request(path, options));
      setError('');
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    }
  };
  useEffect(() => {
    run('/prices');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const add = async (e) => {
    e.preventDefault();
    if (await run('/prices', { method: 'POST', body: { ...form, price_per_gb: Number(form.price_per_gb), free_gb: Number(form.free_gb || 0) } })) setForm(PRICE);
  };
  return (
    <Panel title="Preços de transferência" hint="Use os valores do seu contrato. A AWS normalmente cobra o que sai dela, não o que entra.">
      {isAdmin && (
        <form onSubmit={add} className={`flex flex-wrap items-end gap-2 mb-4 ${MUTED}`}>
          <label className="text-[11px]">Nome<input required maxLength={120} value={form.name} onChange={set('name')} placeholder="Saída da AWS" className={`${INPUT} block mt-1 w-40`} /></label>
          <Zone label="De" value={form.src} onChange={set('src')} sites={sites} regions={regions} />
          <Zone label="Para" value={form.dst} onChange={set('dst')} sites={sites} regions={regions} />
          <label className="text-[11px]">Preço por GB<input required type="number" min="0" step="any" value={form.price_per_gb} onChange={set('price_per_gb')} className={`${INPUT} block mt-1 w-28`} /></label>
          <label className="text-[11px]">GB grátis por mês<input type="number" min="0" step="any" value={form.free_gb} onChange={set('free_gb')} placeholder="0" className={`${INPUT} block mt-1 w-28`} /></label>
          <button className={BTN.primary}>Adicionar preço</button>
        </form>
      )}
      {error && <p role="alert" className="mb-3 text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {rows.length === 0 ? (
        <p className={`text-xs ${MUTED}`}>Nenhum preço cadastrado.</p>
      ) : (
        <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
          {rows.map((p) => (
            <li key={p.id} className="py-2.5 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-semibold">{p.name}</span>
              <span className={MUTED}>{p.src_label} → {p.dst_label}</span>
              <span className="tabular-nums">{formatNumber(p.price_per_gb, 5)} por GB{p.free_gb > 0 && `, ${formatNumber(p.free_gb, 0)} GB grátis`}</span>
              {isAdmin && (
                <button onClick={() => window.confirm(`Remover o preço ${p.name}?`) && run(`/prices/${p.id}`, { method: 'DELETE' })} aria-label={`Remover preço ${p.name}`} className="ml-auto p-1.5 text-slate-400 hover:text-rose-600">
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

function Config({ request, isAdmin, sites }) {
  const [cloud, setCloud] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    request('/cloud').then(setCloud).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <>
      <Settings request={request} isAdmin={isAdmin} />
      {error && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>}
      {cloud && <Cloud request={request} isAdmin={isAdmin} data={cloud} onData={setCloud} />}
      <Prices request={request} isAdmin={isAdmin} sites={sites} regions={cloud?.regions || []} />
    </>
  );
}

export default function CapacityView({ authFetch, isAdmin, sites, onUsage }) {
  const [tab, setTab] = useState('links');
  const [days, setDays] = useState(30);
  const request = async (path, { body, form, ...options } = {}) => {
    const res = await authFetch(`/api/capacity${path}`, { ...options, ...(form && { body: form }), ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) {
      const { detail } = await res.json().catch(() => ({}));
      throw new Error(Array.isArray(detail) ? detail[0].msg.replace('Value error, ', '') : detail || 'Não foi possível concluir. Tente novamente.');
    }
    return res.status === 204 ? null : res.json();
  };
  return (
    <div className="space-y-6">
      <PageHeader icon={Gauge} title="Capacidade" subtitle="Quanto cada link é usado, quando precisa de upgrade e para onde vai o tráfego">
        {tab !== 'config' && <Segmented options={PERIODS} value={days} onChange={setDays} />}
        <Segmented options={[{ value: 'links', label: 'Links' }, { value: 'traffic', label: 'Destinos e custo' }, { value: 'config', label: 'Configuração' }]} value={tab} onChange={setTab} />
      </PageHeader>
      {tab === 'links' && <Links request={request} days={days} isAdmin={isAdmin} onUsage={onUsage} />}
      {tab === 'traffic' && <Traffic request={request} days={days} onConfig={() => setTab('config')} />}
      {tab === 'config' && <Config request={request} isAdmin={isAdmin} sites={sites} />}
    </div>
  );
}
