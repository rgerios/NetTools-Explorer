import { useState } from 'react';
import { Cable, Wifi, Zap } from 'lucide-react';

/** The member of the stack in the name: Gi2/0/1 and 2/g1 are of switch 2.
 *  Null when the name has none (Gi0/1, g1, Po1). */
function memberOf(name) {
  const m = name.match(/^[a-z-]*\s*(\d+)\/\d+\/\d+/i) || name.match(/^(\d+)\/[a-z]+\d+/i);
  return m ? Number(m[1]) : null;
}

const isChannel = (name) => /^(po|ch|port-channel)\s*\d/i.test(name);

/** Who announced itself on the port. */
const neighborOf = (p) => (p.uplink_remote_device ? `${p.uplink_remote_device} (${p.uplink_remote_port})` : p.connected_device_name);

/** As switches abbreviate, so that the name fits. */
const shortName = (name) =>
  name
    .replace(/^port-channel\s*/i, 'Po')
    .replace(/^(twentyfivegig|fortygig|hundredgig|tengig|gigabit|fast)\w*?(?=\d)/i, (x) => x[0].toUpperCase() + x[1].toLowerCase())
    .replace(/^ethernet\s*/i, 'Eth');

function groupPorts(ports) {
  const members = new Map();
  for (const p of ports) {
    const id = memberOf(p.name) ?? (isChannel(p.name) ? 'channel' : 'other');
    members.set(id, [...(members.get(id) || []), p]);
  }
  const numbers = [...members.keys()].filter((x) => typeof x === 'number').sort((a, b) => a - b);
  const group = (id, label, list) => ({ id, label, ports: list, up: list.filter((p) => p.status === 'up').length });
  return {
    stack: numbers.length > 1,
    groups: [
      ...numbers.map((n) => group(n, `Switch ${n}`, members.get(n))),
      ...(members.has('channel') ? [group('channel', 'Port-channels', members.get('channel'))] : []),
      ...(members.has('other') ? [group('other', 'Outras', members.get('other'))] : []),
      group('all', 'Todos', ports),
    ],
  };
}

/** Front panel and table of ports, one switch of the stack at a time. */
export default function SwitchPortsTab({ sw, onOpenPort }) {
  const [picked, setPicked] = useState(null);
  const { stack, groups } = groupPorts(sw.ports || []);
  // Some models list the ports of members that are not there: open on one in use.
  const chosen = !stack ? groups.at(-1) : groups.find((x) => x.id === picked) || groups.find((x) => x.up) || groups[0];
  const current = chosen.id;
  const shown = chosen.ports;

  return (
    <div className="space-y-4">
      {/* Hardware Model & Visual Front-Panel LEDs */}
      <div className="bg-slate-900 text-slate-50 rounded-2xl p-4 space-y-3 shadow-inner">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-[11px] uppercase tracking-wider text-emerald-300 font-semibold">
              Painel Frontal • {sw.model || sw.vendor}
            </div>
            <div className="text-xs text-slate-300">
              Verde: Conectada • Ciano: Uplink • Vermelho: err-disabled • Cinza: Desconectada
            </div>
          </div>
          {sw.image_url && (
            <img
              src={sw.image_url}
              alt={sw.model || sw.name}
              className="h-12 rounded-lg border border-slate-700 object-contain bg-white/90 px-2"
            />
          )}
        </div>
        {stack && (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Switch da pilha">
            {groups.map((x) => (
              <button
                key={x.id}
                type="button"
                aria-pressed={x.id === current}
                onClick={() => setPicked(x.id)}
                className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
                  x.id === current
                    ? 'bg-emerald-600 border-emerald-500 text-white'
                    : `border-slate-700 bg-slate-800/80 hover:border-emerald-500 ${x.up ? 'text-slate-200' : 'text-slate-400'}`
                }`}
              >
                {x.label} <span className="font-mono text-[10px] opacity-80">{x.up}/{x.ports.length}</span>
              </button>
            ))}
          </div>
        )}
        <div className="grid grid-cols-[repeat(auto-fill,minmax(4.75rem,1fr))] gap-1.5 pt-1">
          {shown.map((p) => (
            <button
              type="button"
              key={p.id}
              onClick={() => onOpenPort(p)}
              title={`${p.name} | ${p.status.toUpperCase()} | ${p.description || 'Sem descrição'}${p.poe?.watts ? ` | PoE ${p.poe.watts}W` : ''}${p.is_uplink ? ' | UPLINK' : ''}${neighborOf(p) ? ` | ${neighborOf(p)}` : ''}`}
              className={`h-8 rounded-md border flex flex-col items-center justify-center text-[10px] font-mono transition transform hover:scale-105 cursor-pointer ${
                p.status === 'err-disabled'
                  ? 'bg-rose-500/35 border-rose-400 text-rose-100'
                  : p.is_uplink && p.status === 'up'
                  ? 'bg-cyan-500/30 border-cyan-400 text-cyan-200'
                  : p.status === 'up'
                  ? 'bg-emerald-500/30 border-emerald-400 text-emerald-200'
                  : 'bg-slate-800/80 border-slate-700 text-slate-400'
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full mb-0.5 ${p.status === 'err-disabled' ? 'bg-rose-400' : p.status !== 'up' ? 'bg-slate-600' : p.is_uplink ? 'bg-cyan-300' : 'bg-emerald-400'}`} />
              <span className="max-w-full truncate px-1">{shortName(p.name)}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
            <tr>
              <th className="py-2 pr-3 font-semibold">Porta</th>
              <th className="py-2 pr-3 font-semibold">Descrição</th>
              <th className="py-2 pr-3 font-semibold">Status</th>
              <th className="py-2 pr-3 font-semibold">Tipo / VLAN</th>
              {sw.hardware && <th className="py-2 pr-3 font-semibold">PoE / SFP</th>}
              <th className="py-2 font-semibold">Uplink / Vizinho</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-50 dark:divide-slate-700/40">
            {shown.map((p) => (
              <tr
                key={p.id}
                onClick={() => onOpenPort(p)}
                className="hover:bg-slate-50 dark:hover:bg-slate-700/40 cursor-pointer"
              >
                <td className="py-2 pr-3 font-mono font-semibold text-slate-900 dark:text-slate-50">{p.name}</td>
                <td className="py-2 pr-3 text-slate-600 dark:text-slate-300">{p.description || '-'}</td>
                <td className="py-2 pr-3">
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                      p.status === 'up'
                        ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700'
                        : p.status === 'err-disabled'
                        ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                        : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                    }`}
                  >
                    {p.status}
                  </span>
                </td>
                <td className="py-2 pr-3">{p.port_type === 'trunk' ? 'Trunk' : `VLAN ${p.native_vlan || '-'}`}</td>
                {sw.hardware && <td className="py-2 pr-3">
                  {p.sfp?.present ? (
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold ${
                        p.sfp.status === 'warn'
                          ? 'bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-200'
                          : 'bg-cyan-50 dark:bg-cyan-500/15 text-cyan-700 dark:text-cyan-300'
                      }`}
                    >
                      <Cable className="w-3 h-3" /> {p.sfp.rx_dbm != null ? `${p.sfp.rx_dbm} dBm` : 'SFP'}
                    </span>
                  ) : p.poe?.watts > 0 ? (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-amber-50 dark:bg-amber-500/15 text-amber-700 dark:text-amber-300">
                      <Zap className="w-3 h-3" /> {p.poe.watts}W
                    </span>
                  ) : (
                    '-'
                  )}
                </td>}
                <td className="py-2">
                  {p.is_uplink ? (
                    <span className="inline-flex items-center gap-1 text-cyan-700 bg-cyan-50 px-2 py-0.5 rounded-full font-medium">
                      <Wifi className="w-3 h-3" />
                      {neighborOf(p) || 'Uplink'}
                    </span>
                  ) : (
                    neighborOf(p) || '-'
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
