import React, { useEffect, useState } from 'react';
import { ArrowDownToLine, Boxes, MessageSquarePlus, Pencil, Plus, Trash2, TriangleAlert } from 'lucide-react';
import { Failure, FormDialog, Head, INPUT, MUTED, Meter, TONE, caller, day } from './forms';
import { HistoryList } from './HistoryView';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const STATUS = { active: 'Em uso', maintenance: 'Em manutenção', stock: 'Em estoque', retired: 'Baixado' };
const LIVE = { online: ['Online', TONE.good], offline: ['Fora do ar', TONE.bad], unknown: ['Sem leitura', MUTED], updating: ['Atualizando', TONE.warn], isolated: ['Isolado', TONE.warn], disabled: ['Desativado', MUTED] };
const options = (o) => Object.entries(o).map(([value, label]) => ({ value, label }));
const optional = (label, list) => [{ value: '', label }, ...list];

const rackFields = (sites) => [
  { name: 'name', label: 'Nome', required: true, maxLength: 120, placeholder: 'CPD, rack 1' },
  { name: 'u_height', label: 'Altura (U)', type: 'number', min: 1, max: 60, required: true, value: 42 },
  { name: 'site_id', label: 'Localidade', type: 'select', number: true, options: optional('Sem localidade', options(sites)) },
  { name: 'room', label: 'Sala', maxLength: 120 },
  { name: 'notes', label: 'Observações', type: 'textarea', wide: true, maxLength: 2000 },
];

const assetFields = (data, asset) => {
  const read = (field) => (asset.monitored && asset[field] ? { disabled: true, hint: 'Lido da rede' } : {});
  const inRack = (f) => f.rack_id && !['stock', 'retired'].includes(f.status);
  return [
    { name: 'name', label: 'Nome', required: true, maxLength: 120, ...read('name') },
    { name: 'kind', label: 'Tipo', type: 'select', required: true, value: 'server', options: options(data.kinds), ...read('kind') },
    { name: 'manufacturer', label: 'Fabricante', maxLength: 120, ...read('manufacturer') },
    { name: 'model', label: 'Modelo', maxLength: 120, ...read('model') },
    { name: 'serial', label: 'Número de série', maxLength: 120, ...read('serial') },
    { name: 'asset_tag', label: 'Patrimônio', maxLength: 64 },
    { name: 'status', label: 'Situação', type: 'select', required: true, value: 'active', options: options(STATUS) },
    { name: 'site_id', label: 'Localidade', type: 'select', number: true, options: optional('Sem localidade', options(data.sites)), hint: 'Em um rack, vale a localidade dele.' },
    { name: 'rack_id', label: 'Rack', type: 'select', number: true, show: (f) => !['stock', 'retired'].includes(f.status), options: optional('Fora de rack', data.racks.map((r) => ({ value: r.id, label: r.name }))) },
    { name: 'position', label: 'Posição (U mais baixo)', type: 'number', min: 1, max: 60, show: inRack },
    { name: 'u_height', label: 'Altura (U)', type: 'number', min: 1, max: 60, value: 1, required: true, show: inRack },
    { name: 'face', label: 'Ocupa', type: 'select', required: true, value: 'both', show: inRack, options: [{ value: 'both', label: 'Frente e trás' }, { value: 'front', label: 'Só a frente' }, { value: 'rear', label: 'Só a parte de trás' }] },
    { name: 'purchase_date', label: 'Compra', type: 'date' },
    { name: 'warranty_until', label: 'Garantia até', type: 'date' },
    { name: 'support_until', label: 'Suporte do fabricante até', type: 'date' },
    { name: 'supplier', label: 'Fornecedor', maxLength: 120 },
    { name: 'notes', label: 'Observações', type: 'textarea', wide: true, maxLength: 2000 },
  ];
};

const Deadline = ({ date, state, ended = 'vencida' }) => (date ? <span className={state === 'ended' ? TONE.bad : state === 'soon' ? TONE.warn : ''}>{day(date)}{state === 'ended' && <span className="block text-[11px]">{ended}</span>}{state === 'soon' && <span className="block text-[11px]">vencendo</span>}</span> : <span className={MUTED}>–</span>);

/** The rack as somebody standing in front of it sees it: unit 1 at the bottom. */
function Elevation({ rack, assets, face, onAsset, onFree }) {
  const placed = assets.filter((a) => a.rack_id === rack.id && a.position && (a.face === 'both' || a.face === face));
  const taken = new Set(placed.flatMap((a) => Array.from({ length: a.u_height }, (_, i) => a.position + i)));
  const row = (u, height = 1) => ({ gridRow: `${rack.u_height - u - height + 2} / span ${height}` });
  return (
    <div className="grid gap-px rounded-lg border-4 border-slate-300 dark:border-slate-600 bg-slate-200 dark:bg-slate-700 overflow-hidden" style={{ gridTemplateColumns: '2.25rem 1fr', gridTemplateRows: `repeat(${rack.u_height}, 1.375rem)` }}>
      {Array.from({ length: rack.u_height }, (_, i) => i + 1).map((u) => (
        <React.Fragment key={u}>
          <span style={{ ...row(u), gridColumn: 1 }} className={`flex items-center justify-center text-[10px] tabular-nums bg-slate-50 dark:bg-slate-900 ${MUTED}`}>{u}</span>
          {!taken.has(u) && <button type="button" disabled={!onFree} onClick={() => onFree(u)} aria-label={`Posição ${u} livre`} title={`U${u} livre`} style={{ ...row(u), gridColumn: 2 }} className="bg-white dark:bg-slate-800 enabled:hover:bg-emerald-50 dark:enabled:hover:bg-emerald-500/10" />}
        </React.Fragment>
      ))}
      {placed.map((a) => (
        <button
          key={a.id} type="button" onClick={() => onAsset(a)} title={[a.name, a.manufacturer, a.model].filter(Boolean).join(', ')}
          style={{ ...row(a.position, a.u_height), gridColumn: 2, borderLeftColor: a.live === 'offline' ? 'var(--viz-critical)' : a.live === 'online' ? 'var(--viz-good)' : 'var(--viz-neutral)' }}
          className="z-10 flex items-center gap-2 px-2.5 text-left text-[11px] bg-slate-100 dark:bg-slate-900 border-l-4 hover:brightness-95 dark:hover:brightness-125 overflow-hidden"
        >
          <b className="truncate">{a.name}</b><span className={`truncate ml-auto ${MUTED}`}>{a.model}</span>
        </button>
      ))}
    </div>
  );
}

function AssetPanel({ asset, data, authFetch, isAdmin, onEdit, onOpenSwitch, onClose, onDelete }) {
  const rack = data.racks.find((r) => r.id === asset.rack_id);
  const rows = [
    ['Tipo', data.kinds[asset.kind]], ['Fabricante', asset.manufacturer], ['Modelo', asset.model], ['Número de série', asset.serial], ['Patrimônio', asset.asset_tag], ['Situação', STATUS[asset.status]],
    ['Localidade', data.sites[asset.site_id]], ['Rack', rack && `${rack.name}${asset.position ? `, U${asset.position}` : ', sem posição'}`], ['Compra', asset.purchase_date && day(asset.purchase_date)],
    ['Garantia até', asset.warranty_until && day(asset.warranty_until)], ['Suporte até', asset.support_until && day(asset.support_until)], ['Fornecedor', asset.supplier], ['Observações', asset.notes],
  ].filter(([, v]) => v);
  return (
    <Panel title={asset.name} action={<button onClick={onClose} className={BTN.ghost}>Fechar</button>}>
      {asset.replaced_serial && <p className={`mb-3 flex items-start gap-1.5 text-xs ${TONE.warn}`}><TriangleAlert className="w-3.5 h-3.5 mt-px shrink-0" />O número de série era {asset.replaced_serial}. Se o equipamento foi trocado, confira patrimônio e garantia e salve.</p>}
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-xs">{rows.map(([k, v]) => <React.Fragment key={k}><dt className={MUTED}>{k}</dt><dd className="font-medium break-words whitespace-pre-line">{v}</dd></React.Fragment>)}</dl>
      <div className="mt-4 flex flex-wrap gap-2">
        {asset.switch_id && <button onClick={() => onOpenSwitch(asset.switch_id)} className={BTN.ghost}>Abrir switch</button>}
        {isAdmin && <button onClick={() => onEdit(asset)} className={BTN.ghost}><Pencil className="w-3.5 h-3.5" /> Editar</button>}
        {isAdmin && !asset.monitored && <button onClick={() => onDelete(asset)} className={BTN.danger}><Trash2 className="w-3.5 h-3.5" /> Remover</button>}
      </div>
      <h4 className="eyebrow mt-6 mb-2">Histórico</h4>
      <HistoryList authFetch={authFetch} query={`kind=asset&object_id=${asset.id}&limit=20`} version={asset} empty="Nenhuma mudança registrada." />
    </Panel>
  );
}

export default function AssetsView({ authFetch, isAdmin, onOpenSwitch, pushToast }) {
  const request = caller(authFetch, '/inventory');
  const history = caller(authFetch, '/history');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('assets');
  const [text, setText] = useState('');
  const [kind, setKind] = useState('');
  const [status, setStatus] = useState('');
  const [face, setFace] = useState('front');
  const [openId, setOpenId] = useState(null);
  const [dialog, setDialog] = useState(null);

  const load = () => request('').then((d) => { setData(d); setError(''); }).catch((e) => setError(e.message));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, []);

  const header = (
    <PageHeader icon={Boxes} title="Equipamentos e racks" subtitle="O que existe, onde está e até quando tem garantia">
      <button
        onClick={async () => {
          const res = await authFetch('/api/inventory/assets.csv').catch(() => null);
          if (!res?.ok) return pushToast('Não foi possível exportar.', 'error');
          const url = URL.createObjectURL(await res.blob());
          Object.assign(document.createElement('a'), { href: url, download: 'equipamentos.csv' }).click();
          return setTimeout(() => URL.revokeObjectURL(url), 1000);
        }}
        className={BTN.ghost}
      ><ArrowDownToLine className="w-3.5 h-3.5" /> Exportar CSV</button>
      {isAdmin && data && <button onClick={() => setDialog({ kind: 'rack', initial: {} })} className={BTN.ghost}><Plus className="w-3.5 h-3.5" /> Rack</button>}
      {isAdmin && data && <button onClick={() => setDialog({ kind: 'asset', initial: {} })} className={BTN.primary}><Plus className="w-3.5 h-3.5" /> Equipamento</button>}
    </PageHeader>
  );
  if (!data) return <div className="space-y-5 animate-view">{header}<Failure>{error}</Failure>{!error && <div className={`${CARD} h-72 animate-pulse`} />}</div>;

  const save = (base, clean = (v) => v) => async (values) => {
    const { id } = dialog.initial;
    await request(id ? `${base}/${id}` : base, { method: id ? 'PUT' : 'POST', body: clean(values) });
    await load();
  };
  const remove = async (path, what) => {
    if (!window.confirm(`Remover ${what}?`)) return;
    try {
      await request(path, { method: 'DELETE' });
      setOpenId(null);
      await load();
    } catch (e) {
      pushToast(e.message, 'error');
    }
  };
  const edit = (initial) => setDialog({ kind: 'asset', initial });
  const opened = data.assets.find((a) => a.id === openId);
  const wanted = text.trim().toLowerCase();
  const rackName = Object.fromEntries(data.racks.map((r) => [r.id, r.name]));
  const shown = data.assets.filter((a) => (!kind || a.kind === kind) && (status ? a.status === status : a.status !== 'retired') && (!wanted || [a.name, a.manufacturer, a.model, a.serial, a.asset_tag, a.supplier, rackName[a.rack_id]].some((v) => v?.toLowerCase().includes(wanted))));
  const inUse = data.assets.filter((a) => a.status === 'active');
  const loose = data.assets.filter((a) => a.rack_id && !a.position);
  const panel = opened && <AssetPanel asset={opened} data={data} authFetch={authFetch} isAdmin={isAdmin} onEdit={edit} onOpenSwitch={onOpenSwitch} onClose={() => setOpenId(null)} onDelete={(a) => remove(`/assets/${a.id}`, a.name)} />;

  return (
    <div className="space-y-5 animate-view">
      {header}
      <Failure>{error}</Failure>
      <div className="flex flex-wrap items-center gap-3">
        <Segmented value={tab} onChange={setTab} options={[{ value: 'assets', label: 'Equipamentos' }, { value: 'racks', label: `Racks ${data.racks.length}` }]} />
        {isAdmin && (
          <span className="ml-auto flex flex-wrap gap-2">
            <button onClick={() => setDialog({ kind: 'note' })} className={BTN.ghost}><MessageSquarePlus className="w-3.5 h-3.5" /> Anotar serviço</button>
            <button onClick={async () => { try { setDialog({ kind: 'settings', initial: await request('/settings') }); } catch (e) { pushToast(e.message, 'error'); } }} className={BTN.ghost}>Prazos</button>
          </span>
        )}
      </div>
      {tab === 'assets' ? (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatPill label="Em uso" value={inUse.length} note={`${data.assets.filter((a) => a.monitored).length} monitorados`} />
            <StatPill label="Em estoque" value={data.assets.filter((a) => a.status === 'stock').length} />
            <StatPill label="Garantia vencendo" value={inUse.filter((a) => a.warranty === 'soon').length} accent={inUse.some((a) => a.warranty === 'soon') ? TONE.warn : undefined} note={`Nos próximos ${data.expiry_days} dias`} />
            <StatPill label="Sem data de garantia" value={inUse.filter((a) => !a.warranty_until).length} />
          </div>
          <div className={opened ? 'grid grid-cols-1 xl:grid-cols-3 gap-5 items-start' : ''}>
            {opened && <div className="xl:order-2">{panel}</div>}
            <Panel
              title={`Equipamentos: ${shown.length}`} className={opened ? 'xl:col-span-2' : ''} hint="Switches, APs, firewalls e servidores físicos monitorados entram sozinhos nesta lista."
              action={
                <div className="flex flex-wrap gap-2">
                  <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Nome, série ou patrimônio" aria-label="Filtrar equipamentos" className={`${INPUT} w-52`} />
                  <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Tipo" className={INPUT}><option value="">Todos os tipos</option>{options(data.kinds).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
                  <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Situação" className={INPUT}><option value="">Todos, menos baixados</option>{options(STATUS).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
                </div>
              }
            >
              {shown.length === 0 ? <p className={`text-xs ${MUTED}`}>Nenhum equipamento neste filtro.</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[820px] text-xs tabular-nums">
                    <Head cells={['Equipamento', 'Modelo', 'Série e patrimônio', 'Onde está', 'Situação', 'Garantia até', 'Suporte até']} />
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                      {shown.map((a) => (
                        <tr key={a.id}>
                          <td className="py-2.5 pr-3"><button onClick={() => setOpenId(a.id)} className="text-left font-semibold hover:underline">{a.name}</button><span className={`block text-[11px] ${MUTED}`}>{data.kinds[a.kind]}</span></td>
                          <td className="py-2.5 pr-3">{a.model || '–'}<span className={`block text-[11px] ${MUTED}`}>{a.manufacturer}</span></td>
                          <td className="py-2.5 pr-3 font-mono">{a.serial || '–'}{a.replaced_serial && <TriangleAlert className={`inline w-3 h-3 ml-1 ${TONE.warn}`} aria-label="Número de série mudou" />}<span className={`block text-[11px] ${MUTED}`}>{a.asset_tag}</span></td>
                          <td className="py-2.5 pr-3">{data.sites[a.site_id] || '–'}<span className={`block text-[11px] ${MUTED}`}>{a.rack_id && `${rackName[a.rack_id]}${a.position ? `, U${a.position}` : ''}`}</span></td>
                          <td className="py-2.5 pr-3">{STATUS[a.status]}{a.live && LIVE[a.live] && <span className={`block text-[11px] ${LIVE[a.live][1]}`}>{LIVE[a.live][0]}</span>}</td>
                          <td className="py-2.5 pr-3"><Deadline date={a.warranty_until} state={a.warranty} /></td>
                          <td className="py-2.5"><Deadline date={a.support_until} state={a.support} ended="encerrado" /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>
        </>
      ) : (
        <>
          {data.racks.length === 0 && <Panel title="Racks"><p className={`text-xs ${MUTED}`}>Nenhum rack cadastrado.{isAdmin && ' Crie o primeiro em Rack, no alto da tela.'}</p></Panel>}
          {data.racks.length > 0 && <div className="flex flex-wrap items-center gap-3"><Segmented value={face} onChange={setFace} options={[{ value: 'front', label: 'Frente' }, { value: 'rear', label: 'Trás' }]} />{isAdmin && <span className={`text-xs ${MUTED}`}>Clique em uma posição livre para colocar um equipamento.</span>}</div>}
          {panel}
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5 items-start">
            {data.racks.map((r) => (
              <Panel
                key={r.id} title={r.name} hint={[data.sites[r.site_id], r.room].filter(Boolean).join(', ') || undefined}
                action={isAdmin && <span className="flex"><button onClick={() => setDialog({ kind: 'rack', initial: r })} aria-label={`Editar ${r.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button><button onClick={() => remove(`/racks/${r.id}`, `o rack ${r.name}? Os equipamentos continuam na lista, sem posição`)} aria-label={`Remover ${r.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></span>}
              >
                <div className="mb-3 text-xs"><Meter pct={(100 * r.used) / r.u_height} text={`${r.used} de ${r.u_height}U`} /><p className={`mt-1.5 text-[11px] ${MUTED}`}>{r.free}U livres. Maior espaço seguido: {r.longest}U.</p></div>
                <Elevation rack={r} assets={data.assets} face={face} onAsset={(a) => setOpenId(a.id)} onFree={isAdmin ? (u) => setDialog({ kind: 'place', rack: r, position: u }) : null} />
                {loose.some((a) => a.rack_id === r.id) && <p className={`mt-3 text-[11px] ${MUTED}`}>Sem posição: {loose.filter((a) => a.rack_id === r.id).map((a) => a.name).join(', ')}.</p>}
              </Panel>
            ))}
          </div>
        </>
      )}
      {dialog?.kind === 'rack' && <FormDialog title={dialog.initial.id ? 'Editar rack' : 'Novo rack'} fields={rackFields(data.sites)} initial={dialog.initial} onSave={save('/racks')} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'asset' && <FormDialog title={dialog.initial.id ? 'Editar equipamento' : 'Novo equipamento'} fields={assetFields(data, dialog.initial)} initial={dialog.initial} onSave={save('/assets')} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'place' && (
        <FormDialog
          title={`Colocar em ${dialog.rack.name}, U${dialog.position}`} onClose={() => setDialog(null)} saveLabel="Colocar"
          note={data.assets.every((a) => a.position || ['stock', 'retired'].includes(a.status)) ? 'Todos os equipamentos em uso já têm posição. Cadastre um novo em Equipamento.' : undefined}
          fields={[
            { name: 'id', label: 'Equipamento', type: 'select', number: true, required: true, wide: true, options: optional('Escolha', data.assets.filter((a) => !a.position && !['stock', 'retired'].includes(a.status)).map((a) => ({ value: a.id, label: `${a.name} (${data.kinds[a.kind]})` }))) },
            { name: 'u_height', label: 'Altura (U)', type: 'number', min: 1, max: 60, value: 1, required: true },
            { name: 'face', label: 'Ocupa', type: 'select', required: true, value: 'both', options: [{ value: 'both', label: 'Frente e trás' }, { value: 'front', label: 'Só a frente' }, { value: 'rear', label: 'Só a parte de trás' }] },
          ]}
          onSave={async ({ id, ...v }) => {
            const asset = data.assets.find((a) => a.id === id);
            await request(`/assets/${id}`, { method: 'PUT', body: { ...asset, ...v, rack_id: dialog.rack.id, position: dialog.position } });
            await load();
          }}
        />
      )}
      {dialog?.kind === 'settings' && (
        <FormDialog title="Prazos" initial={dialog.initial} onClose={() => setDialog(null)} onSave={async (v) => { await request('/settings', { method: 'PUT', body: v }); await load(); }}
          fields={[{ name: 'expiry_days', label: 'Avisar antes de vencer (dias)', type: 'number', min: 1, max: 730, required: true, hint: 'Garantias e contratos.' }, { name: 'history_days', label: 'Guardar o histórico por (dias)', type: 'number', min: 30, max: 3650, required: true }]} />
      )}
      {dialog?.kind === 'note' && (
        <FormDialog title="Anotar serviço" saveLabel="Anotar" onClose={() => setDialog(null)} initial={{ asset_id: openId }}
          fields={[{ name: 'note', label: 'O que foi feito', type: 'textarea', wide: true, required: true, maxLength: 2000, placeholder: 'Troca da fonte 2, visita da operadora…' }, { name: 'asset_id', label: 'Equipamento', type: 'select', number: true, wide: true, options: optional('Nenhum em especial', data.assets.map((a) => ({ value: a.id, label: a.name }))) }]}
          onSave={async (v) => { await history('/notes', { method: 'POST', body: v }); pushToast('Anotação guardada no histórico.', 'success'); await load(); }} />
      )}
    </div>
  );
}
