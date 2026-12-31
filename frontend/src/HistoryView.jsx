import React, { useEffect, useState } from 'react';
import { History } from 'lucide-react';
import { Failure, INPUT, MUTED, caller, when } from './forms';
import { BTN, PageHeader, Panel } from './ui';

const KINDS = {
  switch: 'Switch', site: 'Localidade', network: 'Rede', range: 'Faixa de IP', address: 'Endereço IP', rack: 'Rack', asset: 'Equipamento', circuit: 'Circuito', contact: 'Contato', firewall: 'Firewall',
  wifi: 'Controlador Wi-Fi', target: 'Destino de ping', policy: 'Regra de política', 'app-rule': 'Aplicação', exception: 'Exceção de segurança', calendar: 'Calendário', user: 'Usuário', channel: 'Canal de aviso',
  silence: 'Silêncio', settings: 'Configuração', 'ai-key': 'Chave de IA', server: 'Servidor', 'server-source': 'Fonte de servidores', credential: 'Credencial', note: 'Anotação',
};
const ACTION = { create: 'cadastrou', update: 'alterou', delete: 'removeu', note: 'anotou' };
const FIELD = {
  name: 'nome', cidr: 'rede', vlan: 'VLAN', site_id: 'localidade', status: 'situação', description: 'descrição', critical: 'crítica', ip: 'IP', ip_address: 'IP', mac: 'MAC', owner: 'responsável', kind: 'tipo', start_ip: 'primeiro IP', end_ip: 'último IP',
  rack_id: 'rack', position: 'posição', u_height: 'altura (U)', face: 'lado', serial: 'número de série', asset_tag: 'patrimônio', manufacturer: 'fabricante', model: 'modelo', purchase_date: 'compra', warranty_until: 'garantia até',
  support_until: 'suporte até', supplier: 'fornecedor', notes: 'observações', room: 'sala', provider: 'operadora', cid: 'número do circuito', down_mbps: 'download (Mbps)', up_mbps: 'upload (Mbps)', monthly_cost: 'valor mensal', contract_until: 'contrato até',
  public_ips: 'IPs públicos', support: 'suporte', interface_id: 'interface', ping_target_id: 'destino de ping', role: 'função', company: 'empresa', phone: 'telefone', email: 'e-mail', circuit_id: 'circuito', username: 'usuário', password: 'senha', password_hash: 'senha',
  enable_secret: 'senha de enable', vendor: 'fabricante', protocol: 'protocolo', port: 'porta', address: 'endereço', enabled: 'ligado', color: 'cor', host: 'servidor', secret: 'dados de envio', api_key: 'chave', snmp_version: 'versão do SNMP', snmp_community: 'community SNMP',
  snmp_auth_password: 'senha SNMP', snmp_priv_password: 'senha de criptografia SNMP', switch_id: 'switch', expiry_days: 'aviso antes de vencer (dias)', history_days: 'histórico (dias)', active_days: 'em uso (dias)', warning_pct: 'aviso (%)', critical_pct: 'crítico (%)',
  application: 'aplicação', sectors: 'setores', environment: 'ambiente', criticality: 'criticidade', credential_id: 'credencial', device: 'o que é', options: 'opções', fingerprint: 'certificado ou chave', machine_id: 'servidor',
};
const VALUE = {
  active: 'em uso', reserved: 'reservado', deprecated: 'desativado', container: 'agrupa outras', stock: 'em estoque', maintenance: 'em manutenção', retired: 'baixado', planned: 'planejado', cancelled: 'cancelado', both: 'frente e trás', front: 'frente', rear: 'trás',
  admin: 'administrador', analyst: 'analista', dhcp: 'DHCP', firewall: 'firewall', ap: 'access point', router: 'roteador', server: 'servidor', ups: 'nobreak', pdu: 'régua de energia', 'patch-panel': 'patch panel', dio: 'DIO', other: 'outro',
  internet: 'internet', mpls: 'MPLS', l2: 'ponto a ponto', mobile: 'rede móvel', production: 'produção', staging: 'homologação', development: 'desenvolvimento', high: 'alta', medium: 'média', low: 'baixa', linux: 'Linux', proxmox: 'Proxmox', vcenter: 'vCenter', esxi: 'ESXi', redfish: 'iDRAC, iLO ou outra placa', snmp: 'SNMP', ssh: 'SSH', vmware: 'VMware', storage: 'storage', windows: 'Windows',
};
const show = (field, v) => {
  if (v === null || v === undefined) return 'vazio';
  if (typeof v === 'boolean') return v ? 'sim' : 'não';
  if (/^\d{4}-\d\d-\d\d$/.test(v)) return v.split('-').reverse().join('/');
  return ['status', 'face', 'role', 'kind', 'environment', 'criticality', 'device'].includes(field) && VALUE[v] ? VALUE[v] : String(v);
};

function Change({ field, pair: [before, after], action }) {
  const name = FIELD[field] || field.replaceAll('_', ' ');
  if (before === '•••' || after === '•••') return <li>{name}: {after === null ? 'removido' : before === null ? 'informado' : 'alterado'}</li>;
  if (action === 'create') return <li>{name}: <b className="font-semibold">{show(field, after)}</b></li>;
  if (action === 'delete') return <li>{name}: {show(field, before)}</li>;
  return <li>{name}: <span className={`line-through ${MUTED}`}>{show(field, before)}</span> <span aria-label="para">→</span> <b className="font-semibold">{show(field, after)}</b></li>;
}

export function HistoryList({ authFetch, query, version, empty, named = false }) {
  const request = caller(authFetch, '/history');
  const [rows, setRows] = useState(null);
  const [more, setMore] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    const timer = setTimeout(() => {
      request(`?${query}`).then((d) => alive && (setRows(d.rows), setMore(d.more), setError(''))).catch((e) => alive && setError(e.message));
    }, 200);
    return () => { alive = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, version]);
  const next = async () => {
    try {
      const d = await request(`?${query}&before_id=${rows[rows.length - 1].id}`);
      setRows([...rows, ...d.rows]);
      setMore(d.more);
    } catch (e) {
      setError(e.message);
    }
  };
  if (error && !rows) return <Failure>{error}</Failure>;
  if (!rows) return <p className={`text-xs ${MUTED}`}>Carregando…</p>;
  if (!rows.length) return <p className={`text-xs ${MUTED}`}>{empty}</p>;
  return (
    <>
      <ol className="divide-y divide-slate-100 dark:divide-slate-700/50 text-xs">
        {rows.map((r) => {
          const changes = Object.entries(r.changes || {});
          return (
            <li key={r.id} className="py-3 flex flex-col sm:flex-row gap-x-5 gap-y-1">
              <span className={`sm:w-32 shrink-0 tabular-nums ${MUTED}`}>{when(r.at)}</span>
              <div className="min-w-0">
                <p>{r.username ? <><b>{r.username}</b> {ACTION[r.action]}</> : <><b>A aplicação</b> percebeu uma mudança em</>}{named && r.label && <> {r.action === 'note' && 'em '}{r.kind !== 'note' && <span className={MUTED}>{KINDS[r.kind] || r.kind}</span>} <b>{r.label}</b></>}</p>
                {r.note && <p className="mt-1 whitespace-pre-line">{r.note}</p>}
                {changes.length > 0 && <ul className="mt-1 space-y-0.5 text-[11px] break-words">{changes.map(([f, pair]) => <Change key={f} field={f} pair={pair} action={r.action} />)}</ul>}
              </div>
            </li>
          );
        })}
      </ol>
      <Failure>{error}</Failure>
      {more && <button onClick={next} className={`${BTN.ghost} mt-3`}>Mostrar mais</button>}
    </>
  );
}

export default function HistoryView({ authFetch, isAdmin }) {
  const [q, setQ] = useState('');
  const [kind, setKind] = useState('');
  const [action, setAction] = useState('');
  const query = new URLSearchParams(Object.entries({ q: q.trim(), kind, action }).filter(([, v]) => v)).toString();
  const kinds = Object.entries(KINDS).filter(([k]) => isAdmin || !['user', 'channel', 'ai-key', 'credential'].includes(k));
  return (
    <div className="space-y-5 animate-view">
      <PageHeader icon={History} title="Histórico de mudanças" subtitle="Quem mudou o quê na aplicação, e o que foi anotado sobre a rede" />
      <Panel
        title="Mudanças" hint="Senhas, telefones e e-mails aparecem só como alterados, sem o valor. A configuração dos switches tem histórico próprio, em Switches."
        action={
          <div className="flex flex-wrap gap-2">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Pessoa, nome ou anotação" aria-label="Buscar no histórico" className={`${INPUT} w-52`} />
            <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Assunto" className={INPUT}><option value="">Todos os assuntos</option>{kinds.map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select>
            <select value={action} onChange={(e) => setAction(e.target.value)} aria-label="Ação" className={INPUT}><option value="">Todas as ações</option><option value="create">Cadastros</option><option value="update">Alterações</option><option value="delete">Remoções</option><option value="note">Anotações</option></select>
          </div>
        }
      >
        <HistoryList authFetch={authFetch} query={query} named empty={query ? 'Nada neste filtro.' : 'Nenhuma mudança ainda. O registro começa a partir desta versão.'} />
      </Panel>
    </div>
  );
}
