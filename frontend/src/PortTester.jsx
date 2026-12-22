import React, { useEffect, useRef, useState } from 'react';
import { Ban, Check, CircleHelp, Clock, Download, Play, Plus, Square, Unplug } from 'lucide-react';
import { Legend, Sparkline, TimeSeries, formatNumber } from './charts';
import { BTN, Panel, Segmented, StatPill } from './ui';

const MUTED = 'text-slate-500 dark:text-slate-400';
const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const TONE = { good: 'text-emerald-700 dark:text-emerald-400', warn: 'text-amber-700 dark:text-amber-400', bad: 'text-rose-600 dark:text-rose-400', muted: MUTED };
const STATE = {
  open: [Check, 'good', 'Aberta', 'Aceitou a conexão'],
  refused: [Ban, 'bad', 'Recusada', 'O destino respondeu, mas nada escuta nessa porta ou um firewall rejeitou'],
  timeout: [Clock, 'bad', 'Sem resposta', 'Firewall descartando, rota errada ou destino desligado'],
  unreachable: [Unplug, 'bad', 'Inalcançável', 'Não há rota até o destino'],
  error: [CircleHelp, 'warn', 'Não testada', ''],
};
const MODES = [{ value: 'tcp', label: 'Portas TCP' }, { value: 'ping', label: 'Ping' }, { value: 'both', label: 'Portas e ping' }];
const PRESETS = [
  ['Web', '80, 443'],
  ['Comuns', '21, 22, 23, 25, 53, 80, 110, 143, 443, 3389'],
  ['Bancos de dados', '1433, 1521, 3306, 5432, 6379, 27017'],
  ['Aplicações', '3000, 8000, 8080, 8088, 8443'],
  ['Windows / AD', '53, 88, 135, 389, 445, 636, 3389, 5985'],
  ['Hospital', '104, 2575, 11112'],
];
const COLORS = [1, 2, 3, 4, 5].map((n) => `var(--viz-${n})`);
const HISTORY = 60; // cycles kept on screen
const keyOf = (r) => `${r.host}|${r.port ?? 'ping'}`;
const nameOf = (r) => (r.port ? `${r.host}:${r.port}` : `${r.host} (ping)`);
const clock = (ms) => new Date(ms).toLocaleTimeString('pt-BR');

function detail(r) {
  if (r.error) return r.error;
  if (r.port == null) return r.loss_pct == null ? '' : `Perda de ${formatNumber(r.loss_pct)}%${r.jitter_ms != null ? `, variação de ${formatNumber(r.jitter_ms)} ms` : ''}`;
  const tls = r.tls && (r.tls.ok ? `${r.tls.version}${r.tls.name ? `, certificado de ${r.tls.name}` : ''}` : r.tls.error);
  return [r.banner, tls].filter(Boolean).join('. ') || STATE[r.status][3];
}

function CertDays({ tls }) {
  if (!tls || tls.days_left == null) return null;
  const tone = tls.days_left < 0 ? 'bad' : tls.days_left <= 30 ? 'warn' : 'muted';
  return (
    <span className={`block font-semibold ${TONE[tone]}`}>
      {tls.days_left < 0 ? 'Certificado vencido' : `Certificado vence em ${tls.days_left} ${tls.days_left === 1 ? 'dia' : 'dias'}`} ({new Date(`${tls.expires_at}T12:00:00`).toLocaleDateString('pt-BR')})
    </span>
  );
}

function download(content, name, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

export default function PortTester({ authFetch, isAdmin, allowed, hosts, onHosts }) {
  const [form, setForm] = useState({ ports: '80, 443', mode: 'tcp', timeout: 1.5, tls: false, loop: false, every: 5 });
  const [rows, setRows] = useState({});
  const [cycles, setCycles] = useState([]);
  const [changes, setChanges] = useState([]);
  const [progress, setProgress] = useState(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [filter, setFilter] = useState({ text: '', status: 'all' });
  const abort = useRef(null);
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });

  useEffect(() => () => abort.current?.abort(), []);

  const cycle = async (signal, last) => {
    const res = await authFetch('/api/tools/connect', {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ hosts, ports: form.ports, mode: form.mode, timeout: Number(form.timeout), tls: form.tls }),
    });
    if (!res.ok) {
      const { detail: why } = await res.json().catch(() => ({}));
      throw new Error(typeof why === 'string' ? why : 'Confira os campos e tente de novo.');
    }
    const at = Date.now();
    const point = { t: Math.round(at / 1000), latency: {}, failed: 0 };
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let total = 0;
    let done = 0;
    let finished = false;
    const batch = (lines) => {
      const fresh = {};
      const moved = [];
      lines.forEach((line) => {
        const { type, ...r } = JSON.parse(line);
        if (type === 'start') total = r.total;
        if (type === 'error') throw new Error(r.message);
        if (type === 'done') finished = true;
        if (type !== 'result') return;
        const key = keyOf(r);
        const old = last.get(key);
        const ok = r.status === 'open';
        done += 1;
        point.failed += ok ? 0 : 1;
        point.latency[key] = ok ? r.latency_ms : null;
        if (old && old.status !== r.status) moved.push({ id: `${key}-${at}`, at: Date.now(), name: nameOf(r), from: old.status, to: r.status });
        const row = { ...r, at: Date.now(), runs: (old?.runs || 0) + 1, failures: (old?.failures || 0) + (ok ? 0 : 1), history: [...(old?.history || []), ok ? r.latency_ms : null].slice(-HISTORY) };
        last.set(key, row);
        fresh[key] = row;
      });
      setRows((all) => ({ ...all, ...fresh }));
      if (moved.length) setChanges((all) => [...moved.reverse(), ...all].slice(0, 100));
      setProgress({ done, total });
    };
    for (;;) {
      const { value, done: end } = await reader.read();
      if (end) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();
      if (lines.length) batch(lines);
    }
    if (!finished) throw new Error('O teste foi interrompido antes do fim.');
    setCycles((all) => [...all, point].slice(-HISTORY));
  };

  const start = async (e) => {
    e.preventDefault();
    const control = new AbortController();
    abort.current = control;
    setRows({});
    setCycles([]);
    setChanges([]);
    setError('');
    setNotice('');
    setProgress(null);
    setRunning(true);
    const last = new Map();
    try {
      do {
        await cycle(control.signal, last);
        if (form.loop) await new Promise((r) => { const timer = setTimeout(r, Math.max(2, Number(form.every)) * 1000); control.signal.addEventListener('abort', () => { clearTimeout(timer); r(); }, { once: true }); });
      } while (form.loop && !control.signal.aborted);
    } catch (err) {
      if (!control.signal.aborted) setError(err.message);
    } finally {
      if (abort.current === control) setRunning(false);
    }
  };

  const keep = async (r) => {
    const res = await authFetch('/api/diagnostics/targets', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: r.host, address: r.host }) });
    const { detail: why } = await res.json().catch(() => ({}));
    setNotice(res.ok ? `${r.host} passa a ser medido a cada minuto em Diagnóstico, Ping.` : typeof why === 'string' ? why : 'Não foi possível adicionar.');
  };

  const all = Object.values(rows).sort((a, b) => a.host.localeCompare(b.host, undefined, { numeric: true }) || (a.port ?? 0) - (b.port ?? 0));
  const shown = all.filter((r) => (filter.status === 'all' || (filter.status === 'open') === (r.status === 'open')) && `${r.host} ${r.port ?? 'ping'} ${r.ip ?? ''} ${STATE[r.status][2]}`.toLowerCase().includes(filter.text.toLowerCase()));
  const open = all.filter((r) => r.status === 'open').length;
  const charted = all.filter((r) => r.history.some((v) => v != null)).slice(0, COLORS.length);
  const lines = charted.map((r, i) => ({ key: keyOf(r), label: nameOf(r), color: COLORS[i] }));
  const exportRows = (kind) => {
    const stamp = new Date().toLocaleString('sv-SE').replace(/[: ]/g, '-');
    if (kind === 'json') return download(JSON.stringify(shown.map(({ history, runs, failures, at, ...r }) => ({ ...r, tests: runs, failures, tested_at: new Date(at).toISOString() })), null, 2), `teste-${stamp}.json`, 'application/json');
    // A cell starting with = + - @ would run as a formula in a spreadsheet; banners come from the other side.
    const cell = (v) => `"${String(v ?? '').replace(/^([=+\-@])/, "'$1").replace(/"/g, '""')}"`;
    const head = ['destino', 'ip', 'porta', 'estado', 'latencia_ms', 'testes', 'falhas', 'horario', 'certificado_vence', 'detalhes'];
    const body = shown.map((r) => [r.host, r.ip, r.port ?? 'ping', STATE[r.status][2], r.latency_ms == null ? '' : String(r.latency_ms).replace('.', ','), r.runs, r.failures, new Date(r.at).toLocaleString('sv-SE'), r.tls?.expires_at, detail(r)]);
    return download(`\ufeff${[head, ...body].map((l) => l.map(cell).join(';')).join('\n')}`, `teste-${stamp}.csv`, 'text/csv');
  };

  if (!allowed) return <Panel title="Portas e ping"><p className={`text-xs ${MUTED}`}>O administrador desligou os testes para analistas.</p></Panel>;
  return (
    <div className="space-y-5">
      <Panel title="Portas e ping" hint="Os testes saem do servidor da aplicação, não do seu computador." action={<Segmented options={MODES} value={form.mode} onChange={(mode) => !running && setForm({ ...form, mode })} />}>
        <form onSubmit={start}>
          <fieldset disabled={running} className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <label className="text-xs font-semibold">
              Destinos
              <textarea required rows={6} value={hosts} onChange={(e) => onHosts(e.target.value)} placeholder={'10.0.0.10\nerp.empresa.local\n10.0.0.20:8443'} spellCheck={false} className={`${INPUT} block w-full mt-1.5 font-mono font-normal`} />
              <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>Um por linha ou separados por vírgula. Aceita IP, nome, URL e destino:porta.</span>
            </label>
            <div className="space-y-4">
              {form.mode !== 'ping' && (
                <div>
                  <label className="text-xs font-semibold">
                    Portas
                    <input value={form.ports} onChange={set('ports')} placeholder="80, 443, 8080-8090" className={`${INPUT} block w-full mt-1.5 font-mono font-normal`} />
                  </label>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {PRESETS.map(([name, ports]) => <button key={name} type="button" title={ports} onClick={() => setForm({ ...form, ports })} className={`${BTN.ghost} !py-1 !px-2.5 !text-[11px]`}>{name}</button>)}
                  </div>
                </div>
              )}
              <div className="flex flex-wrap items-end gap-4">
                {form.mode !== 'ping' && (
                  <>
                    <label className="text-xs font-semibold">Espera por porta (s)<input type="number" min="0.5" max="5" step="0.5" value={form.timeout} onChange={set('timeout')} className={`${INPUT} block w-28 mt-1.5 font-normal`} /></label>
                    <label className="flex items-center gap-2 text-xs font-semibold pb-2.5"><input type="checkbox" checked={form.tls} onChange={set('tls')} className="w-4 h-4 accent-emerald-600" />Verificar TLS e certificado</label>
                  </>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <label className="flex items-center gap-2 font-semibold"><input type="checkbox" checked={form.loop} onChange={set('loop')} className="w-4 h-4 accent-emerald-600" />Repetir a cada</label>
                <input type="number" min="2" max="300" value={form.every} onChange={set('every')} aria-label="Intervalo em segundos" className={`${INPUT} w-20`} /> segundos, enquanto esta tela estiver aberta
              </div>
            </div>
          </fieldset>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            {running
              ? <button type="button" onClick={() => { abort.current?.abort(); setRunning(false); }} className={BTN.danger}><Square className="w-3.5 h-3.5" /> Parar</button>
              : <button className={BTN.primary}><Play className="w-3.5 h-3.5" /> {form.loop ? 'Iniciar monitoramento' : 'Testar agora'}</button>}
            {running && progress && (
              <span className={`flex items-center gap-2 text-xs tabular-nums ${MUTED}`}>
                <span className="rank-track !h-1.5 w-40"><span className="rank-fill block" style={{ width: `${(100 * progress.done) / Math.max(1, progress.total)}%`, '--c': 'var(--viz-1)' }} /></span>
                {progress.done} de {progress.total}{form.loop && `, ciclo ${cycles.length + (progress.done < progress.total ? 1 : 0)}`}
              </span>
            )}
            {error && <span role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</span>}
          </div>
        </form>
      </Panel>

      {all.length > 0 && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatPill label={form.mode === 'ping' ? 'Respondendo' : 'Abertas'} value={open} glow="var(--viz-good)" />
            <StatPill label="Com falha" value={all.length - open} glow="var(--viz-critical)" />
            <StatPill label="Testes por ciclo" value={all.length} />
            <StatPill label="Ciclos completos" value={cycles.length} />
          </div>
          {cycles.length > 1 && (
            <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
              <Panel title="Latência por ciclo" hint={`Milissegundos${all.length > charted.length ? '. Mostra os 5 primeiros que responderam; os demais têm o histórico na tabela' : ''}`} className="xl:col-span-2">
                {lines.length > 0 && <TimeSeries data={cycles.map((c) => ({ t: c.t, ...c.latency }))} lines={lines} bucketSeconds={1} unit=" ms" />}
                {lines.length > 1 && <div className="mt-3"><Legend items={lines} /></div>}
              </Panel>
              <Panel title="Mudanças de estado" hint="Quando uma porta abriu, fechou ou parou de responder">
                <ul className="space-y-2 text-xs max-h-64 overflow-y-auto" aria-live="polite">
                  {changes.map((c) => (
                    <li key={c.id}>
                      <span className={`tabular-nums ${MUTED}`}>{clock(c.at)}</span> <span className="font-semibold">{c.name}</span>
                      <span className={`block ${TONE[STATE[c.to][1]]}`}>{STATE[c.from][2]} → {STATE[c.to][2]}</span>
                    </li>
                  ))}
                  {!changes.length && <li className={MUTED}>Nenhuma mudança desde o início.</li>}
                </ul>
              </Panel>
            </div>
          )}
          <Panel
            title="Resultados"
            hint={notice || undefined}
            action={
              <div className="flex flex-wrap items-center gap-2">
                <input value={filter.text} onChange={(e) => setFilter({ ...filter, text: e.target.value })} placeholder="Filtrar" aria-label="Filtrar resultados" className={`${INPUT} w-36`} />
                <Segmented options={[{ value: 'all', label: 'Todos' }, { value: 'open', label: 'Abertas' }, { value: 'failed', label: 'Com falha' }]} value={filter.status} onChange={(status) => setFilter({ ...filter, status })} />
                <button onClick={() => exportRows('csv')} className={BTN.ghost}><Download className="w-3.5 h-3.5" /> CSV</button>
                <button onClick={() => exportRows('json')} className={BTN.ghost}><Download className="w-3.5 h-3.5" /> JSON</button>
              </div>
            }
          >
            <div className="overflow-x-auto -mx-5 px-5">
              <table className="w-full min-w-[860px] text-left text-xs tabular-nums">
                <thead className={`text-[11px] ${MUTED}`}>
                  <tr className="border-b border-slate-200 dark:border-slate-700">
                    {['Destino', 'Porta', 'Estado', 'Latência', 'Falhas', 'Detalhes'].map((h) => <th key={h} className="pb-2 pr-3 font-medium">{h}</th>)}
                    {isAdmin && <th className="pb-2" />}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {shown.map((r) => {
                    const [Icon, tone, label] = STATE[r.status];
                    return (
                      <tr key={keyOf(r)}>
                        <td className="py-2.5 pr-3"><span className="font-semibold text-slate-900 dark:text-slate-50">{r.host}</span>{r.ip && r.ip !== r.host && <span className={`block text-[11px] ${MUTED}`}>{r.ip}</span>}</td>
                        <td className="py-2.5 pr-3">{r.port ?? 'ping'}</td>
                        <td className="py-2.5 pr-3 whitespace-nowrap"><span className={`inline-flex items-center gap-1.5 font-semibold ${TONE[tone]}`}><Icon className="w-3.5 h-3.5" />{r.port == null && r.status === 'open' ? 'Responde' : label}</span></td>
                        <td className="py-2.5 pr-3 whitespace-nowrap"><div className="flex items-center gap-3"><span className="w-16">{r.latency_ms == null ? '–' : `${formatNumber(r.latency_ms)} ms`}</span>{r.history.filter((v) => v != null).length > 1 && <Sparkline values={r.history} width={80} height={24} />}</div></td>
                        <td className="py-2.5 pr-3">{r.failures} de {r.runs}</td>
                        <td className="py-2.5 pr-3 max-w-md break-words">{detail(r)}<CertDays tls={r.tls} /></td>
                        {isAdmin && <td className="py-2.5 text-right">{r.port == null && r.status === 'open' && <button onClick={() => keep(r)} className={`${BTN.ghost} !py-1 whitespace-nowrap`} title="Medir a cada minuto em Diagnóstico"><Plus className="w-3.5 h-3.5" /> Acompanhar</button>}</td>}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {!shown.length && <p className={`py-6 text-center text-xs ${MUTED}`}>Nada com esse filtro.</p>}
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
