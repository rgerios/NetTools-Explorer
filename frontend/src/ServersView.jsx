import React, { useEffect, useState } from 'react';
import { BatteryCharging, Box, Check, CircleHelp, HardDrive, KeyRound, Monitor, Pause, Pencil, Plus, Power, Radar, RefreshCw, Server, ShieldCheck, Trash2, TriangleAlert, Wrench } from 'lucide-react';
import { Legend, TimeSeries, formatNumber } from './charts';
import { Failure, FormDialog, Head, INPUT, MUTED, Meter, TONE, caller, day, when } from './forms';
import { BTN, CARD, PageHeader, Panel, Segmented, StatPill } from './ui';

const KIND = { host: ['Hipervisor', Server], server: ['Servidor', Server], vm: ['VM', Monitor], container: ['Contêiner', Box], ups: ['Nobreak', BatteryCharging], storage: ['Storage', HardDrive] };
const STATE = { on: [Check, 'good', 'Ligado'], off: [Power, 'muted', 'Desligado'], suspended: [Pause, 'warn', 'Suspenso'], maintenance: [Wrench, 'warn', 'Em manutenção'], unknown: [CircleHelp, 'muted', 'Sem leitura'] };
const HEALTH = { ok: ['good', 'Normal'], warn: ['warn', 'Atenção'], fault: ['bad', 'Falha'], unknown: ['muted', '–'] };
const ENVIRONMENT = { production: 'Produção', staging: 'Homologação', development: 'Desenvolvimento' };
const CRITICALITY = { high: 'Alta', medium: 'Média', low: 'Baixa' };
const POWER = { mains: 'Rede elétrica', battery: 'Bateria', bypass: 'Bypass', none: 'Saída desligada' };
const TOOLS = { running: 'Em execução', stopped: 'Parado ou sem resposta', missing: 'Não instalado' };
const CREDENTIAL = { ssh: 'SSH (Linux e Windows)', snmp: 'SNMP', redfish: 'iDRAC, iLO e outras placas', vmware: 'VMware', proxmox: 'Proxmox' };
const HIT = { found: ['good', 'Acesso confirmado'], refused: ['warn', 'Recusado'], untried: ['muted', 'Não testado'], error: ['warn', 'Sem leitura'], known: ['muted', 'Já cadastrado'] };
const HOW = {
  ssh: 'Use uma conta comum, sem privilégio de administrador. No Windows é preciso ter o OpenSSH Server ativo.',
  snmp: 'Use uma community ou um usuário só de leitura. No v2c a community passa pela rede sem criptografia; prefira v3.',
  redfish: 'Crie na placa de gerência um usuário com o papel Read Only.',
  vmware: 'Crie um usuário e dê a ele o papel Read-only no alto do inventário, com propagação.',
  proxmox: 'Crie um token de API e dê a ele o papel PVEAuditor em /, com propagação. Usuário: o ID do token, como leitura@pve!dctools. Senha: o segredo do token.',
};
const LIMITS = [
  ['interval_minutes', 'Ler a cada (minutos)', 1, 1440], ['cpu_pct', 'CPU alta a partir de (%)', 1, 100, 'Média da última hora'], ['mem_pct', 'Memória alta a partir de (%)', 1, 100, 'Média da última hora'],
  ['disk_warn_pct', 'Disco: atenção a partir de (%)', 1, 100], ['disk_critical_pct', 'Disco: crítico a partir de (%)', 1, 100], ['snapshot_days', 'Avisar snapshot com mais de (dias)', 1, 3650],
  ['eol_days', 'Avisar fim do suporte antes de (dias)', 0, 3650], ['gone_days', 'Esquecer o que sumiu após (dias)', 1, 3650, 'O que tem dados preenchidos fica'],
];

const options = (o) => Object.entries(o).map(([value, label]) => ({ value, label }));
const size = (b) => (b == null ? '–' : b >= 2 ** 40 ? `${formatNumber(b / 2 ** 40, 1)} TB` : b >= 2 ** 30 ? `${formatNumber(b / 2 ** 30, 0)} GB` : `${formatNumber(b / 2 ** 20, 0)} MB`);
const span = (s) => (s == null ? null : s >= 86400 ? `${Math.floor(s / 86400)} dias` : s >= 3600 ? `${Math.floor(s / 3600)} h` : `${Math.floor(s / 60)} min`);
const pct = (used, total) => (used == null || !total ? null : (100 * used) / total);
const share = (v) => (v == null ? '–' : `${formatNumber(v, 0)}%`);

const State = ({ value }) => {
  const [Icon, tone, label] = STATE[value] || STATE.unknown;
  return <span className={`inline-flex items-center gap-1.5 font-semibold whitespace-nowrap ${TONE[tone]}`}><Icon className="w-3.5 h-3.5 shrink-0" />{label}</span>;
};
const Usage = ({ value, warn, critical = 101 }) => (value == null ? <span className={MUTED}>–</span> : <Meter pct={value} level={value >= critical ? 'critical' : value >= warn ? 'warning' : 'ok'} text={share(value)} />);
const Facts = ({ rows }) => <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-xs">{rows.filter(([, v]) => v != null && v !== '').map(([k, v]) => <React.Fragment key={k}><dt className={MUTED}>{k}</dt><dd className="font-medium break-words whitespace-pre-line">{v}</dd></React.Fragment>)}</dl>;
const Support = ({ value }) => value && value.state !== 'ok' && <span className={`block text-[11px] ${value.state === 'ended' ? TONE.bad : TONE.warn}`}>{value.state === 'ended' ? 'Sem suporte desde' : 'Suporte até'} {day(value.date)}</span>;

function Many({ title, items, mono }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  const shown = all ? items : items.slice(0, 12);
  return (
    <section>
      <h4 className="eyebrow mb-2">{title}: {items.length}</h4>
      <p className={`text-xs break-words ${mono ? 'font-mono' : ''}`}>{shown.join(', ')}{items.length > shown.length && <button onClick={() => setAll(true)} className="ml-1.5 font-sans font-semibold text-emerald-700 dark:text-emerald-400 hover:underline">ver todos</button>}</p>
    </section>
  );
}

const infoFields = (m) => {
  const hint = (f) => (m.from_note[f] ? { hint: `Na nota da VM: ${ENVIRONMENT[m.from_note[f]] || CRITICALITY[m.from_note[f]] || m.from_note[f]}` } : {});
  return [
    { name: 'application', label: 'Aplicação que roda nele', maxLength: 255, wide: true, ...hint('application') },
    { name: 'owner', label: 'Responsável', maxLength: 255, ...hint('owner') },
    { name: 'sectors', label: 'Setores que usam', maxLength: 255, placeholder: 'Faturamento, Recepção', ...hint('sectors') },
    { name: 'environment', label: 'Ambiente', type: 'select', options: [{ value: '', label: 'Não informado' }, ...options(ENVIRONMENT)], ...hint('environment') },
    { name: 'criticality', label: 'Criticidade', type: 'select', options: [{ value: '', label: 'Não informada' }, ...options(CRITICALITY)], ...hint('criticality') },
    { name: 'notes', label: 'Observações', type: 'textarea', wide: true, maxLength: 4000 },
  ];
};

function Detail({ id, version, settings, isAdmin, request, onOpen, onClose, onEdit, onForget }) {
  const [hours, setHours] = useState(24);
  const [m, setM] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    request(`/${id}?hours=${hours}`).then((d) => alive && (setM(d), setError(''))).catch((e) => alive && setError(e.message));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, hours, version]);
  const close = <button onClick={onClose} className={BTN.ghost}>Fechar</button>;
  if (!m) return <Panel title="Carregando…" action={close}><Failure>{error}</Failure></Panel>;
  const lines = [['cpu', 'CPU', 'var(--viz-1)'], ['mem', 'Memória', 'var(--viz-2)'], ['disk', 'Disco mais cheio', 'var(--viz-4)']].filter(([k]) => m.series.some((p) => p[k] != null)).map(([key, label, color]) => ({ key, label, color }));
  const groups = [...new Set(m.parts.map((p) => p.group))];
  return (
    <Panel title={m.name} action={close}>
      <div className="space-y-6">
        <Failure>{error}</Failure>
        {m.gone_at && <p className={`text-xs ${TONE.warn}`}>Não aparece mais na fonte desde {when(m.gone_at)}.{isAdmin && <button onClick={() => onForget(m)} className="ml-1.5 font-semibold hover:underline">Remover da lista</button>}</p>}
        <section>
          <div className="flex items-center justify-between gap-2 mb-2"><h4 className="eyebrow">Para que serve</h4>{isAdmin && <button onClick={() => onEdit(m)} className={BTN.ghost}><Pencil className="w-3.5 h-3.5" /> Editar</button>}</div>
          {m.application || m.owner || m.sectors || m.notes ? <Facts rows={[['Aplicação', m.application], ['Responsável', m.owner], ['Setores', m.sectors], ['Ambiente', ENVIRONMENT[m.environment]], ['Criticidade', CRITICALITY[m.criticality]], ['Observações', m.notes]]} /> : <p className={`text-xs ${MUTED}`}>Ninguém informou a aplicação nem o responsável.</p>}
          {m.annotation && <details className="mt-3 text-xs"><summary className={`cursor-pointer ${MUTED}`}>Nota no hipervisor</summary><p className="mt-1.5 whitespace-pre-line break-words">{m.annotation}</p></details>}
        </section>
        <Facts
          rows={[
            ['Tipo', KIND[m.kind][0]], ['Estado', <State key="s" value={m.state} />], ['Ligado há', span(m.uptime)], ['Sistema', m.os && <>{m.os}<Support value={m.support} /></>], ['Kernel ou versão', m.kernel], ['Nome na rede', m.hostname],
            ['Endereços IP', m.ips.join(', ')], ['MAC', m.macs.map((x) => x.match(/../g).join(':')).join(', ')],
            ['Roda em', m.parent && (m.parent_id ? <button key="p" onClick={() => onOpen(m.parent_id)} className="font-semibold hover:underline">{m.parent}</button> : m.parent)], ['Cluster', m.cluster],
            ['Equipamento', [m.manufacturer, m.model].filter(Boolean).join(' ')], ['Número de série', m.serial], ['Processador', [m.cpu_count && `${m.cpu_count} CPUs`, m.cpu_model].filter(Boolean).join(', ')],
            ['Memória', m.mem_total && `${m.mem_used != null ? `${size(m.mem_used)} de ` : ''}${size(m.mem_total)}`], ['Agente na VM', m.kind === 'vm' ? TOOLS[m.guest_tools] : null], ['Lido por', m.sources.map((s) => s.name).join(', ')],
          ]}
        />
        {m.power && <Facts rows={[['Alimentação', POWER[m.power.source]], ['Carga da bateria', m.power.charge_pct != null && share(m.power.charge_pct)], ['Autonomia estimada pelo nobreak', m.power.minutes != null && `${m.power.minutes} min`], ['Uso da capacidade', m.power.load_pct != null && share(m.power.load_pct)], ['Tensão de entrada', m.power.input_volts && `${m.power.input_volts} V`], ['Temperatura', m.power.temperature && `${m.power.temperature} °C`], ['Bateria', m.power.replace_battery ? <b key="b" className={TONE.bad}>Precisa ser trocada</b> : m.power.battery_low ? <b key="b" className={TONE.bad}>Fraca</b> : null]].map(([k, v]) => [k, v || null])} />}
        {lines.length > 0 && (
          <section>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3"><Legend items={lines} /><Segmented options={[{ value: 24, label: '24 h' }, { value: 168, label: '7 dias' }, { value: 720, label: '30 dias' }]} value={hours} onChange={setHours} /></div>
            <TimeSeries data={m.series} bucketSeconds={m.bucket_seconds} height={180} unit="%" domain={[0, 100]} lines={lines} />
          </section>
        )}
        {m.disks.length > 0 && <section><h4 className="eyebrow mb-2">Discos</h4><ul className="space-y-1.5 text-xs">{m.disks.map((d) => <li key={d.name} className="flex flex-wrap items-center justify-between gap-2"><span className="font-mono break-all">{d.name}</span><span className="flex items-center gap-3"><Usage value={pct(d.used, d.total)} warn={settings.disk_warn_pct} critical={settings.disk_critical_pct} /><span className={MUTED}>{size(d.total)}</span></span></li>)}</ul></section>}
        {groups.map((g) => (
          <section key={g}>
            <h4 className="eyebrow mb-2">{g}</h4>
            <ul className="space-y-1 text-xs">{m.parts.filter((p) => p.group === g).map((p, i) => <li key={i} className="flex justify-between gap-3"><span>{p.name}</span><span>{p.value}{p.state !== 'unknown' && <span className={`ml-3 font-semibold ${TONE[HEALTH[p.state][0]]}`}>{HEALTH[p.state][1]}</span>}</span></li>)}</ul>
          </section>
        ))}
        {m.guests.length > 0 && <section><h4 className="eyebrow mb-2">O que roda nele: {m.guests.length}</h4><ul className="space-y-1 text-xs">{m.guests.map((g) => <li key={g.id} className="flex justify-between gap-3"><button onClick={() => onOpen(g.id)} className="font-semibold text-left hover:underline">{g.name}</button><State value={g.state} /></li>)}</ul></section>}
        {m.snapshots.length > 0 && <section><h4 className="eyebrow mb-2">Snapshots</h4><ul className="space-y-1 text-xs">{m.snapshots.map((s, i) => <li key={i} className="flex justify-between gap-3"><span>{s.name}</span><span className={MUTED}>{when(s.at)}</span></li>)}</ul></section>}
        <Many title="Serviços em execução" items={m.services} />
        <Many title="Portas abertas" items={m.ports} mono />
        <Many title="Programas instalados" items={m.programs} />
      </div>
    </Panel>
  );
}

function Machines({ data, isAdmin, request, onChange, pushToast }) {
  const [openId, setOpenId] = useState(null);
  const [edit, setEdit] = useState(null);
  const [text, setText] = useState('');
  const [kind, setKind] = useState('');
  const [only, setOnly] = useState('');
  const { machines, settings, problems } = data;
  const wrong = {};
  problems.forEach((p) => { if (p.machine_id) (wrong[p.machine_id] ||= []).push(p); });
  // A host runs the virtual machines, and a UPS or storage has no application.
  const nobody = (m) => !m.gone_at && !(m.owner && (m.application || ['host', 'ups', 'storage'].includes(m.kind)));
  const filters = { problem: (m) => wrong[m.id], nobody, off: (m) => m.state === 'off', support: (m) => m.support?.state === 'ended', gone: (m) => m.gone_at };
  const wanted = text.trim().toLowerCase();
  const shown = machines.filter((m) => (!kind || m.kind === kind) && (only ? filters[only](m) : !m.gone_at) && (!wanted || [m.name, m.hostname, m.os, m.application, m.owner, m.sectors, m.parent, m.cluster, m.serial, ...m.ips].some((v) => v?.toLowerCase().includes(wanted))));
  const live = machines.filter((m) => !m.gone_at);
  const guests = live.filter((m) => m.virtual);
  const forget = async (m) => {
    if (!window.confirm(`Remover ${m.name} e o que foi escrito sobre ele?`)) return;
    try {
      onChange(await request(`/${m.id}`, { method: 'DELETE' }));
      setOpenId(null);
    } catch (e) {
      pushToast(e.message, 'error');
    }
  };
  return (
    <>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatPill label="Servidores físicos" value={live.filter((m) => !m.virtual && ['host', 'server'].includes(m.kind)).length} note={`${live.filter((m) => m.kind === 'host').length} hipervisores`} />
        <StatPill label="VMs e contêineres" value={guests.length} note={`${guests.filter((m) => m.state === 'on').length} ligados`} />
        <StatPill label="Pedem atenção" value={Object.values(wrong).filter((l) => l.some((p) => p.severity !== 'info')).length} accent={problems.some((p) => p.severity === 'critical') ? TONE.bad : undefined} />
        <StatPill label="Sem aplicação ou responsável" value={live.filter(nobody).length} accent={live.some(nobody) ? TONE.warn : undefined} />
      </div>
      <div className={openId ? 'grid grid-cols-1 xl:grid-cols-3 gap-5 items-start' : ''}>
        {openId && <div className="xl:order-2"><Detail key={openId} id={openId} version={data} settings={settings} isAdmin={isAdmin} request={request} onOpen={setOpenId} onClose={() => setOpenId(null)} onEdit={setEdit} onForget={forget} /></div>}
        <Panel
          title={`Servidores e VMs: ${shown.length}`} className={openId ? 'xl:col-span-2 min-w-0' : ''}
          action={
            <div className="flex flex-wrap gap-2">
              <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Nome, IP, aplicação, responsável" aria-label="Filtrar servidores" className={`${INPUT} w-60`} />
              <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Tipo" className={INPUT}><option value="">Todos os tipos</option>{Object.entries(KIND).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}</select>
              <select value={only} onChange={(e) => setOnly(e.target.value)} aria-label="Mostrar" className={INPUT}><option value="">Todos</option><option value="problem">Com avisos</option><option value="nobody">Sem aplicação ou responsável</option><option value="off">Desligados</option><option value="support">Sem suporte</option><option value="gone">Sumiram da fonte</option></select>
            </div>
          }
        >
          {shown.length === 0 ? <p className={`text-xs ${MUTED}`}>Nada neste filtro.</p> : (
            <div className="overflow-x-auto">
              <table className={`w-full text-xs tabular-nums ${openId ? 'min-w-[640px]' : 'min-w-[900px]'}`}>
                <Head cells={['Nome', 'Aplicação e responsável', ...(openId ? [] : ['Sistema', 'Endereço']), 'CPU', 'Memória', 'Disco mais cheio', 'Estado']} />
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {shown.map((m) => {
                    const [label, Icon] = KIND[m.kind];
                    return (
                      <tr key={m.id}>
                        <td className="py-2.5 pr-3">
                          <button onClick={() => setOpenId(m.id)} className="flex items-center gap-1.5 text-left font-semibold hover:underline"><Icon className={`w-3.5 h-3.5 shrink-0 ${MUTED}`} />{m.name}</button>
                          <span className={`block text-[11px] ${MUTED}`}>{label}{m.parent && ` em ${m.parent}`}</span>
                          {wrong[m.id]?.filter((p) => p.kind !== 'support').map((p, i) => <span key={i} className={`block text-[11px] ${p.severity === 'critical' ? TONE.bad : TONE.warn}`}>{p.text}</span>)}
                        </td>
                        <td className="py-2.5 pr-3">{m.application || <span className={MUTED}>–</span>}<span className={`block text-[11px] ${MUTED}`}>{[m.owner, m.sectors].filter(Boolean).join('. Usam: ')}</span></td>
                        {!openId && <>
                        <td className="py-2.5 pr-3">{m.os || [m.manufacturer, m.model].filter(Boolean).join(' ') || '–'}<Support value={m.support} /></td>
                        <td className="py-2.5 pr-3 font-mono">{m.ips[0] || '–'}{m.ips.length > 1 && <span className={`block font-sans text-[11px] ${MUTED}`}>e mais {m.ips.length - 1}</span>}</td>
                        </>}
                        <td className="py-2.5 pr-3"><Usage value={m.cpu_pct} warn={settings.cpu_pct} /></td>
                        <td className="py-2.5 pr-3"><Usage value={pct(m.mem_used, m.mem_total)} warn={settings.mem_pct} /></td>
                        <td className="py-2.5 pr-3"><Usage value={m.disk_pct} warn={settings.disk_warn_pct} critical={settings.disk_critical_pct} /></td>
                        <td className="py-2.5">{m.power?.source === 'battery' ? <b className={TONE.bad}>Na bateria</b> : <State value={m.state} />}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      {edit && <FormDialog title={edit.name} fields={infoFields(edit)} initial={edit.typed} onClose={() => setEdit(null)} onSave={async (v) => { await request(`/${edit.id}/info`, { method: 'PUT', body: v }); onChange(await request('')); }} />}
    </>
  );
}

function Storages({ data }) {
  const { storages, settings } = data;
  return (
    <Panel title={`Armazenamento: ${storages.length}`} hint="Datastores do VMware e storages do Proxmox.">
      {storages.length === 0 ? <p className={`text-xs ${MUTED}`}>Nenhum datastore lido.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-xs tabular-nums">
            <Head cells={['Nome', 'Fonte', 'Uso', 'Livre', 'Total', 'Acesso']} />
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {storages.map((s) => (
                <tr key={s.id}><td className="py-2.5 pr-3 font-semibold">{s.name}<span className={`block text-[11px] font-normal ${MUTED}`}>{s.kind}</span></td><td className="pr-3">{s.source}</td><td className="pr-3"><Usage value={pct(s.used, s.total)} warn={settings.disk_warn_pct} critical={settings.disk_critical_pct} /></td><td className="pr-3">{s.used == null ? '–' : size(s.total - s.used)}</td><td className="pr-3">{size(s.total)}</td><td>{s.available === false ? <b className={TONE.warn}>Indisponível</b> : s.shared ? 'Vários hosts' : s.shared === false ? 'Um host' : '–'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

const credentialFields = (editing) => {
  const snmp = (f) => f.kind === 'snmp';
  const v3 = (f) => snmp(f) && f.version === '3';
  const secret = { type: 'password', autoComplete: 'new-password', maxLength: 300, required: !editing, placeholder: editing ? 'manter a atual' : '' };
  return [
    { name: 'name', label: 'Nome', required: true, maxLength: 120, placeholder: 'Leitura nos servidores Linux' },
    { name: 'kind', label: 'Para acessar', type: 'select', required: true, value: 'ssh', options: options(CREDENTIAL), disabled: editing },
    { name: 'version', label: 'Versão do SNMP', type: 'select', required: true, value: '2c', options: [{ value: '2c', label: 'v2c' }, { value: '3', label: 'v3' }], show: snmp },
    { name: 'username', label: 'Usuário', required: true, maxLength: 255, autoComplete: 'off', show: (f) => !snmp(f) || v3(f) },
    { name: 'password', label: 'Senha, community ou segredo do token', ...secret, maxLength: 500, show: (f) => !v3(f) },
    { name: 'auth_protocol', label: 'Autenticação', type: 'select', value: 'sha', options: [{ value: '', label: 'Sem autenticação' }, { value: 'sha', label: 'SHA' }, { value: 'sha256', label: 'SHA-256' }, { value: 'sha512', label: 'SHA-512' }, { value: 'md5', label: 'MD5' }], show: v3 },
    { name: 'auth_password', label: 'Senha de autenticação', ...secret, show: (f) => v3(f) && f.auth_protocol },
    { name: 'priv_protocol', label: 'Criptografia', type: 'select', value: 'aes', options: [{ value: '', label: 'Sem criptografia' }, { value: 'aes', label: 'AES-128' }, { value: 'aes256', label: 'AES-256' }, { value: 'des', label: 'DES' }], show: (f) => v3(f) && f.auth_protocol },
    { name: 'priv_password', label: 'Senha de criptografia', ...secret, show: (f) => v3(f) && f.auth_protocol && f.priv_protocol },
  ];
};

function Credentials({ rows, request, setRows, pushToast }) {
  const [form, setForm] = useState(null);
  const save = async (v) => setRows(await request(form.id ? `/credentials/${form.id}` : '/credentials', { method: form.id ? 'PUT' : 'POST', body: form.id ? { ...v, kind: form.kind } : v }));
  const remove = async (c) => {
    if (!window.confirm(`Remover a credencial ${c.name}?`)) return;
    try {
      setRows(await request(`/credentials/${c.id}`, { method: 'DELETE' }));
    } catch (e) {
      pushToast(e.message, 'error');
    }
  };
  return (
    <Panel title="Credenciais" hint="Só de leitura. Ficam cifradas no banco e nunca voltam para a tela." action={<button onClick={() => setForm({})} className={BTN.primary}><KeyRound className="w-3.5 h-3.5" /> Nova credencial</button>}>
      {rows.length === 0 && <p className={`text-xs ${MUTED}`}>Nenhuma credencial. Cadastre a primeira para ler ou procurar servidores.</p>}
      <ul className="divide-y divide-slate-100 dark:divide-slate-700/60 text-xs">
        {rows.map((c) => (
          <li key={c.id} className="py-2.5 first:pt-0 flex flex-wrap items-center justify-between gap-3">
            <span><b>{c.name}</b><span className={`block text-[11px] ${MUTED}`}>{CREDENTIAL[c.kind]}{c.version && ` v${c.version}`}{c.username && `, usuário ${c.username}`}</span></span>
            <span className="flex items-center gap-1"><span className={`mr-2 ${MUTED}`}>{c.used === 1 ? '1 fonte' : `${c.used} fontes`}</span><button onClick={() => setForm(c)} aria-label={`Editar ${c.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button><button onClick={() => remove(c)} aria-label={`Remover ${c.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button></span>
          </li>
        ))}
      </ul>
      <details className="mt-4 text-xs"><summary className={`cursor-pointer ${MUTED}`}>Como criar cada usuário só de leitura</summary><Facts rows={Object.entries(HOW).map(([k, v]) => [CREDENTIAL[k], v])} /></details>
      {form && <FormDialog title={form.id ? 'Editar credencial' : 'Nova credencial'} note="Use uma conta que só possa ler. A ferramenta não altera nada, e a conta garante isso." fields={credentialFields(!!form.id)} initial={form} onSave={save} onClose={() => setForm(null)} />}
    </Panel>
  );
}

function SourceForm({ initial, kinds, credentials, onSave, onClose }) {
  // The kind decides the port and the credentials, so it is chosen first.
  const [kind, setKind] = useState(initial.kind || '');
  if (!kind) {
    return (
      <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50" onKeyDown={(e) => e.key === 'Escape' && onClose()}>
        <div role="dialog" aria-modal="true" aria-label="Nova fonte" className={`${CARD} p-6 w-full max-w-xl max-h-[90vh] overflow-y-auto space-y-4 shadow-xl`}>
          <h3 className="text-base font-bold">De onde ler?</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">{Object.entries(kinds).map(([k, v], i) => <button key={k} autoFocus={i === 0} onClick={() => setKind(k)} className={`${BTN.ghost} justify-start`}>{v.label}</button>)}</div>
          <div className="flex justify-end"><button onClick={onClose} className={BTN.ghost}>Cancelar</button></div>
        </div>
      </div>
    );
  }
  const usable = credentials.filter((c) => c.kind === kinds[kind].credential);
  if (!usable.length) {
    return (
      <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
        <div role="dialog" aria-modal="true" aria-label="Falta a credencial" className={`${CARD} p-6 w-full max-w-md space-y-4 shadow-xl`}><h3 className="text-base font-bold">Falta a credencial</h3><p className="text-xs">Cadastre antes uma credencial do tipo {CREDENTIAL[kinds[kind].credential]}.</p><div className="flex justify-end"><button autoFocus onClick={onClose} className={BTN.primary}>Entendi</button></div></div>
      </div>
    );
  }
  const fields = [
    { name: 'name', label: 'Nome', required: true, maxLength: 120 },
    { name: 'host', label: 'IP ou nome', required: true, maxLength: 255, placeholder: '10.0.0.5' },
    { name: 'port', label: 'Porta', type: 'number', min: 1, max: 65535, required: true, value: kinds[kind].port },
    { name: 'credential_id', label: 'Credencial', type: 'select', number: true, required: true, value: usable[0].id, options: usable.map((c) => ({ value: c.id, label: c.name })) },
    ...(kind === 'snmp' ? [{ name: 'device', label: 'O que é', type: 'select', required: true, value: 'server', options: [{ value: 'server', label: 'Servidor' }, { value: 'ups', label: 'Nobreak' }, { value: 'storage', label: 'Storage' }] }] : []),
    { name: 'enabled', label: 'Ler automaticamente', type: 'checkbox', value: true },
  ];
  return <FormDialog title={`${initial.id ? 'Editar' : 'Nova fonte'}: ${kinds[kind].label}`} note={HOW[kinds[kind].credential]} fields={fields} initial={initial} saveLabel="Salvar e testar" onSave={(v) => onSave({ ...v, kind })} onClose={onClose} />;
}

function Sources({ data, credentials, isAdmin, request, onChange }) {
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState('');
  const run = async (s, path, method = 'POST') => {
    setBusy(s.id);
    try {
      onChange(await request(`/sources/${s.id}${path}`, { method }));
      setError('');
    } catch (e) {
      setError(e.message);
    }
    setBusy(null);
  };
  return (
    <Panel title="Fontes" hint="De onde os servidores são lidos. O mesmo servidor lido por duas fontes aparece uma vez só." action={isAdmin && <button onClick={() => setForm({})} className={BTN.primary}><Plus className="w-3.5 h-3.5" /> Nova fonte</button>}>
      <Failure>{error}</Failure>
      {data.sources.length === 0 && <p className={`text-xs ${MUTED}`}>Nenhuma fonte cadastrada.</p>}
      <ul className="divide-y divide-slate-100 dark:divide-slate-700/60">
        {data.sources.map((s) => (
          <li key={s.id} className="py-3 first:pt-0 flex flex-wrap items-start justify-between gap-3 text-xs">
            <div className="min-w-0 space-y-1">
              <p><b>{s.name}</b> <span className={MUTED}>{data.kinds[s.kind].label}, <span className="font-mono">{s.host}:{s.port}</span>{s.version && `, versão ${s.version}`}</span></p>
              <p className={s.fresh && !s.last_error ? TONE.good : s.enabled ? TONE.warn : MUTED}>{!s.enabled ? 'Leitura desligada' : s.demo ? 'Demonstração' : s.fresh ? 'Lendo' : 'Sem leitura'}, {s.last_ok_at ? `última em ${when(s.last_ok_at)}` : 'nunca lida'}{s.machines > 0 && `, ${s.machines === 1 ? '1 máquina' : `${s.machines} máquinas`}`}</p>
              <Failure>{s.last_error}</Failure>
              {s.paused && <p className={TONE.warn}>A leitura está parada para não bloquear a conta. Corrija a credencial ou clique em Ler agora.</p>}
              {s.read_only === false && <p className={TONE.warn}>Esta conta pode alterar o ambiente. Troque por uma só de leitura.</p>}
              {s.warnings.map((w) => <p key={w} className={TONE.warn}>{w}</p>)}
              {s.fingerprint && <p className={`flex items-start gap-1.5 ${MUTED}`}><ShieldCheck className="w-3.5 h-3.5 shrink-0" /><span className="font-mono text-[10px] break-all">SHA-256 {s.fingerprint}</span></p>}
            </div>
            {isAdmin && !s.demo && (
              <div className="flex flex-wrap items-center gap-1">
                {s.last_error?.startsWith('O certificado') && <button disabled={!!busy} onClick={() => window.confirm('Aceitar o novo certificado? A senha será enviada a este servidor.') && run(s, '/accept-certificate')} className={BTN.secondary}>Aceitar certificado</button>}
                {s.enabled && <button disabled={!!busy} onClick={() => run(s, '/collect')} className={BTN.ghost}><RefreshCw className={`w-3.5 h-3.5 ${busy === s.id ? 'animate-spin' : ''}`} />Ler agora</button>}
                <button onClick={() => setForm(s)} aria-label={`Editar ${s.name}`} className="p-1.5 text-slate-400 hover:text-emerald-600"><Pencil className="w-3.5 h-3.5" /></button>
                <button disabled={!!busy} onClick={() => window.confirm(`Remover ${s.name}, as máquinas lidas por ela e o histórico de uso? O que foi escrito sobre as máquinas só fica se outra fonte também as lê.`) && run(s, '', 'DELETE')} aria-label={`Remover ${s.name}`} className="p-1.5 text-slate-400 hover:text-rose-600"><Trash2 className="w-3.5 h-3.5" /></button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {form && <SourceForm initial={form} kinds={data.kinds} credentials={credentials} onClose={() => setForm(null)} onSave={async (v) => onChange(await request(form.id ? `/sources/${form.id}` : '/sources', { method: form.id ? 'PUT' : 'POST', body: v }))} />}
    </Panel>
  );
}

function Scan({ data, credentials, request, onChange, pushToast }) {
  const [scan, setScan] = useState(null);
  const [form, setForm] = useState({ targets: '', ids: [], max_refusals: 2 });
  const [chosen, setChosen] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const running = scan?.status === 'running';
  const load = () => request('/scans/last').then(setScan).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    if (!running) return undefined;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);
  const attempt = async (what) => {
    setBusy(true);
    try {
      await what();
      setError('');
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  const start = (e) => {
    e.preventDefault();
    attempt(async () => {
      setScan(await request('/scans', { method: 'POST', body: { targets: form.targets, credential_ids: form.ids, max_refusals: Number(form.max_refusals) } }));
      setChosen({});
    });
  };
  const hits = scan?.hits || [];
  const found = hits.filter((h) => h.status === 'found');
  const picked = found.filter((h) => chosen[h.id]?.on);
  const pick = (h, values) => setChosen((c) => ({ ...c, [h.id]: { on: false, name: h.name || h.host, device: h.device, ...c[h.id], ...values } }));
  const add = () => attempt(async () => {
    onChange(await request(`/scans/${scan.id}/add`, { method: 'POST', body: { items: picked.map((h) => ({ hit_id: h.id, name: chosen[h.id].name.trim() || h.host, device: chosen[h.id].device })) } }));
    setChosen({});
    await load();
    pushToast(picked.length === 1 ? '1 fonte adicionada. A leitura começa em alguns segundos.' : `${picked.length} fontes adicionadas. A leitura começa em alguns segundos.`, 'success');
  });
  return (
    <>
      <Panel title="Procurar servidores na rede" hint="Escolha a faixa e as credenciais. Nada entra na ferramenta antes de você confirmar.">
        <form onSubmit={start} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-4">
            <label className="text-xs font-semibold">Endereços<input required maxLength={500} value={form.targets} onChange={(e) => setForm({ ...form, targets: e.target.value })} placeholder="10.0.0.0/24, 10.0.1.10-10.0.1.40" className={`${INPUT} block w-full mt-1.5 font-normal`} /><span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>Até 1.024 por vez. Switches e firewalls cadastrados ficam de fora.</span></label>
            <label className="text-xs font-semibold">Parar uma conta após<input required type="number" min="1" max="10" value={form.max_refusals} onChange={(e) => setForm({ ...form, max_refusals: e.target.value })} className={`${INPUT} block w-full mt-1.5 font-normal`} /><span className={`block mt-1 text-[11px] font-normal ${MUTED}`}>recusas seguidas, para não bloqueá-la</span></label>
          </div>
          <fieldset>
            <legend className="text-xs font-semibold mb-2">Credenciais a testar</legend>
            {credentials.length === 0 && <p className={`text-xs ${MUTED}`}>Cadastre uma credencial em Fontes e credenciais.</p>}
            <div className="flex flex-wrap gap-x-6 gap-y-2">{credentials.map((c) => <label key={c.id} className="flex items-center gap-2 text-xs"><input type="checkbox" checked={form.ids.includes(c.id)} onChange={(e) => setForm({ ...form, ids: e.target.checked ? [...form.ids, c.id] : form.ids.filter((i) => i !== c.id) })} className="w-4 h-4 accent-emerald-600" /><span>{c.name} <span className={MUTED}>{CREDENTIAL[c.kind]}</span></span></label>)}</div>
          </fieldset>
          <p className={`flex items-start gap-1.5 text-xs ${TONE.warn}`}><TriangleAlert className="w-3.5 h-3.5 mt-px shrink-0" />As credenciais marcadas são enviadas a quem responder nessa faixa. Use só em redes que você administra: a varredura pode gerar alertas de segurança.</p>
          <button disabled={busy || running || !form.ids.length} className={BTN.primary}><Radar className="w-3.5 h-3.5" /> Procurar</button>
        </form>
        <div className="mt-3"><Failure>{error}</Failure></div>
      </Panel>
      {scan && (
        <Panel
          title={running ? 'Procurando…' : `Resultado: ${found.length} com acesso`} hint={`${scan.targets}, por ${scan.created_by} em ${when(scan.created_at)}`}
          action={running ? <button onClick={() => attempt(async () => setScan(await request(`/scans/${scan.id}/cancel`, { method: 'POST' })))} className={BTN.ghost}>Cancelar</button> : found.length > 0 && <button disabled={busy || !picked.length} onClick={add} className={BTN.primary}><Plus className="w-3.5 h-3.5" /> Adicionar {picked.length || ''}</button>}
        >
          {running && <div className="mb-4 text-xs" role="status"><Meter pct={(100 * scan.done) / (scan.total || 1)} text={`${scan.message || 'Começando'}, ${scan.done} de ${scan.total}`} /></div>}
          {scan.status === 'cancelled' && <p className={`mb-3 text-xs ${TONE.warn}`}>Cancelada antes do fim.</p>}
          {scan.status === 'failed' && <Failure>{scan.message}</Failure>}
          {hits.length === 0 ? !running && scan.status !== 'failed' && <p className={`text-xs ${MUTED}`}>Ninguém respondeu às credenciais escolhidas.</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] text-xs">
                <thead className={`text-[11px] ${MUTED}`}><tr className="border-b border-slate-200 dark:border-slate-700 text-left"><th className="pb-2 pr-3">{found.length > 0 && <input type="checkbox" aria-label="Marcar todos" checked={picked.length === found.length} onChange={(e) => found.forEach((h) => pick(h, { on: e.target.checked }))} className="w-4 h-4 accent-emerald-600" />}</th>{['Endereço', 'Nome na ferramenta', 'Sistema', 'Acesso', 'Credencial', 'Resultado'].map((c) => <th key={c} className="pb-2 pr-3 font-medium">{c}</th>)}</tr></thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                  {hits.map((h) => {
                    const ok = h.status === 'found';
                    return (
                      <tr key={h.id}>
                        <td className="py-2.5 pr-3">{ok && <input type="checkbox" aria-label={`Adicionar ${h.host}`} checked={!!chosen[h.id]?.on} onChange={(e) => pick(h, { on: e.target.checked })} className="w-4 h-4 accent-emerald-600" />}</td>
                        <td className="py-2.5 pr-3 font-mono">{h.host}</td>
                        <td className="py-2.5 pr-3">{ok ? <input aria-label={`Nome de ${h.host}`} maxLength={120} value={chosen[h.id]?.name ?? h.name ?? h.host} onChange={(e) => pick(h, { name: e.target.value })} className={`${INPUT} w-44 !py-1.5`} /> : h.name || '–'}</td>
                        <td className="py-2.5 pr-3">{h.os || h.model || '–'}{h.os && h.model && <span className={`block text-[11px] ${MUTED}`}>{h.model}</span>}</td>
                        <td className="py-2.5 pr-3">{ok && h.kind === 'snmp' ? <select aria-label={`O que é ${h.host}`} value={chosen[h.id]?.device ?? h.device} onChange={(e) => pick(h, { device: e.target.value })} className={`${INPUT} !py-1.5`}><option value="server">Servidor por SNMP</option><option value="ups">Nobreak por SNMP</option><option value="storage">Storage por SNMP</option></select> : data.kinds[h.kind].label}</td>
                        <td className="py-2.5 pr-3">{h.credential || '–'}</td>
                        <td className="py-2.5"><span className={`font-semibold ${TONE[HIT[h.status][0]]}`}>{HIT[h.status][1]}</span>{h.detail && <span className={`block text-[11px] ${MUTED}`}>{h.detail}</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}
    </>
  );
}

export default function ServersView({ authFetch, isAdmin, pushToast }) {
  const request = caller(authFetch, '/servers');
  const [tab, setTab] = useState('machines');
  const [data, setData] = useState(null);
  const [credentials, setCredentials] = useState([]);
  const [settings, setSettings] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    const load = () => request('').then((d) => { setData(d); setError(''); }).catch((e) => setError(e.message));
    load();
    if (isAdmin) request('/credentials').then(setCredentials).catch((e) => setError(e.message));
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAdmin]);
  // The number of sources of each credential changes with the sources.
  const change = (d) => { setData(d); if (isAdmin) request('/credentials').then(setCredentials).catch(() => {}); };
  const failing = data?.sources.filter((s) => s.enabled && s.last_error) || [];
  const tabs = [{ value: 'machines', label: 'Servidores e VMs' }, { value: 'storages', label: 'Armazenamento' }, { value: 'sources', label: isAdmin ? 'Fontes e credenciais' : 'Fontes' }, ...(isAdmin ? [{ value: 'scan', label: 'Varredura' }] : [])];
  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={HardDrive} title="Servidores e VMs" subtitle="O que existe no datacenter, quanto usa, o que roda em cada um e quem responde por ele">
        {isAdmin && data && <button onClick={() => setSettings(true)} className={BTN.ghost}>Limites</button>}
      </PageHeader>
      <div className="max-w-full overflow-x-auto"><Segmented options={tabs} value={tab} onChange={setTab} /></div>
      <Failure>{error}</Failure>
      {!data && !error && <div className={`${CARD} h-72 animate-pulse`} />}
      {data && tab !== 'sources' && failing.map((s) => <Failure key={s.id}>{s.name}: {s.last_error}</Failure>)}
      {data && tab === 'machines' && (data.sources.length ? <Machines data={data} isAdmin={isAdmin} request={request} onChange={change} pushToast={pushToast} /> : (
        <div className={`${CARD} p-5 text-sm`}>
          <p className="font-semibold">Nenhum servidor ainda.</p>
          <p className={`mt-1 text-xs ${MUTED}`}>{isAdmin ? 'Cadastre uma credencial só de leitura e depois aponte um vCenter, um Proxmox ou um servidor. A varredura procura os que faltam.' : 'Peça ao administrador para cadastrar.'}</p>
          {isAdmin && <button onClick={() => setTab('sources')} className={`${BTN.primary} mt-4`}>Começar</button>}
        </div>
      ))}
      {data && tab === 'storages' && <Storages data={data} />}
      {data && tab === 'sources' && <><Sources data={data} credentials={credentials} isAdmin={isAdmin} request={request} onChange={change} />{isAdmin && <Credentials rows={credentials} request={request} setRows={setCredentials} pushToast={pushToast} />}</>}
      {data && tab === 'scan' && isAdmin && <Scan data={data} credentials={credentials} request={request} onChange={change} pushToast={pushToast} />}
      {settings && <FormDialog title="Limites e avisos" fields={LIMITS.map(([name, label, min, max, hint]) => ({ name, label, min, max, hint, type: 'number', required: true }))} initial={data.settings} onClose={() => setSettings(false)} onSave={async (v) => setData(await request('/settings', { method: 'PUT', body: v }))} />}
    </div>
  );
}
