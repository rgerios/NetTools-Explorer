import React, { useEffect, useState } from 'react';
import { Check, Crown, X } from 'lucide-react';
import { formatNumber } from './charts';
import { CARD, Panel } from './ui';

const MUTED = 'text-slate-500 dark:text-slate-400';
const HEAD = 'pb-2 pr-3 font-medium';
const INPUT = 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs';
const STATE = { blocking: 'bloqueada', learning: 'aprendendo', listening: 'escutando', broken: 'inconsistente' };
const ROLE = { alternate: 'reserva', backup: 'loop no próprio switch', designated: 'designada', root: 'para o root' };
const when = (v) => (v ? new Date(`${v}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '–');
const treeName = (vlan) => (vlan ? `VLAN ${vlan}` : 'Todas as VLANs');

function Tree({ tree }) {
  return (
    <div className="overflow-x-auto -mx-5 px-5">
      <table className="w-full min-w-[900px] text-left text-xs tabular-nums">
        <thead className={`text-[11px] ${MUTED}`}>
          <tr className="border-b border-slate-200 dark:border-slate-700">
            <th className={HEAD}>Switch</th>
            <th className={`${HEAD} text-right`}>Prioridade</th>
            <th className={HEAD}>Root que ele segue</th>
            <th className={HEAD}>Porta para o root</th>
            <th className={HEAD}>Portas sem encaminhar</th>
            <th className={`${HEAD} text-right`}>Mudanças por hora</th>
            <th className={HEAD}>Última mudança</th>
            <th className={HEAD}>Modo</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
          {tree.switches.map((s) => (
            <tr key={s.id}>
              <td className="py-2.5 pr-3">
                <span className="font-semibold text-slate-900 dark:text-slate-50">{s.name}</span>
                {s.is_root && (
                  <span className="ml-2 inline-flex items-center gap-1 text-[11px] font-semibold text-amber-700 dark:text-amber-400">
                    <Crown className="w-3 h-3" /> Root
                  </span>
                )}
                <span className={`block text-[11px] ${MUTED}`}>{s.address || 'endereço não informado'}</span>
              </td>
              <td className="py-2.5 pr-3 text-right">
                {s.priority ?? '–'}
                {s.default_priority && <span className={`block text-[11px] ${MUTED}`}>padrão</span>}
              </td>
              <td className="py-2.5 pr-3">{s.is_root ? 'Ele mesmo' : s.root || '–'}</td>
              <td className="py-2.5 pr-3">{s.root_port || '–'}</td>
              <td className="py-2.5 pr-3">
                {s.blocked.length ? s.blocked.slice(0, 4).map((p) => <span key={p.name} className="block">{p.name}: {STATE[p.state] || p.state}{ROLE[p.role] ? `, ${ROLE[p.role]}` : ''}</span>) : <span className={MUTED}>Nenhuma de {s.ports}</span>}
                {s.blocked.length > 4 && <span className={MUTED}>e mais {s.blocked.length - 4}</span>}
              </td>
              <td className="py-2.5 pr-3 text-right">{s.changes_per_hour == null ? '–' : formatNumber(s.changes_per_hour)}</td>
              <td className="py-2.5 pr-3 whitespace-nowrap">{when(s.last_change_at)}</td>
              <td className="py-2.5 pr-3">{s.mode || '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Missing({ ports, total }) {
  if (!ports.length) return <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400"><Check className="w-3.5 h-3.5" /> Todas</span>;
  return (
    <details>
      <summary className="cursor-pointer font-semibold">{ports.length} de {total} sem</summary>
      <span className={`block mt-1 max-w-xs ${MUTED}`}>{ports.join(', ')}</span>
    </details>
  );
}

const Yes = ({ on }) => (on ? <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400"><Check className="w-3.5 h-3.5" /> Sim</span> : <span className="inline-flex items-center gap-1 text-amber-700 dark:text-amber-400"><X className="w-3.5 h-3.5" /> Não</span>);

export default function Stp({ request, days }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [vlan, setVlan] = useState(null);
  useEffect(() => {
    let alive = true;
    request(`/stp?days=${days}`).then((d) => alive && setData(d)).catch((e) => alive && setError(e.message));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days]);
  if (error) return <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{error}</p>;
  if (!data) return <div className={`${CARD} h-56 animate-pulse`} />;
  const tree = data.trees.find((t) => t.vlan_id === vlan) || data.trees[0];
  return (
    <div className="space-y-5">
      <Panel
        title="Árvores"
        hint="Quem é o root, por onde cada switch chega até ele e o que está bloqueado. Porta reserva bloqueada é o esperado quando há redundância."
        action={
          data.trees.length > 1 && (
            <select aria-label="Árvore" value={tree.vlan_id} onChange={(e) => setVlan(Number(e.target.value))} className={`${INPUT} font-semibold`}>
              {data.trees.map((t) => <option key={t.vlan_id} value={t.vlan_id}>{treeName(t.vlan_id)}, root: {t.roots.join(' / ') || 'não informado'}</option>)}
            </select>
          )
        }
      >
        {tree ? <Tree tree={tree} /> : <p className={`text-xs ${MUTED}`}>Nenhum spanning-tree lido ainda. Faça uma coleta em Switches.</p>}
        {data.unread.length > 0 && (
          <p className={`mt-4 text-[11px] ${MUTED}`}>Sem leitura: {data.unread.join(', ')}. O protocolo pode estar desligado, o fabricante pode não ter suporte ou falta uma coleta. Veja os Logs da aplicação.</p>
        )}
      </Panel>

      <Panel title="Proteção contra loops" hint="Lida da última configuração salva de switches Cisco IOS, Dell OS6 e Dell OS10. “Sem” significa que o comando não aparece na configuração.">
        {data.protection.length === 0 ? (
          <p className={`text-xs ${MUTED}`}>Nenhuma configuração salva desses fabricantes ainda.</p>
        ) : (
          <div className="overflow-x-auto -mx-5 px-5">
            <table className="w-full min-w-[820px] text-left text-xs tabular-nums">
              <thead className={`text-[11px] ${MUTED}`}>
                <tr className="border-b border-slate-200 dark:border-slate-700">
                  <th className={HEAD}>Switch</th>
                  <th className={HEAD}>BPDU Guard nas portas de acesso</th>
                  <th className={HEAD}>PortFast nas portas de acesso</th>
                  <th className={HEAD}>BPDU Filter</th>
                  <th className={HEAD}>Storm control</th>
                  <th className={HEAD}>DHCP snooping</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                {data.protection.map((p) => (
                  <tr key={p.id} className="align-top">
                    <td className="py-2.5 pr-3">
                      <span className="font-semibold text-slate-900 dark:text-slate-50">{p.name}</span>
                      <span className={`block text-[11px] ${MUTED}`}>Configuração de {new Date(`${p.date}T12:00:00`).toLocaleDateString('pt-BR')}</span>
                      {p.stp_off && <span className="block text-[11px] font-semibold text-rose-600 dark:text-rose-400">Spanning-tree desligado</span>}
                    </td>
                    <td className="py-2.5 pr-3">{p.access_ports ? <Missing ports={p.no_guard} total={p.access_ports} /> : '–'}</td>
                    <td className="py-2.5 pr-3">{p.access_ports ? <Missing ports={p.no_edge} total={p.access_ports} /> : '–'}</td>
                    <td className="py-2.5 pr-3">{p.filter.length ? <span className="font-semibold text-amber-700 dark:text-amber-400">{p.filter.join(', ')}</span> : 'Não usa'}</td>
                    <td className="py-2.5 pr-3"><Yes on={p.storm_control} /></td>
                    <td className="py-2.5 pr-3"><Yes on={p.dhcp_snooping} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <Panel title="Trocas de root" hint="Percebidas entre uma coleta e a seguinte">
          <ul className="space-y-2.5 text-xs">
            {data.root_changes.map((c, i) => (
              <li key={i}>
                <span className="font-semibold">{c.switch_name}, {treeName(c.vlan_id)}</span> <span className={MUTED}>{when(c.seen_at)}</span>
                <span className="block text-slate-600 dark:text-slate-300">De {c.old_root} para {c.new_root}</span>
              </li>
            ))}
            {!data.root_changes.length && <li className={MUTED}>Nenhuma troca no período.</li>}
          </ul>
        </Panel>
        <Panel title="Avisos no syslog" hint="Mudança de topologia, BPDU Guard e MAC oscilando">
          <ul className="space-y-2.5 text-xs max-h-72 overflow-y-auto">
            {data.events.map((e) => (
              <li key={e.id}>
                <span className="font-semibold">{e.switch_name}</span> <span className={MUTED}>{when(e.received_at)}</span>
                <span className="block text-slate-600 dark:text-slate-300 break-words">{e.message}</span>
              </li>
            ))}
            {!data.events.length && <li className={MUTED}>Nenhum aviso no período.</li>}
          </ul>
        </Panel>
      </div>
    </div>
  );
}
