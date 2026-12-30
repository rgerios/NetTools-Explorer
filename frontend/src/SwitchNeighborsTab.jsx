import { useEffect, useRef, useState } from 'react';
import { HelpCircle, Monitor, Network, Phone, RefreshCw, Search, Wifi } from 'lucide-react';
import { BTN } from './ui';

const KIND = {
  switch: { label: 'Switch / roteador', icon: Network, tone: 'text-cyan-700 dark:text-cyan-300' },
  phone: { label: 'Telefone', icon: Phone, tone: 'text-violet-700 dark:text-violet-300' },
  ap: { label: 'Access point', icon: Wifi, tone: 'text-amber-700 dark:text-amber-300' },
  host: { label: 'Computador / servidor', icon: Monitor, tone: 'text-emerald-700 dark:text-emerald-300' },
  other: { label: 'Tipo não informado', icon: HelpCircle, tone: 'text-slate-500 dark:text-slate-400' },
};
const HEAD = 'py-2 pr-4 font-semibold';
const when = (t) => new Date(`${t}Z`).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
const has = (text, ...values) => values.some((v) => v && String(v).toLowerCase().includes(text));

function PortCell({ row, onOpenPort }) {
  return (
    <td className="py-2.5 pr-4 align-top">
      {row.port_id ? (
        <button type="button" onClick={() => onOpenPort(row.port_id)} className="font-mono font-semibold text-slate-900 dark:text-slate-50 hover:underline">{row.local_port}</button>
      ) : (
        <span className="font-mono font-semibold">{row.local_port}</span>
      )}
      {row.port_description && <span className="block text-slate-500 dark:text-slate-400">{row.port_description}</span>}
    </td>
  );
}

/** Who is plugged into each port: LLDP/CDP and, without them, the MAC table. */
export default function SwitchNeighborsTab({ sw, authFetch, isAdmin, onOpenPort, onOpenSwitch }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState('');
  const alive = useRef(true);

  const load = async (path = '', options) => {
    const res = await authFetch(`/api/switches/${sw.id}/neighbors${path}`, options);
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || 'Não foi possível concluir. Tente novamente.');
    if (alive.current) setData(body);
    return body;
  };
  const ask = async () => {
    setBusy(true);
    setError('');
    try {
      await load('/refresh', { method: 'POST' });
    } catch (e) {
      if (alive.current) setError(e.message);
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  useEffect(() => {
    alive.current = true;
    load().then((d) => !d.read_at && isAdmin && alive.current && ask()).catch((e) => alive.current && setError(e.message));
    return () => {
      alive.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sw.last_collected_at]);

  const text = filter.trim().toLowerCase();
  const found = (data?.neighbors || []).filter((n) => has(text, n.local_port, n.port_description, n.remote_device, n.remote_port, n.remote_ip, n.chassis_id, n.description, KIND[n.kind]?.label) || !text);
  const others = (data?.others || []).filter((o) => !text || has(text, o.local_port, o.port_description, ...o.devices.flatMap((d) => [d.hostname, d.ip_address, d.mac_address])));

  return (
    <div className="space-y-5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-slate-500 dark:text-slate-400" aria-live="polite">
          {busy ? 'Perguntando ao switch quem está nas portas…' : data?.read_at ? `Lido do switch em ${when(data.read_at)}` : 'Ainda não lido deste switch'}
        </p>
        <div className="flex flex-wrap gap-2">
          <label className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Porta, nome, IP ou MAC" aria-label="Filtrar vizinhos" className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 w-52 py-1.5 pl-8 pr-3" />
          </label>
          {isAdmin && (
            <button type="button" onClick={ask} disabled={busy} className={BTN.ghost}>
              <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} /> Buscar agora
            </button>
          )}
        </div>
      </div>
      {error && <p role="alert" className="rounded-xl bg-rose-50 dark:bg-rose-500/10 p-3 text-rose-700 dark:text-rose-300">{error}</p>}

      <section className="space-y-2">
        <h4 className="font-semibold text-sm text-slate-900 dark:text-slate-50">Vizinhos LLDP / CDP ({data?.neighbors.length ?? '…'})</h4>
        {found.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[620px] text-left">
              <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
                <tr>
                  <th className={HEAD}>Porta</th>
                  <th className={HEAD}>Quem está ligado</th>
                  <th className={HEAD}>Porta do vizinho</th>
                  <th className={HEAD}>IP / MAC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/40">
                {found.map((n) => {
                  const kind = KIND[n.kind] || KIND.other;
                  return (
                    <tr key={n.id}>
                      <PortCell row={n} onOpenPort={onOpenPort} />
                      <td className="py-2.5 pr-4 align-top">
                        <span className="flex items-start gap-2">
                          <kind.icon className={`w-4 h-4 shrink-0 ${kind.tone}`} />
                          <span className="min-w-0">
                            {n.switch_id ? (
                              <button type="button" onClick={() => onOpenSwitch(n.switch_id)} title="Abrir este switch" className="font-semibold text-emerald-700 dark:text-emerald-300 hover:underline text-left">{n.remote_device}</button>
                            ) : (
                              <span className="font-semibold text-slate-900 dark:text-slate-50">{n.remote_device}</span>
                            )}
                            <span className="block text-slate-500 dark:text-slate-400">{kind.label}, {n.protocol}</span>
                            {n.description && <span className="block max-w-[260px] truncate text-slate-500 dark:text-slate-400" title={n.description}>{n.description}</span>}
                          </span>
                        </span>
                      </td>
                      <td className="py-2.5 pr-4 align-top font-mono">
                        {n.remote_port || '-'}
                        {n.remote_port_description && n.remote_port_description !== n.remote_port && <span className="block font-sans text-slate-500 dark:text-slate-400">{n.remote_port_description}</span>}
                      </td>
                      <td className="py-2.5 align-top font-mono">
                        {n.remote_ip || '-'}
                        {n.chassis_id && <span className="block text-slate-500 dark:text-slate-400">{n.chassis_id}</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          data && !busy && (
            <p className="rounded-xl bg-slate-50 dark:bg-slate-700/30 p-4 text-slate-600 dark:text-slate-300">
              {text ? 'Nenhum vizinho com esse filtro.' : data.read_at ? 'O switch não informou nenhum vizinho. O LLDP precisa estar ligado nele e no equipamento da outra ponta. A resposta fica em Logs da aplicação.' : isAdmin ? 'Use Buscar agora para perguntar ao switch.' : 'Os vizinhos aparecem depois da próxima coleta.'}
            </p>
          )
        )}
      </section>

      {others.length > 0 && (
        <section className="space-y-2">
          <h4 className="font-semibold text-sm text-slate-900 dark:text-slate-50">Portas sem LLDP, pela tabela MAC ({others.length})</h4>
          <p className="text-slate-500 dark:text-slate-400">O equipamento não se anunciou. O IP aparece quando o SNMP do switch que roteia está ligado. Muitos MACs em uma porta indicam outro switch ou AP atrás dela.</p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] text-left">
              <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
                <tr>
                  <th className={HEAD}>Porta</th>
                  <th className={HEAD}>MACs</th>
                  <th className={HEAD}>Equipamentos</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/40">
                {others.map((o) => (
                  <tr key={o.local_port}>
                    <PortCell row={o} onOpenPort={onOpenPort} />
                    <td className="py-2.5 pr-4 align-top tabular-nums">{o.count}</td>
                    <td className="py-2.5 align-top">
                      {o.devices.map((d) => (
                        <span key={d.mac_address} className="block">
                          {d.hostname && <span className="font-semibold text-slate-900 dark:text-slate-50">{d.hostname} </span>}
                          <span className="font-mono">{[d.ip_address, d.mac_address].filter(Boolean).join(', ')}</span>
                          {d.vlan_id != null && <span className="text-slate-500 dark:text-slate-400"> VLAN {d.vlan_id}</span>}
                        </span>
                      ))}
                      {o.count > o.devices.length && <span className="text-slate-500 dark:text-slate-400">e mais {o.count - o.devices.length}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
