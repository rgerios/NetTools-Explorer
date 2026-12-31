import React, { useEffect, useState } from 'react';
import { Cable, Mail, Pencil, Phone, Plus, Trash2 } from 'lucide-react';
import { formatNumber } from './charts';
import { Failure, FormDialog, Head, MUTED, Meter, TONE, caller, day, when } from './forms';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const KINDS = { internet: 'Internet', mpls: 'MPLS', l2: 'Ponto a ponto', mobile: 'Rede móvel', other: 'Outro' };
const STATUS = { active: 'Ativo', planned: 'Planejado', cancelled: 'Cancelado' };
const money = (v) => v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
const options = (o) => Object.entries(o).map(([value, label]) => ({ value, label }));
const pick = (label, list) => [{ value: '', label }, ...list];
const mbps = (v) => `${formatNumber(v / 1e6, v < 1e7 ? 1 : 0)} Mbps`;

const circuitFields = (data) => [
  { name: 'provider', label: 'Operadora', required: true, maxLength: 120 },
  { name: 'cid', label: 'Número do circuito', required: true, maxLength: 120, hint: 'O que a operadora pede ao abrir chamado.' },
  { name: 'kind', label: 'Tipo', type: 'select', required: true, value: 'internet', options: options(KINDS) },
  { name: 'status', label: 'Situação', type: 'select', required: true, value: 'active', options: options(STATUS) },
  { name: 'down_mbps', label: 'Download contratado (Mbps)', type: 'number', min: 0.1, step: 'any' },
  { name: 'up_mbps', label: 'Upload contratado (Mbps)', type: 'number', min: 0.1, step: 'any' },
  { name: 'monthly_cost', label: 'Valor mensal (R$)', type: 'number', min: 0, step: '0.01' },
  { name: 'contract_until', label: 'Contrato até', type: 'date' },
  { name: 'site_id', label: 'Localidade', type: 'select', number: true, options: pick('Sem localidade', options(data.sites)) },
  { name: 'public_ips', label: 'IPs públicos', maxLength: 255 },
  { name: 'interface_id', label: 'Interface onde ele chega', type: 'select', number: true, options: pick('Não informar', data.interfaces.map((i) => ({ value: i.id, label: i.name }))), hint: 'Para comparar o uso medido por sFlow com o contratado.' },
  { name: 'ping_target_id', label: 'Destino de ping', type: 'select', number: true, options: pick('Não informar', data.targets.map((t) => ({ value: t.id, label: t.name }))), hint: 'Um destino que só responde por este link. Cadastre em Diagnóstico > Ping.' },
  { name: 'support', label: 'Suporte da operadora', maxLength: 255, wide: true, placeholder: '0800, portal, código do cliente' },
  { name: 'notes', label: 'Observações', type: 'textarea', wide: true, maxLength: 2000 },
];
const contactFields = (data) => [
  { name: 'name', label: 'Nome', required: true, maxLength: 120 },
  { name: 'role', label: 'Função', maxLength: 120 },
  { name: 'company', label: 'Empresa', maxLength: 120 },
  { name: 'phone', label: 'Telefone', maxLength: 64 },
  { name: 'email', label: 'E-mail', type: 'email', maxLength: 120 },
  { name: 'site_id', label: 'Localidade', type: 'select', number: true, options: pick('Todas', options(data.sites)) },
  { name: 'circuit_id', label: 'Circuito', type: 'select', number: true, wide: true, options: pick('Nenhum', data.circuits.map((c) => ({ value: c.id, label: `${c.provider} ${c.cid}` }))) },
  { name: 'notes', label: 'Observações', type: 'textarea', wide: true, maxLength: 2000 },
];

const Side = ({ label, side, bought, limit }) => (
  <div className="flex flex-wrap items-center gap-x-3 gap-y-1"><span className={`w-16 ${MUTED}`}>{label}</span>
    {bought ? <Meter pct={side.pct} level={side.pct >= 100 ? 'critical' : side.pct >= limit ? 'warning' : 'ok'} text={`${mbps(side.p95_bps)} de ${formatNumber(bought, 0)}`} /> : <span>{mbps(side.p95_bps)}</span>}
  </div>
);

function Circuit({ c, data, contacts, isAdmin, onEdit, onDelete }) {
  const p = c.ping;
  return (
    <Panel
      title={c.provider} hint={<><span className="font-mono">{c.cid}</span>, {KINDS[c.kind]}{data.sites[c.site_id] && `, ${data.sites[c.site_id]}`}{c.status !== 'active' && <b>, {STATUS[c.status].toLowerCase()}</b>}</>}
      className={c.status === 'cancelled' ? 'opacity-60' : ''}
      action={isAdmin && <span className="flex"><button onClick={onEdit} aria-label={`Editar ${c.provider} ${c.cid}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button><button onClick={onDelete} aria-label={`Remover ${c.provider} ${c.cid}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></span>}
    >
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-xs">
        <dt className={MUTED}>Contratado</dt><dd>{c.down_mbps || c.up_mbps ? [c.down_mbps && `${formatNumber(c.down_mbps, 0)} Mbps de download`, c.up_mbps && `${formatNumber(c.up_mbps, 0)} de upload`].filter(Boolean).join(', ') : 'não informado'}</dd>
        {c.monthly_cost != null && <><dt className={MUTED}>Valor mensal</dt><dd>{money(c.monthly_cost)}</dd></>}
        {c.contract_until && <><dt className={MUTED}>Contrato até</dt><dd className={c.contract === 'ended' ? TONE.bad : c.contract === 'soon' ? `font-semibold ${TONE.warn}` : ''}>{day(c.contract_until)}{c.contract === 'ended' ? ', data vencida' : c.contract === 'soon' ? ', vencendo' : ''}</dd></>}
        {c.public_ips && <><dt className={MUTED}>IPs públicos</dt><dd className="font-mono break-all">{c.public_ips}</dd></>}
        {c.support && <><dt className={MUTED}>Suporte</dt><dd className="font-semibold">{c.support}</dd></>}
        {c.notes && <><dt className={MUTED}>Observações</dt><dd className="whitespace-pre-line">{c.notes}</dd></>}
        {contacts.map((x) => <React.Fragment key={x.id}><dt className={MUTED}>Contato</dt><dd>{[x.name, x.phone, x.email].filter(Boolean).join(', ')}</dd></React.Fragment>)}
      </dl>
      <div className="mt-4 pt-4 border-t border-slate-100 dark:border-slate-700/50 text-xs space-y-3">
        {c.usage ? (
          <div className="space-y-1.5"><p className={`text-[11px] ${MUTED}`}>Uso medido em {c.usage.interface} nos últimos {data.days} dias (em 95% do tempo, ficou abaixo disto)</p><Side label="Download" side={c.usage.down} bought={c.down_mbps} limit={data.limit_pct} /><Side label="Upload" side={c.usage.up} bought={c.up_mbps} limit={data.limit_pct} /></div>
        ) : <p className={`text-[11px] ${MUTED}`}>{c.interface_id ? 'A interface ainda não tem medidas neste período.' : 'Sem interface informada: o uso não é comparado com o contratado.'}</p>}
        {p ? (
          <p>Ping de {p.name}: <b className={p.last_ms == null ? TONE.bad : TONE.good}>{p.last_ms == null ? 'não respondeu' : `${formatNumber(p.last_ms, 0)} ms`}</b> às {when(p.last_at)}. Respondeu a <b>{formatNumber(Math.floor(p.answered_pct * 100) / 100, 2)}%</b> dos testes desde {when(p.since)}.</p>
        ) : c.ping_target_id && <p className={`text-[11px] ${MUTED}`}>O destino de ping ainda não tem testes.</p>}
      </div>
    </Panel>
  );
}

export default function CircuitsView({ authFetch, isAdmin, pushToast }) {
  const request = caller(authFetch, '/inventory');
  const [data, setData] = useState(null);
  const [contacts, setContacts] = useState([]);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('circuits');
  const [dialog, setDialog] = useState(null);
  const load = () => Promise.all([request('/circuits'), request('/contacts')]).then(([c, p]) => { setData(c); setContacts(p); setError(''); }).catch((e) => setError(e.message));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, []);
  const save = (base) => async (values) => {
    const { id } = dialog.initial;
    await request(id ? `${base}/${id}` : base, { method: id ? 'PUT' : 'POST', body: values });
    await load();
  };
  const remove = async (path, what) => {
    if (!window.confirm(`Remover ${what}?`)) return;
    try {
      await request(path, { method: 'DELETE' });
      await load();
    } catch (e) {
      pushToast(e.message, 'error');
    }
  };
  const active = data?.circuits.filter((c) => c.status === 'active') || [];
  const circuitName = Object.fromEntries((data?.circuits || []).map((c) => [c.id, `${c.provider} ${c.cid}`]));
  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={Cable} title="Circuitos e contatos" subtitle="Links de operadora, o que foi contratado, o que é usado e quem chamar">
        {isAdmin && data && <button onClick={() => setDialog({ kind: 'contact', initial: {} })} className={BTN.ghost}><Plus className="w-3.5 h-3.5" /> Contato</button>}
        {isAdmin && data && <button onClick={() => setDialog({ kind: 'circuit', initial: {} })} className={BTN.primary}><Plus className="w-3.5 h-3.5" /> Circuito</button>}
      </PageHeader>
      <Failure>{error}</Failure>
      {!data ? !error && <div className={`${CARD} h-72 animate-pulse`} /> : (
        <>
          <Segmented value={tab} onChange={setTab} options={[{ value: 'circuits', label: 'Circuitos' }, { value: 'contacts', label: `Contatos ${contacts.length}` }]} />
          {tab === 'circuits' ? (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">
                <StatPill label="Circuitos ativos" value={active.length} />
                <StatPill label="Custo mensal" value={money(data.monthly_cost)} note={data.without_cost ? `${data.without_cost} sem valor informado` : undefined} />
                <StatPill label="Contratos vencendo" value={active.filter((c) => c.contract === 'soon').length} accent={active.some((c) => c.contract === 'soon') ? TONE.warn : undefined} />
              </div>
              {data.circuits.length === 0 && <Panel title="Circuitos"><p className={`text-xs ${MUTED}`}>Nenhum circuito cadastrado.</p></Panel>}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                {data.circuits.map((c) => <Circuit key={c.id} c={c} data={data} contacts={contacts.filter((x) => x.circuit_id === c.id)} isAdmin={isAdmin} onEdit={() => setDialog({ kind: 'circuit', initial: c })} onDelete={() => remove(`/circuits/${c.id}`, `o circuito ${c.provider} ${c.cid}`)} />)}
              </div>
            </>
          ) : (
            <Panel title="Contatos" hint="Estes dados não são enviados à IA.">
              {contacts.length === 0 ? <p className={`text-xs ${MUTED}`}>Nenhum contato cadastrado.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px] text-xs">
                    <Head cells={['Nome', 'Telefone', 'E-mail', 'Localidade', 'Circuito', '']} />
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                      {contacts.map((c) => (
                        <tr key={c.id}>
                          <td className="py-2.5 pr-3"><b>{c.name}</b><span className={`block text-[11px] ${MUTED}`}>{[c.role, c.company].filter(Boolean).join(', ')}</span>{c.notes && <span className={`block text-[11px] ${MUTED}`}>{c.notes}</span>}</td>
                          <td className="py-2.5 pr-3">{c.phone ? <a href={`tel:${c.phone.replace(/[^\d+]/g, '')}`} className="inline-flex items-center gap-1 hover:underline"><Phone className="w-3 h-3" />{c.phone}</a> : '–'}</td>
                          <td className="py-2.5 pr-3">{c.email ? <a href={`mailto:${encodeURIComponent(c.email)}`} className="inline-flex items-center gap-1 hover:underline"><Mail className="w-3 h-3" />{c.email}</a> : '–'}</td>
                          <td className="py-2.5 pr-3">{data.sites[c.site_id] || 'Todas'}</td>
                          <td className="py-2.5 pr-3">{circuitName[c.circuit_id] || '–'}</td>
                          <td className="py-2.5 text-right whitespace-nowrap">{isAdmin && <><button onClick={() => setDialog({ kind: 'contact', initial: c })} aria-label={`Editar ${c.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button><button onClick={() => remove(`/contacts/${c.id}`, `o contato ${c.name}`)} aria-label={`Remover ${c.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          )}
        </>
      )}
      {dialog?.kind === 'circuit' && <FormDialog title={dialog.initial.id ? 'Editar circuito' : 'Novo circuito'} fields={circuitFields(data)} initial={dialog.initial} onSave={save('/circuits')} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'contact' && <FormDialog title={dialog.initial.id ? 'Editar contato' : 'Novo contato'} fields={contactFields(data)} initial={dialog.initial} onSave={save('/contacts')} onClose={() => setDialog(null)} />}
    </div>
  );
}
