import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Check, Download, Eye, EyeOff, Folder, Hash, Network, Pencil, Plus, Radar, Search, Star, Trash2, TriangleAlert, Upload } from 'lucide-react';
import { formatNumber } from './charts';
import { Failure, FormDialog, Head, INPUT, MUTED, Meter, TONE, caller, when } from './forms';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const STATE = {
  active: ['Em uso', 'var(--viz-1)'],
  documented: ['Cadastrado, sem sinal', 'var(--viz-2)'],
  reserved: ['Reservado', 'var(--viz-4)'],
  gone: ['Livre, já foi usado', 'var(--viz-neutral)'],
};
const SOURCE = { arp: 'tabela ARP', wifi: 'Wi-Fi', neighbor: 'LLDP/CDP', switch: 'switch cadastrado', firewall: 'firewall', ping: 'ping', flow: 'tráfego sFlow', server: 'servidores e VMs' };
const NET_STATUS = [{ value: 'active', label: 'Em uso' }, { value: 'reserved', label: 'Reservada' }, { value: 'deprecated', label: 'Desativada' }, { value: 'container', label: 'Só agrupa outras redes' }];
const IP_STATUS = [{ value: 'active', label: 'Ativo' }, { value: 'reserved', label: 'Reservado' }, { value: 'deprecated', label: 'Desativado' }];
const n = (v) => (v == null ? 'muitos' : formatNumber(v, 0));
const pct = (v) => (v > 0 && v < 1 ? '<1%' : `${formatNumber(v, 0)}%`);
const num = (ip) => ip.split('.').reduce((t, p) => t * 256 + Number(p), 0);
const ipOf = (v) => [24, 16, 8, 0].map((b) => Math.floor(v / 2 ** b) % 256).join('.');

const networkFields = (sites) => [
  { name: 'cidr', label: 'Rede', required: true, placeholder: '10.0.10.0/24' },
  { name: 'name', label: 'Nome', required: true, maxLength: 120, placeholder: 'Usuários do 2º andar' },
  { name: 'status', label: 'Situação', type: 'select', options: NET_STATUS, value: 'active', required: true },
  { name: 'vlan', label: 'VLAN', type: 'number', min: 1, max: 4094 },
  { name: 'site_id', label: 'Localidade', type: 'select', number: true, options: [{ value: '', label: 'Sem localidade' }, ...Object.entries(sites).map(([value, label]) => ({ value, label }))] },
  { name: 'description', label: 'Descrição', maxLength: 255 },
  { name: 'critical', label: 'Rede crítica: os alertas dela têm prioridade', type: 'checkbox' },
];
const ADDRESS_FIELDS = [
  { name: 'ip', label: 'IP', required: true },
  { name: 'name', label: 'Nome', required: true, maxLength: 120 },
  { name: 'status', label: 'Situação', type: 'select', options: IP_STATUS, value: 'active', required: true },
  { name: 'mac', label: 'MAC esperado', hint: 'Avisa se outro equipamento usar este IP.' },
  { name: 'owner', label: 'Responsável', maxLength: 120 },
  { name: 'description', label: 'Descrição', maxLength: 255 },
];
const RANGE_FIELDS = [
  { name: 'name', label: 'Nome', required: true, maxLength: 120 },
  { name: 'kind', label: 'Uso', type: 'select', required: true, value: 'dhcp', options: [{ value: 'dhcp', label: 'Entregue por DHCP' }, { value: 'reserved', label: 'Reservada' }] },
  { name: 'start_ip', label: 'Primeiro IP', required: true },
  { name: 'end_ip', label: 'Último IP', required: true },
];

const Dot = ({ color, hollow }) => <span className="inline-block w-2.5 h-2.5 rounded-[3px] shrink-0" style={hollow ? { background: 'var(--viz-empty)' } : { background: color }} />;
const State = ({ value }) => <span className="inline-flex items-center gap-1.5"><Dot color={STATE[value][1]} />{STATE[value][0]}</span>;

function Addresses({ rows, isAdmin, onEdit, onDelete, onOpenPort }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[820px] text-xs tabular-nums">
        <Head cells={['IP', 'Nome', 'Situação', 'Onde está', 'MAC', 'Visto pela última vez', '']} />
        <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
          {rows.map((r) => (
            <tr key={r.ip} id={`ip-${r.ip}`}>
              <td className="py-2.5 pr-3 font-mono font-semibold whitespace-nowrap">{r.ip}</td>
              <td className="py-2.5 pr-3">
                <span className="font-semibold">{r.name || <span className={`font-normal ${MUTED}`}>sem nome</span>}</span>
                {(r.owner || r.description) && <span className={`block text-[11px] ${MUTED}`}>{[r.owner, r.description].filter(Boolean).join(', ')}</span>}
                {r.problems.map((p) => <span key={p.kind} className={`flex items-start gap-1 text-[11px] ${TONE.warn}`}><TriangleAlert className="w-3 h-3 mt-0.5 shrink-0" />{p.text}</span>)}
              </td>
              <td className="py-2.5 pr-3"><State value={r.state} />{r.range && <span className={`block text-[11px] ${MUTED}`}>faixa {r.range}</span>}</td>
              <td className="py-2.5 pr-3">
                {r.place ? <button onClick={() => onOpenPort(r.place.switch_id, r.place.port_id)} className="text-left font-semibold hover:underline">{r.place.switch}<span className={`block text-[11px] font-normal ${MUTED}`}>{r.place.wifi || r.place.port}</span></button> : <span className={MUTED}>–</span>}
              </td>
              <td className="py-2.5 pr-3 font-mono">{r.mac || '–'}</td>
              <td className="py-2.5 pr-3">{r.last_seen ? <>{when(r.last_seen)}<span className={`block text-[11px] ${MUTED}`}>{SOURCE[r.source]}</span></> : <span className={MUTED}>{r.gateway ? 'na configuração' : 'nunca'}</span>}</td>
              <td className="py-2.5 text-right whitespace-nowrap">
                {isAdmin && (r.id || !r.documented) && <button onClick={() => onEdit(r)} aria-label={`${r.id ? 'Editar' : 'Cadastrar'} ${r.ip}`} title={r.id ? 'Editar' : 'Cadastrar'} className="p-1.5 text-slate-400 hover:text-emerald-600">{r.id ? <Pencil className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}</button>}
                {isAdmin && r.id && <button onClick={() => onDelete(r)} aria-label={`Remover o cadastro de ${r.ip}`} title="Remover o cadastro" className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One square per address. Networks up to /22. */
function AddressMap({ net, onPick }) {
  const [base, bits] = net.cidr.split('/');
  const count = 2 ** (32 - Number(bits));
  const start = num(base);
  const rows = Object.fromEntries(net.addresses.map((a) => [a.ip, a]));
  const ranges = net.ranges.map((r) => [num(r.start_ip), num(r.end_ip)]);
  const edge = (i) => Number(bits) < 31 && (i === 0 || i === count - 1);
  return (
    <div>
      <div className="grid gap-[3px] grid-cols-[repeat(16,minmax(0,1fr))] sm:grid-cols-[repeat(32,minmax(0,1fr))]">
        {Array.from({ length: count }, (_, i) => {
          const ip = ipOf(start + i);
          const row = rows[ip];
          const inRange = ranges.some(([a, b]) => start + i >= a && start + i <= b);
          const label = edge(i) ? `${ip}: ${i ? 'broadcast' : 'endereço da rede'}` : `${ip}: ${row ? [STATE[row.state][0], row.name].filter(Boolean).join(', ') : inRange ? 'livre, dentro de uma faixa' : 'livre'}${row?.problems.length ? `. ${row.problems[0].text}` : ''}`;
          return (
            <button
              key={ip} type="button" title={label} aria-label={label} disabled={edge(i)} onClick={() => onPick(ip, row)}
              className="aspect-square rounded-[3px] text-[9px] leading-none hover:ring-2 hover:ring-emerald-400 disabled:opacity-30"
              style={{
                background: row ? STATE[row.state][1] : 'var(--viz-empty)', opacity: row?.state === 'gone' ? 0.45 : undefined,
                boxShadow: row?.problems.length ? 'inset 0 0 0 2px var(--viz-critical)' : !row && inRange ? 'inset 0 0 0 1px var(--viz-1)' : undefined,
              }}
            />
          );
        })}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-[11px]">
        {Object.entries(STATE).map(([k, [label, color]]) => <span key={k} className="inline-flex items-center gap-1.5"><Dot color={color} />{label}</span>)}
        <span className="inline-flex items-center gap-1.5"><Dot hollow />Livre</span>
        <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-[3px]" style={{ background: 'var(--viz-empty)', boxShadow: 'inset 0 0 0 1px var(--viz-1)' }} />Livre, em faixa</span>
        <span className="inline-flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-[3px]" style={{ boxShadow: 'inset 0 0 0 2px var(--viz-critical)' }} />Com problema</span>
      </div>
    </div>
  );
}

function Detail({ id, request, isAdmin, onBack, onOpenPort, download, setDialog, remove, version }) {
  const [net, setNet] = useState(null);
  const [error, setError] = useState('');
  const [text, setText] = useState('');
  const [state, setState] = useState('');
  const [checks, setChecks] = useState({});
  useEffect(() => {
    let alive = true;
    request(`/networks/${id}`).then((d) => alive && (setNet(d), setError(''))).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, version]);
  const back = <button onClick={onBack} className={BTN.ghost}><ArrowLeft className="w-3.5 h-3.5" /> Todas as redes</button>;
  if (error) return <div className="space-y-4">{back}<Failure>{error}</Failure></div>;
  if (!net) return <div className={`${CARD} h-72 animate-pulse`} />;
  const check = async (ip) => {
    setChecks((c) => ({ ...c, [ip]: 'Testando…' }));
    try {
      const r = await request('/check', { method: 'POST', body: { ip } });
      setChecks((c) => ({ ...c, [ip]: r.answered ? 'Respondeu: está em uso' : 'Não respondeu' }));
    } catch (e) {
      setChecks((c) => ({ ...c, [ip]: e.message }));
    }
  };
  const container = net.status === 'container';
  const wanted = text.trim().toLowerCase();
  const shown = net.addresses.filter((a) => (!state || (state === 'problem' ? a.problems.length : a.state === state)) && (!wanted || [a.ip, a.name, a.mac, a.owner, a.description, a.place?.switch, a.place?.port].some((v) => v?.toLowerCase().includes(wanted))));
  const edit = (ip, row) => setDialog({ kind: 'address', initial: row?.id ? { ...row, mac: row.expected_mac } : { ip, name: row?.name, mac: row?.mac } });
  const pick = (ip, row) => {
    if (!row) return isAdmin && edit(ip);
    setState('');
    return setText(ip);
  };
  const mapped = net.version === 4 && Number(net.cidr.split('/')[1]) >= 22;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        {back}
        <h3 className="text-lg font-bold">{net.name} <span className={`font-mono text-sm font-normal ${MUTED}`}>{net.cidr}</span></h3>
        <span className="ml-auto flex flex-wrap gap-2">
          {!container && <button onClick={() => download(`/export.csv?network_id=${id}`)} className={BTN.ghost}><Download className="w-3.5 h-3.5" /> Exportar CSV</button>}
          {isAdmin && <button onClick={() => setDialog({ kind: 'network', initial: net })} className={BTN.ghost}><Pencil className="w-3.5 h-3.5" /> Editar rede</button>}
        </span>
      </div>
      {container ? (
        <Panel title="Blocos livres" hint={`${pct(net.used_pct)} deste bloco já está dividido em ${net.networks} ${net.networks === 1 ? 'rede' : 'redes'}. Estes são os maiores espaços que sobram.`}>
          {net.blocks.length === 0 ? <p className={`text-xs ${MUTED}`}>Não sobra espaço.</p> : (
            <ul className="flex flex-wrap gap-2">
              {net.blocks.map((b) => (
                <li key={b.cidr}><button disabled={!isAdmin} onClick={() => setDialog({ kind: 'network', initial: { cidr: b.cidr, site_id: net.site_id } })} className={`${BTN.ghost} font-mono`}>{b.cidr} <span className={`font-sans font-normal ${MUTED}`}>{n(b.total)} IPs</span></button></li>
              ))}
            </ul>
          )}
          {net.more_blocks > 0 && <p className={`mt-3 text-[11px] ${MUTED}`}>E mais {net.more_blocks} blocos.</p>}
        </Panel>
      ) : (
        <>
          {!net.visible && <p className={`flex items-start gap-1.5 text-xs ${TONE.warn}`}><EyeOff className="w-3.5 h-3.5 mt-px shrink-0" />Nenhum switch informou a tabela ARP desta rede nos últimos 2 dias. Um equipamento ligado, mas quieto, pode aparecer aqui como livre. Cadastre o switch que é o gateway dela.</p>}
          {net.vlan_differs && <p className={`flex items-start gap-1.5 text-xs ${TONE.warn}`}><TriangleAlert className="w-3.5 h-3.5 mt-px shrink-0" />A rede está cadastrada na VLAN {net.vlan}, mas nos switches ela está na VLAN {net.vlan_seen.join(', ')}.</p>}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <StatPill label="Em uso" value={n(net.active)} note={`Vistos nos últimos ${net.active_days} dias`} />
            <StatPill label="Cadastrados sem sinal" value={n(net.waiting)} note="Escritos aqui, mas não vistos na rede" />
            <StatPill label="Livres" value={n(net.free)} note="Fora das faixas de DHCP e reservadas" />
            <StatPill label="DHCP" value={net.dhcp ? pct(net.dhcp.pct) : '–'} accent={net.dhcp_level === 'critical' ? TONE.bad : net.dhcp_level === 'warning' ? TONE.warn : undefined} note={net.dhcp ? `${n(net.dhcp.used)} de ${n(net.dhcp.total)} em uso` : 'Nenhuma faixa conhecida'} />
          </div>
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
            <Panel title="Mapa da rede" className="xl:col-span-2" hint={mapped ? (isAdmin ? 'Clique em um IP livre para cadastrar, ou em um usado para ver os detalhes.' : 'Clique em um IP usado para ver os detalhes.') : undefined}>
              {mapped ? <AddressMap net={net} onPick={pick} /> : <p className={`text-xs ${MUTED}`}>O mapa aparece em redes IPv4 de até 1.024 endereços. Use a lista abaixo.</p>}
            </Panel>
            <div className="space-y-5">
              <Panel title="Próximos IPs livres" hint="Primeiro os que nunca foram vistos em uso.">
                {net.candidates.length === 0 ? <p className={`text-xs ${MUTED}`}>Nenhum IP livre fora das faixas.</p> : (
                  <ul className="space-y-2 text-xs">
                    {net.candidates.map((ip) => (
                      <li key={ip} className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-semibold mr-auto">{ip}</span>
                        {checks[ip] && <span role="status" className={checks[ip].startsWith('Respondeu') ? TONE.bad : MUTED}>{checks[ip]}</span>}
                        {isAdmin && <button onClick={() => check(ip)} className="font-semibold text-emerald-700 dark:text-emerald-400 hover:underline">Testar com ping</button>}
                        {isAdmin && <button onClick={() => edit(ip)} className="font-semibold text-emerald-700 dark:text-emerald-400 hover:underline">Cadastrar</button>}
                      </li>
                    ))}
                  </ul>
                )}
                {isAdmin && net.candidates.length > 0 && <p className={`mt-3 text-[11px] ${MUTED}`}>Não responder ao ping não garante que está livre: alguns equipamentos bloqueiam.</p>}
              </Panel>
              <Panel title="Faixas" action={isAdmin && <button onClick={() => setDialog({ kind: 'range', initial: {} })} className={BTN.ghost}><Plus className="w-3.5 h-3.5" /> Faixa</button>}>
                {net.ranges.length === 0 ? <p className={`text-xs ${MUTED}`}>Nenhuma. Se o DHCP é de um servidor Windows ou Linux, cadastre a faixa aqui.</p> : (
                  <ul className="space-y-2.5 text-xs">
                    {net.ranges.map((r) => (
                      <li key={`${r.start_ip}-${r.id}`} className="flex items-start gap-2">
                        <span className="min-w-0 mr-auto"><b>{r.name}</b>, {r.kind === 'dhcp' ? 'DHCP' : 'reservada'}<span className={`block font-mono text-[11px] ${MUTED}`}>{r.start_ip} a {r.end_ip}</span>{r.switch && <span className={`block text-[11px] ${MUTED}`}>Da configuração de {r.switch}</span>}</span>
                        {isAdmin && r.id && <><button onClick={() => setDialog({ kind: 'range', initial: r })} aria-label={`Editar ${r.name}`} className="p-1 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button><button onClick={() => remove(`/ranges/${r.id}`, `a faixa ${r.name}`)} aria-label={`Remover ${r.name}`} className="p-1 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></>}
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </div>
          </div>
          <Panel
            title="Endereços"
            action={
              <div className="flex flex-wrap items-center gap-2">
                <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Filtrar por IP, nome, MAC ou porta" aria-label="Filtrar endereços" className={`${INPUT} w-60`} />
                <select value={state} onChange={(e) => setState(e.target.value)} aria-label="Situação" className={INPUT}>
                  <option value="">Todas as situações</option>
                  {Object.entries(STATE).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
                  <option value="problem">Com problema</option>
                </select>
                {isAdmin && <button onClick={() => edit('')} className={BTN.primary}><Plus className="w-3.5 h-3.5" /> Endereço</button>}
              </div>
            }
          >
            {shown.length === 0 ? <p className={`text-xs ${MUTED}`}>{net.addresses.length ? 'Nenhum endereço neste filtro.' : 'Nenhum endereço visto nem cadastrado nesta rede.'}</p> : <Addresses rows={shown} isAdmin={isAdmin} onOpenPort={onOpenPort} onEdit={(r) => edit(r.ip, r)} onDelete={(r) => remove(`/addresses/${r.id}`, `o cadastro de ${r.ip}`)} />}
            {net.more > 0 && <p className={`mt-3 text-[11px] ${MUTED}`}>A lista mostra os primeiros 5.000. Faltam {net.more}.</p>}
          </Panel>
        </>
      )}
    </div>
  );
}

function Suggestions({ rows, isAdmin, onAdopt }) {
  const [off, setOff] = useState(() => new Set());
  const [names, setNames] = useState({});
  if (!rows.length) return null;
  const nameOf = (r) => names[r.cidr] ?? (r.vlan ? `VLAN ${r.vlan}` : r.cidr);
  const chosen = rows.filter((r) => (r.guess ? off.has(r.cidr) : !off.has(r.cidr)));
  const toggle = (cidr) => setOff((s) => { const next = new Set(s); if (!next.delete(cidr)) next.add(cidr); return next; });
  return (
    <Panel
      title={`Redes encontradas e ainda não cadastradas: ${rows.length}`}
      hint="Lidas da configuração e do SNMP dos switches, ou deduzidas dos endereços vistos. Confira os nomes e cadastre."
      action={isAdmin && <button disabled={!chosen.length} onClick={() => onAdopt(chosen.map((r) => ({ cidr: r.cidr, name: nameOf(r).trim() || r.cidr, vlan: r.vlan })))} className={BTN.primary}><Check className="w-3.5 h-3.5" /> Cadastrar {chosen.length}</button>}
    >
      <div className="overflow-x-auto max-h-80 overflow-y-auto">
        <table className="w-full min-w-[640px] text-xs tabular-nums">
          <Head cells={[isAdmin ? '' : null, 'Rede', 'Nome', 'VLAN', 'De onde veio', 'IPs vistos'].filter((c) => c !== null)} />
          <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
            {rows.map((r) => (
              <tr key={r.cidr}>
                {isAdmin && <td className="py-2 pr-3"><input type="checkbox" aria-label={`Cadastrar ${r.cidr}`} checked={chosen.includes(r)} onChange={() => toggle(r.cidr)} className="w-4 h-4 accent-emerald-600" /></td>}
                <td className="py-2 pr-3 font-mono font-semibold">{r.cidr}</td>
                <td className="py-2 pr-3">{isAdmin ? <input value={nameOf(r)} maxLength={120} aria-label={`Nome de ${r.cidr}`} onChange={(e) => setNames({ ...names, [r.cidr]: e.target.value })} className={`${INPUT} w-44`} /> : nameOf(r)}</td>
                <td className="py-2 pr-3">{r.vlan ?? '–'}</td>
                <td className={`py-2 pr-3 ${MUTED}`}>{r.guess ? 'Endereços vistos. A máscara /24 é um palpite: confira.' : `${r.source} de ${r.switches.join(', ')}`}</td>
                <td className="py-2">{r.seen}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function ImportDialog({ request, onClose, onDone }) {
  const [text, setText] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const run = async (body, apply) => {
    try {
      const r = await request('/import', { method: 'POST', body: { text: body, apply } });
      setError('');
      setResult(r);
      if (apply) onDone(r);
    } catch (e) {
      setResult(null);
      setError(e.message);
    }
  };
  const read = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const bytes = await file.arrayBuffer();
    let body;
    try {
      body = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    } catch {
      body = new TextDecoder('windows-1252').decode(bytes); // what Excel saves in Brazil
    }
    setText(body);
    run(body, false);
  };
  return (
    <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
      <div role="dialog" aria-modal="true" aria-label="Importar planilha" onKeyDown={(e) => e.key === 'Escape' && onClose()} className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-lg space-y-4 shadow-xl">
        <h3 className="text-base font-bold">Importar planilha de IPs</h3>
        <p className={`text-xs ${MUTED}`}>Salve a planilha como CSV. A primeira linha precisa ter as colunas <b>ip</b> e <b>nome</b>. Também são lidas: situação (ativo, reservado ou desativado), mac, responsável e descrição. IPs que já existem são atualizados.</p>
        <input type="file" accept=".csv,text/csv,text/plain" onChange={read} aria-label="Arquivo CSV" className="text-xs" />
        <Failure>{error}</Failure>
        {result && (
          <div className="text-xs space-y-1">
            <p><b>{result.added}</b> novos, <b>{result.changed}</b> alterados, <b>{result.same}</b> iguais e <b>{result.errors_total}</b> linhas com erro, que ficam de fora.</p>
            <ul className={`max-h-32 overflow-y-auto ${TONE.warn}`}>{result.errors.map((e) => <li key={e.line}>Linha {e.line}: {e.error}</li>)}</ul>
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button onClick={onClose} className={BTN.ghost}>Cancelar</button>
          <button autoFocus disabled={!result || result.added + result.changed === 0} onClick={() => run(text, true)} className={BTN.primary}>Importar</button>
        </div>
      </div>
    </div>
  );
}

const SETTINGS = [
  ['active_days', 'Em uso se visto nos últimos (dias)'], ['warning_pct', 'Avisar quando a rede ou o DHCP passar de (%)'], ['critical_pct', 'Crítico a partir de (%)'],
  ['min_hosts', 'Só avisar em redes com pelo menos (IPs)'], ['conflict_hours', 'Procurar conflitos nas últimas (horas)'], ['history_days', 'Guardar o histórico de IPs por (dias)'],
];

function Settings({ request, isAdmin }) {
  const [form, setForm] = useState(null);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    request('/settings').then(setForm).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const save = async (e) => {
    e.preventDefault();
    try {
      setForm(await request('/settings', { method: 'PUT', body: Object.fromEntries(Object.entries(form).map(([k, v]) => [k, Number(v)])) }));
      setError('');
      setSaved(true);
    } catch (err) {
      setSaved(false);
      setError(err.message);
    }
  };
  if (!form) return <Failure>{error}</Failure>;
  return (
    <Panel title="Limites" hint={isAdmin ? undefined : 'Só administradores alteram.'}>
      <form onSubmit={save} className="space-y-3 max-w-xl">
        {SETTINGS.map(([k, label]) => (
          <label key={k} className="flex items-center justify-between gap-4 text-xs">{label}<input required type="number" min="1" disabled={!isAdmin} value={form[k]} onChange={(e) => { setSaved(false); setForm({ ...form, [k]: e.target.value }); }} className={`${INPUT} w-24`} /></label>
        ))}
        <Failure>{error}</Failure>
        {isAdmin && <div className="flex items-center gap-3"><button className={BTN.primary}>Salvar</button>{saved && <span role="status" className={`text-xs ${TONE.good}`}>Limites salvos.</span>}</div>}
      </form>
    </Panel>
  );
}

export default function IpamView({ authFetch, isAdmin, onOpenPort, pushToast }) {
  const request = caller(authFetch, '/ipam');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useState('networks');
  const [open, setOpen] = useState(null);
  const [dialog, setDialog] = useState(null);
  const [version, setVersion] = useState(0);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState(null);
  const asked = useRef('');

  useEffect(() => {
    let alive = true;
    request('/overview').then((d) => alive && (setData(d), setError(''))).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);
  useEffect(() => {
    const q = query.trim();
    asked.current = q;
    if (q.length < 2) return setHits(null);
    const timer = setTimeout(() => {
      request(`/addresses?q=${encodeURIComponent(q)}`).then((d) => asked.current === q && setHits(d)).catch((e) => setError(e.message));
    }, 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, version]);

  const changed = () => setVersion((v) => v + 1);
  const remove = async (path, what) => {
    if (!window.confirm(`Remover ${what}?`)) return;
    try {
      await request(path, { method: 'DELETE' });
      changed();
    } catch (e) {
      pushToast(e.message, 'error');
    }
  };
  const download = async (path) => {
    const res = await authFetch(`/api/ipam${path}`).catch(() => null);
    if (!res?.ok) return pushToast('Não foi possível exportar.', 'error');
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement('a'), { href: url, download: 'enderecos-ip.csv' });
    a.click();
    return setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const adopt = async (networks) => {
    try {
      const r = await request('/networks/adopt', { method: 'POST', body: { networks } });
      pushToast(`${r.added} ${r.added === 1 ? 'rede cadastrada' : 'redes cadastradas'}.`, 'success');
      changed();
    } catch (e) {
      pushToast(e.message, 'error');
    }
  };
  const save = (base) => async (values) => {
    const id = dialog.initial.id;
    await request(id ? `${base}/${id}` : base, { method: id ? 'PUT' : 'POST', body: values });
    changed();
  };
  const editAddress = (r) => setDialog({ kind: 'address', initial: r.id ? { ...r, mac: r.expected_mac } : { ip: r.ip, name: r.name, mac: r.mac } });
  const table = (rows) => <Addresses rows={rows} isAdmin={isAdmin} onOpenPort={onOpenPort} onEdit={editAddress} onDelete={(r) => remove(`/addresses/${r.id}`, `o cadastro de ${r.ip}`)} />;
  const kinds = { network: ['rede', '/networks', networkFields(data?.sites || {})], address: ['endereço', '/addresses', ADDRESS_FIELDS], range: ['faixa', '/ranges', RANGE_FIELDS] };

  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={Hash} title="Endereços IP" subtitle={data ? `Quem usa cada IP, lido da rede a cada 5 minutos. Última leitura: ${when(data.last_run_at)}` : 'Quem usa cada IP da rede'}>
        <button onClick={() => download('/export.csv')} className={BTN.ghost}><Download className="w-3.5 h-3.5" /> Exportar CSV</button>
        {isAdmin && <button onClick={() => setDialog({ kind: 'import' })} className={BTN.ghost}><Upload className="w-3.5 h-3.5" /> Importar planilha</button>}
        {isAdmin && <button onClick={() => setDialog({ kind: 'network', initial: {} })} className={BTN.primary}><Plus className="w-3.5 h-3.5" /> Nova rede</button>}
      </PageHeader>
      <Failure>{error}</Failure>
      {open ? (
        <Detail id={open} request={request} isAdmin={isAdmin} onBack={() => setOpen(null)} onOpenPort={onOpenPort} download={download} setDialog={setDialog} remove={remove} version={version} />
      ) : !data ? <div className={`${CARD} h-72 animate-pulse`} /> : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <Segmented value={tab} onChange={setTab} options={[{ value: 'networks', label: 'Redes' }, { value: 'problems', label: `Problemas ${data.problems.length}` }, { value: 'settings', label: 'Limites' }]} />
            <label className="relative ml-auto w-full sm:w-80"><Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar IP, nome, MAC ou responsável" aria-label="Buscar endereço" className={`${INPUT} w-full !pl-8`} /></label>
          </div>
          {hits ? (
            <Panel title={`Resultado da busca: ${hits.length}${hits.length === 200 ? ' ou mais' : ''}`}>{hits.length ? table(hits) : <p className={`text-xs ${MUTED}`}>Nenhum endereço encontrado.</p>}</Panel>
          ) : tab === 'settings' ? <Settings request={request} isAdmin={isAdmin} /> : tab === 'problems' ? (
            <Panel title="Endereços com problema" hint="Conflitos e diferenças entre o que está cadastrado e o que a rede mostra.">{data.problems.length ? table(data.problems) : <p className={`text-xs ${MUTED}`}>Nenhum problema encontrado.</p>}</Panel>
          ) : (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                <StatPill label="Redes" value={data.totals.networks} />
                <StatPill label="IPs em uso" value={formatNumber(data.totals.active, 0)} />
                <StatPill label="IPs cadastrados" value={formatNumber(data.totals.documented, 0)} />
                <StatPill label="Redes quase cheias" value={data.totals.tight} accent={data.totals.tight ? TONE.warn : undefined} />
              </div>
              <Suggestions rows={data.suggestions} isAdmin={isAdmin} onAdopt={adopt} />
              <Panel title="Redes">
                {data.networks.length === 0 ? <p className={`text-xs ${MUTED}`}>Nenhuma rede cadastrada.{data.suggestions.length > 0 && ' Comece pelas encontradas acima.'}</p> : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[860px] text-xs tabular-nums">
                      <Head cells={['Rede', 'VLAN', 'Localidade', 'Ocupação', 'Livres', 'DHCP', 'Leitura', '']} />
                      <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                        {data.networks.map((x) => {
                          const group = x.status === 'container';
                          return (
                            <tr key={x.id} className={x.status === 'deprecated' ? 'opacity-60' : ''}>
                              <td className="py-2.5 pr-3">
                                <button onClick={() => setOpen(x.id)} className="flex items-start gap-2 text-left hover:underline" style={{ paddingLeft: x.depth * 18 }}>
                                  {group ? <Folder className="w-4 h-4 text-slate-400 shrink-0" /> : <Network className="w-4 h-4 text-emerald-600 shrink-0" />}
                                  <span><b>{x.name}</b>{x.critical && <Star className="inline w-3 h-3 ml-1 text-amber-500" aria-label="Rede crítica" />}<span className={`block font-mono text-[11px] ${MUTED}`}>{x.cidr}{!group && x.status !== 'active' && `, ${NET_STATUS.find((s) => s.value === x.status).label.toLowerCase()}`}</span></span>
                                </button>
                              </td>
                              <td className="py-2.5 pr-3">{x.vlan || x.vlan_seen?.join(', ') || '–'}{x.vlan_differs && <TriangleAlert className={`inline w-3 h-3 ml-1 ${TONE.warn}`} aria-label={`Nos switches: VLAN ${x.vlan_seen.join(', ')}`} />}</td>
                              <td className="py-2.5 pr-3">{data.sites[x.site_id] || '–'}</td>
                              <td className="py-2.5 pr-3"><Meter pct={x.used_pct} level={x.level} text={group ? `${pct(x.used_pct)} dividido` : `${pct(x.used_pct)}, ${n(x.used)} de ${n(x.total)}`} /></td>
                              <td className="py-2.5 pr-3">{group ? '–' : n(x.free)}</td>
                              <td className="py-2.5 pr-3">{x.dhcp ? <Meter pct={x.dhcp.pct} level={x.dhcp_level} text={pct(x.dhcp.pct)} /> : '–'}</td>
                              <td className="py-2.5 pr-3">{group ? '' : x.visible ? <span className={`inline-flex items-center gap-1 ${MUTED}`} title="Um switch informa a tabela ARP desta rede"><Eye className="w-3.5 h-3.5" />com ARP</span> : <span className={`inline-flex items-center gap-1 ${TONE.warn}`} title="Sem a tabela ARP, um equipamento quieto aparece como livre"><EyeOff className="w-3.5 h-3.5" />sem ARP</span>}{x.problems > 0 && <span className={`block ${TONE.warn}`}>{x.problems} com problema</span>}</td>
                              <td className="py-2.5 text-right whitespace-nowrap">{isAdmin && <><button onClick={() => setDialog({ kind: 'network', initial: x })} aria-label={`Editar ${x.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button><button onClick={() => remove(`/networks/${x.id}`, `a rede ${x.name}`)} aria-label={`Remover ${x.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></>}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                <p className={`mt-4 flex items-start gap-1.5 text-[11px] ${MUTED}`}><Radar className="w-3.5 h-3.5 shrink-0" />Nada é varrido: a leitura junta ARP, Wi-Fi, LLDP, sFlow e a configuração dos switches.</p>
              </Panel>
            </>
          )}
        </>
      )}
      {dialog?.kind === 'import' && <ImportDialog request={request} onClose={() => setDialog(null)} onDone={(r) => { setDialog(null); changed(); pushToast(`${r.added} IPs novos e ${r.changed} alterados.`, 'success'); }} />}
      {kinds[dialog?.kind] && <FormDialog title={`${dialog.initial.id ? 'Editar' : 'Cadastrar'} ${kinds[dialog.kind][0]}`} fields={kinds[dialog.kind][2]} initial={dialog.initial} onSave={save(kinds[dialog.kind][1])} onClose={() => setDialog(null)} />}
    </div>
  );
}
