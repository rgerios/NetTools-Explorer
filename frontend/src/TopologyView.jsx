import React from 'react';
import { GitBranch, Monitor, Phone, Wifi } from 'lucide-react';
import TopologyGraph from './TopologyGraph';
import { CARD, PageHeader } from './ui';

export default function TopologyView({ topology, switches, onOpenSwitch }) {
  return (
    <div className="space-y-6 animate-view">
      <PageHeader
        icon={GitBranch}
        title="Topologia Automática & Uplinks"
        subtitle="Mapeamento automático de vizinhos CDP/LLDP: uplinks entre switches, e telefones, estações e APs conectados"
      />

      {topology.nodes.length > 0 && <TopologyGraph topology={topology} switches={switches} onOpenSwitch={onOpenSwitch} />}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {topology.nodes.map((node) => {
          const nodeEdges = topology.edges.filter((e) => e.source_id === node.id);
          return (
            <div key={node.id} className={`${CARD} p-4 space-y-3`}>
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-bold text-sm text-slate-900 dark:text-slate-50">{node.name}</div>
                  <div className="text-xs font-mono text-slate-500 dark:text-slate-400">{node.ip_address}</div>
                </div>
                <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 font-semibold">
                  {node.site_name}
                </span>
              </div>
              <div className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-700/60">
                <div className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Conexões / Uplinks</div>
                {nodeEdges.length > 0 ? (
                  nodeEdges.map((edge, idx) => (
                    <div key={idx} className="text-xs bg-slate-50 dark:bg-slate-700/40 border border-slate-100 dark:border-slate-700/60 rounded-xl px-3 py-2 flex items-center justify-between">
                      <span className="font-mono font-semibold text-slate-800 dark:text-slate-100">{edge.local_port}</span>
                      <span className="text-emerald-500">→</span>
                      <span className="font-medium text-slate-900 dark:text-slate-50 truncate max-w-[140px]">
                        {edge.target_device} ({edge.remote_port})
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="text-xs text-slate-400 dark:text-slate-500 italic">Nenhum uplink mapeado</div>
                )}
              </div>
              {node.connected_devices?.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-slate-100 dark:border-slate-700/60">
                  <div className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">
                    Telefones, estações e APs ({node.connected_devices.length})
                  </div>
                  <div className="space-y-1 max-h-32 overflow-y-auto pr-1">
                    {node.connected_devices.map((dev, idx) => {
                      const DevIcon = { phone: Phone, ap: Wifi }[dev.device_type] || Monitor;
                      return (
                        <div
                          key={idx}
                          className="text-[11px] flex items-center gap-2 bg-slate-50 dark:bg-slate-700/40 border border-slate-100 dark:border-slate-700/60 rounded-lg px-2.5 py-1.5"
                        >
                          <DevIcon className={`w-3.5 h-3.5 shrink-0 ${{ phone: 'text-cyan-600', ap: 'text-emerald-600' }[dev.device_type] || 'text-violet-600'}`} />
                          <span className="font-mono font-semibold text-slate-700 dark:text-slate-200 shrink-0">{dev.port_name}</span>
                          <span className="text-slate-600 dark:text-slate-300 truncate">{dev.device_name || '-'}</span>
                          {dev.device_ip && (
                            <span className="ml-auto font-mono text-slate-400 dark:text-slate-500 shrink-0">{dev.device_ip}</span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
