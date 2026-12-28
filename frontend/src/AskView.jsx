import React, { useEffect, useRef, useState } from 'react';
import { Check, Eye, MessageCircleQuestion, Plus, SendHorizontal, Settings2, ShieldCheck, Trash2, TriangleAlert } from 'lucide-react';
import { errorText } from './errors';
import { BTN, CARD, PageHeader, Panel, Segmented } from './ui';

const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs disabled:opacity-60';
const MUTED = 'text-slate-500 dark:text-slate-400';
const EXAMPLES = [
  'Qual switch está apresentando mais erros, e quais são eles?',
  'Qual é o maior impactador de desempenho da rede hoje?',
  'Analise o syslog das últimas 24 horas e resuma o que importa',
  'Quais links estão mais perto do limite?',
];
const when = (v) => new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
// randomUUID only exists over HTTPS and on localhost.
const newId = () => '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c) => (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16));
const Failure = ({ children }) => (children ? <p role="alert" className="mt-3 flex items-start gap-1.5 text-xs text-rose-600 dark:text-rose-400"><TriangleAlert className="w-3.5 h-3.5 mt-px shrink-0" />{children}</p> : null);

const bold = (text) => text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <b key={i}>{part}</b> : part));

/** Paragraphs, lists and bold. Everything else shows as plain text: the answer
 * can carry words of a log, which anyone on the network can write. */
function Answer({ text }) {
  const blocks = [];
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    const item = /^(?:[-*•]|\d+[.)])\s+(.*)/.exec(line);
    if (item) {
      const last = blocks[blocks.length - 1];
      if (last?.items) last.items.push(item[1]);
      else blocks.push({ items: [item[1]] });
    } else if (line) blocks.push({ text: line.replace(/^#+\s*/, '') });
  }
  return (
    <div className="space-y-2.5 text-sm leading-relaxed break-words">
      {blocks.map((b, i) => (b.items ? <ul key={i} className="list-disc pl-5 space-y-1">{b.items.map((t, j) => <li key={j}>{bold(t)}</li>)}</ul> : <p key={i}>{bold(b.text)}</p>))}
    </div>
  );
}

function Exchange({ q }) {
  return (
    <article className="space-y-3">
      <p className="ml-auto w-fit max-w-[85%] px-4 py-2.5 rounded-2xl rounded-br-md bg-emerald-700 dark:bg-emerald-500/20 text-white dark:text-slate-100 text-sm whitespace-pre-wrap break-words">{q.question}</p>
      <div className={`${CARD} p-4 max-w-3xl`}>
        {q.status === 'failed' ? <Failure>{q.answer}</Failure> : <Answer text={q.answer} />}
        <div className={`mt-4 pt-3 border-t border-slate-100 dark:border-slate-700/60 text-[11px] ${MUTED}`}>
          <p>{q.queries.length > 0 && <>Consultou: {q.queries.join('; ')}. </>}{q.provider}, {q.model}, {(q.input_tokens + q.output_tokens).toLocaleString('pt-BR')} tokens, {when(q.created_at)}</p>
          {q.sent.length > 0 && (
            <details className="mt-2">
              <summary className="cursor-pointer w-fit font-semibold text-emerald-700 dark:text-emerald-400">Ver o que foi enviado à IA</summary>
              <p className="mt-2">Estes são os textos que saíram, já com os nomes e endereços trocados.</p>
              {q.sent.map((s, i) => (
                <div key={i} className="mt-2">
                  <p className="font-semibold">{s.title}</p>
                  <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 dark:bg-slate-900 p-3 font-mono">{s.text}</pre>
                </div>
              ))}
            </details>
          )}
        </div>
      </div>
    </article>
  );
}

function Talk({ request, status, isAdmin, onSettings, onAsked }) {
  const [talk, setTalk] = useState(newId);
  const [items, setItems] = useState([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState('');
  const [preview, setPreview] = useState('');
  const [error, setError] = useState('');
  const [past, setPast] = useState([]);
  const end = useRef(null);
  const loadPast = () => request('/questions').then(setPast).catch((e) => setError(e.message));
  useEffect(() => {
    loadPast();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (items.length || busy) end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [items, busy]);

  const ready = status.ready && status.allowed;
  const ask = async (question) => {
    if (!ready || busy || question.trim().length < 3) return;
    setBusy(question);
    setText('');
    setPreview('');
    setError('');
    try {
      const answer = await request('/ask', { method: 'POST', body: { question, conversation: talk } });
      setItems((old) => [...old, answer]);
      loadPast();
      onAsked();
    } catch (e) {
      setError(e.message);
      setText(question);
    }
    setBusy('');
  };
  const show = () => request('/preview', { method: 'POST', body: { question: text, conversation: talk } }).then((d) => { setPreview(d.text); setError(''); }).catch((e) => setError(e.message));
  const open = (q) => {
    setTalk(q.conversation);
    setItems(past.filter((p) => p.conversation === q.conversation).reverse());
    setError('');
  };
  const restart = () => { setTalk(newId()); setItems([]); setError(''); setPreview(''); };
  const clear = () => window.confirm('Apagar o seu histórico de perguntas?') && request('/questions', { method: 'DELETE' }).then(() => { setPast([]); restart(); }).catch((e) => setError(e.message));

  return (
    <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_260px] gap-6 items-start">
      <section className="space-y-5 min-w-0">
        {!ready && (
          <div className={`${CARD} p-5 text-sm`}>
            <p className="font-semibold">{status.allowed ? 'As perguntas à IA estão desligadas.' : 'O administrador não liberou as perguntas à IA para analistas.'}</p>
            {status.allowed && <p className={`mt-1 text-xs ${MUTED}`}>{isAdmin ? 'Cadastre uma chave de API e ligue as perguntas.' : 'Peça ao administrador para ligar.'}</p>}
            {isAdmin && <button onClick={onSettings} className={`${BTN.primary} mt-4`}><Settings2 className="w-3.5 h-3.5" />Configurar a IA</button>}
          </div>
        )}
        {items.map((q) => <Exchange key={q.id} q={q} />)}
        {busy && (
          <div className="space-y-3">
            <p className="ml-auto w-fit max-w-[85%] px-4 py-2.5 rounded-2xl rounded-br-md bg-emerald-700 dark:bg-emerald-500/20 text-white dark:text-slate-100 text-sm whitespace-pre-wrap break-words">{busy}</p>
            <p role="status" className={`text-xs animate-pulse ${MUTED}`}>Consultando a rede e analisando. Pode levar um ou dois minutos.</p>
          </div>
        )}
        {ready && !items.length && !busy && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {EXAMPLES.map((e) => <button key={e} onClick={() => ask(e)} className={`${CARD} nt-lift p-4 text-left text-sm`}>{e}</button>)}
          </div>
        )}
        <form onSubmit={(e) => { e.preventDefault(); ask(text); }} className={`${CARD} p-3`}>
          <textarea
            aria-label="Pergunta"
            rows={3}
            maxLength={2000}
            value={text}
            disabled={!ready || Boolean(busy)}
            onChange={(e) => { setText(e.target.value); setPreview(''); }}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(text); } }}
            placeholder="Pergunte sobre a sua rede"
            className="block w-full resize-y bg-transparent px-2 py-1.5 text-sm outline-none disabled:opacity-60"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className={`flex items-center gap-1.5 px-2 text-[11px] ${MUTED}`}><ShieldCheck className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />Nomes, IPs e MACs saem trocados</span>
            <button type="button" onClick={show} disabled={!ready || Boolean(busy) || text.trim().length < 3} className={`${BTN.ghost} ml-auto`}><Eye className="w-3.5 h-3.5" />Ver como sai</button>
            <button disabled={!ready || Boolean(busy) || text.trim().length < 3} className={BTN.primary}><SendHorizontal className="w-3.5 h-3.5" />Perguntar</button>
          </div>
          {preview && <p role="status" className="mt-3 rounded-lg bg-slate-50 dark:bg-slate-900 p-3 font-mono text-xs whitespace-pre-wrap break-words">{preview}</p>}
          <Failure>{error}</Failure>
        </form>
        <p className={`text-[11px] leading-relaxed ${MUTED}`}>
          Não escreva senhas nem nomes de pessoas em letras minúsculas: a aplicação não tem como reconhecer todos. A IA pode errar, então confira antes de mexer na rede.
          {status.model && ` Hoje: ${status.used_today} de ${status.daily_limit} perguntas.`}
        </p>
        <div ref={end} />
      </section>
      <Panel title="Suas perguntas" action={<button onClick={restart} className={`${BTN.ghost} !py-1`}><Plus className="w-3 h-3" />Nova conversa</button>}>
        {!past.length ? <p className={`text-xs ${MUTED}`}>Nenhuma ainda.</p> : (
          <>
            <ul className="space-y-1 max-h-96 overflow-y-auto">
              {past.map((q) => (
                <li key={q.id}>
                  <button onClick={() => open(q)} disabled={Boolean(busy)} className="w-full text-left rounded-lg px-2 py-1.5 text-xs hover:bg-slate-100 dark:hover:bg-slate-700/50">
                    <span className="line-clamp-2">{q.question}</span>
                    <span className={`text-[11px] ${MUTED}`}>{when(q.created_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
            <button onClick={clear} disabled={Boolean(busy)} className={`mt-3 inline-flex items-center gap-1 text-[11px] hover:text-rose-600 ${MUTED}`}><Trash2 className="w-3 h-3" />Apagar histórico</button>
          </>
        )}
      </Panel>
    </div>
  );
}

function ProviderRow({ p, request, onSaved }) {
  const [key, setKey] = useState('');
  const [model, setModel] = useState(p.model);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const run = async (work, done) => {
    setBusy(true);
    setNote(null);
    try {
      const out = await work();
      if (out?.providers) onSaved(out);
      setNote({ ok: true, text: done });
    } catch (e) {
      setNote({ text: e.message });
    }
    setBusy(false);
  };
  const save = (e) => {
    e.preventDefault();
    run(() => request(`/providers/${p.kind}`, { method: 'PUT', body: { api_key: key || null, model: model.trim() } }), 'Salvo').then(() => setKey(''));
  };
  const remove = () => window.confirm(`Remover a chave de ${p.label}?`) && run(() => request(`/providers/${p.kind}`, { method: 'DELETE' }), 'Chave removida');
  return (
    <form onSubmit={save} className="py-4 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
        {p.label}
        {p.has_key && <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400"><Check className="w-3 h-3" />chave cadastrada</span>}
        <a href={p.key_url} target="_blank" rel="noreferrer" className={`ml-auto text-[11px] font-normal underline ${MUTED}`}>Onde criar a chave</a>
      </div>
      <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="text-xs font-semibold">Chave de API<input type="password" autoComplete="new-password" maxLength={500} required={!p.has_key} value={key} onChange={(e) => setKey(e.target.value)} placeholder={p.has_key ? 'manter a atual' : ''} className={`${INPUT} block w-full mt-1.5 font-normal`} /></label>
        <label className="text-xs font-semibold">Modelo<input required maxLength={120} value={model} onChange={(e) => setModel(e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`} /><span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>Sugerido: {p.suggested_model}</span></label>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button disabled={busy} className={BTN.secondary}>Salvar</button>
        {p.has_key && <button type="button" disabled={busy} onClick={() => run(() => request(`/providers/${p.kind}/test`, { method: 'POST' }), 'Funcionando')} className={BTN.ghost}>Testar</button>}
        {p.has_key && <button type="button" disabled={busy} onClick={remove} aria-label={`Remover a chave de ${p.label}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>}
        {busy && <span role="status" className={`text-xs ${MUTED}`}>Aguarde…</span>}
        {note && <span role="status" className={`text-xs ${note.ok ? 'text-emerald-700 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>{note.text}</span>}
      </div>
    </form>
  );
}

function Settings({ request, onChanged }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    request('/settings').then(setData).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  if (!data) return <Failure>{error}</Failure>;
  const set = (key, value) => { setSaved(false); setData({ ...data, [key]: value }); };
  const number = (key, label, min, max, hint) => (
    <label className="text-xs font-semibold">{label}<input type="number" required min={min} max={max} value={data[key]} onChange={(e) => set(key, e.target.value === '' ? '' : Number(e.target.value))} className={`${INPUT} block w-full mt-1.5 font-normal`} />{hint && <span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>{hint}</span>}</label>
  );
  const save = async (e) => {
    e.preventDefault();
    const { providers: _providers, ...body } = data;
    try {
      setData(await request('/settings', { method: 'PUT', body }));
      setError('');
      setSaved(true);
      onChanged();
    } catch (err) {
      setError(err.message);
    }
  };
  // A key saved below must not undo what is being edited above.
  const merge = (out) => { setData((d) => ({ ...d, providers: out.providers, enabled: d.enabled && out.enabled })); onChanged(); };
  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 items-start">
      <Panel title="Serviços e chaves" hint="A chave fica cifrada no banco e não aparece de novo. O uso é cobrado na sua conta do serviço.">
        <div className="divide-y divide-slate-100 dark:divide-slate-700/60">{data.providers.map((p) => <ProviderRow key={p.kind} p={p} request={request} onSaved={merge} />)}</div>
      </Panel>
      <Panel title="Uso">
        <form onSubmit={save} className="space-y-4">
          <label className="flex items-start gap-2.5 text-xs"><input type="checkbox" checked={data.enabled} onChange={(e) => set('enabled', e.target.checked)} className="w-4 h-4 mt-0.5 accent-emerald-600" /><span><span className="block font-semibold">Ligar as perguntas à IA</span><span className={MUTED}>Textos mascarados passam a sair da rede para o serviço escolhido. Ligue só com a autorização do cliente.</span></span></label>
          <label className="flex items-start gap-2.5 text-xs"><input type="checkbox" checked={data.analysts_can_ask} onChange={(e) => set('analysts_can_ask', e.target.checked)} className="w-4 h-4 mt-0.5 accent-emerald-600" /><span><span className="block font-semibold">Analistas podem perguntar</span><span className={MUTED}>Cada pergunta gera custo e fica registrada nos Logs da aplicação.</span></span></label>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="text-xs font-semibold sm:col-span-2">Serviço usado<select value={data.provider} onChange={(e) => set('provider', e.target.value)} className={`${INPUT} block w-full mt-1.5 font-normal`}>{data.providers.map((p) => <option key={p.kind} value={p.kind}>{p.label}{p.has_key ? '' : ' (sem chave)'}</option>)}</select></label>
            {number('daily_limit', 'Perguntas por dia', 1, 10000, 'De todos os usuários')}
            {number('max_steps', 'Rodadas de consulta por pergunta', 1, 20)}
            {number('timeout_seconds', 'Tempo limite (segundos)', 30, 280)}
            {number('retention_days', 'Guardar perguntas (dias)', 0, 3650, '0 guarda para sempre')}
          </div>
          <div className="flex items-center gap-3"><button className={BTN.primary}>Salvar uso</button>{saved && <span role="status" className={`text-xs ${MUTED}`}>Salvo</span>}</div>
          <Failure>{error}</Failure>
        </form>
        <div className={`mt-5 pt-4 border-t border-slate-100 dark:border-slate-700/60 text-xs leading-relaxed space-y-2 ${MUTED}`}>
          <p><b className="text-slate-700 dark:text-slate-200">Sai trocado:</b> nomes de switches, locais, redes, VLANs, computadores e usuários, IPs, MACs, e-mails, endereços web e toda palavra de log que não seja um termo técnico conhecido.</p>
          <p><b className="text-slate-700 dark:text-slate-200">Sai como está:</b> números de medição, horários, nomes de portas (Gi1/0/8), números de VLAN, aplicações, fabricante e modelo do switch.</p>
          <p><b className="text-slate-700 dark:text-slate-200">Nunca sai:</b> configurações, senhas, comunidades SNMP, números de série e descrições de portas.</p>
        </div>
      </Panel>
    </div>
  );
}

export default function AskView({ authFetch, isAdmin }) {
  const [tab, setTab] = useState('talk');
  const [status, setStatus] = useState(null);
  const [error, setError] = useState('');
  const request = async (path, { body, ...options } = {}) => {
    const res = await authFetch(`/api/ai${path}`, { ...options, ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    if (!res.ok) throw new Error(await errorText(res, 'Não foi possível concluir. Tente novamente.'));
    return res.status === 204 ? null : res.json();
  };
  const refresh = () => request('/status').then((d) => { setStatus(d); setError(''); }).catch((e) => setError(e.message));
  useEffect(() => {
    refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={MessageCircleQuestion} title="Perguntar à IA" subtitle="Pergunte sobre a rede com as suas palavras">
        {isAdmin && <Segmented options={[{ value: 'talk', label: 'Perguntas' }, { value: 'settings', label: 'Configuração' }]} value={tab} onChange={setTab} />}
      </PageHeader>
      <Failure>{error}</Failure>
      {/* Hidden, not removed: an answer on its way must not be lost. */}
      {status && <div hidden={tab !== 'talk'}><Talk request={request} status={status} isAdmin={isAdmin} onSettings={() => setTab('settings')} onAsked={refresh} /></div>}
      {tab === 'settings' && isAdmin && <Settings request={request} onChanged={refresh} />}
    </div>
  );
}
