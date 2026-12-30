import React from 'react';
import {
  AlertTriangle,
  Cable,
  CheckCircle2,
  Cpu,
  Fan,
  Layers,
  Link2,
  PlugZap,
  Thermometer,
  Zap,
} from 'lucide-react';
import { CARD } from './ui';

function formatUptime(sec) {
  if (sec == null) return '-';
  const days = Math.floor(sec / 86400);
  const hours = Math.floor((sec % 86400) / 3600);
  return `${days}d ${hours}h`;
}

export function SwitchHardwareTab({ sw, onOpenPort }) {
  const hw = sw.hardware || {};
  const poe = hw.poe || { supported: false, budget_watts: 0, used_watts: 0 };
  const poePct = poe.supported && poe.budget_watts > 0 ? Math.min(100, Math.round((poe.used_watts / poe.budget_watts) * 100)) : 0;
  const poePorts = (sw.ports || []).filter((p) => p.poe?.supported && (p.poe.status === 'delivering' || p.poe.status === 'fault'));
  const sfpPorts = (sw.ports || []).filter((p) => p.sfp?.present);

  const good = { ok: 'OK', warn: 'Atenção', fault: 'Falha', absent: 'Não instalada', unknown: 'Sem avaliação do switch' };
  return (
    <div className="space-y-4">
      {hw.read_at && <p className="text-[11px] text-slate-500 dark:text-slate-400">Lido por SNMP em {new Date(`${hw.read_at}${/Z|[+]/.test(hw.read_at) ? '' : 'Z'}`).toLocaleString('pt-BR')}. Os avisos são do próprio switch.</p>}
      {/* Hardware identity & sensors */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-700/30 border border-slate-200/80 dark:border-slate-700">
          <div className="text-[10px] uppercase font-semibold text-slate-400">Firmware</div>
          <div className="font-mono font-bold text-slate-900 dark:text-slate-50 mt-1 truncate" title={hw.firmware_version}>
            {hw.firmware_version || '-'}
          </div>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-700/30 border border-slate-200/80 dark:border-slate-700">
          <div className="text-[10px] uppercase font-semibold text-slate-400">Nº de Série</div>
          <div className="font-mono font-bold text-slate-900 dark:text-slate-50 mt-1 truncate">{hw.serial_number || '-'}</div>
        </div>
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-700/30 border border-slate-200/80 dark:border-slate-700">
          <div className="text-[10px] uppercase font-semibold text-slate-400">Uptime</div>
          <div className="font-mono font-bold text-slate-900 dark:text-slate-50 mt-1">{formatUptime(hw.uptime_seconds)}</div>
        </div>
        <div
          className={`p-3 rounded-xl border ${
            ['warn', 'fault'].includes(hw.temp_status)
              ? 'bg-amber-50 dark:bg-amber-500/10 border-amber-200 dark:border-amber-500/30'
              : 'bg-slate-50 dark:bg-slate-700/30 border-slate-200/80 dark:border-slate-700'
          }`}
        >
          <div className="text-[10px] uppercase font-semibold text-slate-400 flex items-center gap-1">
            <Thermometer className="w-3 h-3" /> Temperatura
          </div>
          <div className="font-mono font-bold text-slate-900 dark:text-slate-50 mt-1">
            {hw.temperature_c != null ? `${hw.temperature_c} °C` : '-'}
            {['warn', 'fault'].includes(hw.temp_status) && <span className="ml-1.5 text-[10px] text-amber-700 dark:text-amber-300 font-sans">Elevada</span>}
          </div>
        </div>
      </div>

      {/* Fans, Power Supplies & Stack */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
        <div className={`${CARD} p-3.5 space-y-2`}>
          <div className="font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-1.5">
            <Fan className="w-3.5 h-3.5 text-emerald-600" /> Ventoinhas &amp; Fontes
          </div>
          <div className="space-y-1.5">
            {(hw.fans || []).map((f) => (
              <div key={f.name} className="flex items-center justify-between text-[11px]">
                <span className="text-slate-600 dark:text-slate-300">{f.name}</span>
                <span className={`font-mono font-semibold ${f.status === 'ok' ? 'text-emerald-700 dark:text-emerald-400' : f.status === 'unknown' || f.status === 'absent' ? 'text-slate-500 dark:text-slate-400' : 'text-amber-700 dark:text-amber-300'}`}>
                  {f.rpm ? `${f.rpm} RPM • ` : ''}{good[f.status] || f.status}
                </span>
              </div>
            ))}
            {(hw.power_supplies || []).map((psu) => (
              <div key={psu.name} className="flex items-center justify-between text-[11px] pt-1 border-t border-slate-100 dark:border-slate-700/50">
                <span className="text-slate-600 dark:text-slate-300 flex items-center gap-1">
                  <PlugZap className="w-3 h-3 text-slate-400" /> {psu.name}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                    psu.status === 'ok'
                      ? 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                      : psu.status === 'fault'
                      ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                      : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {psu.status === 'ok' && psu.watts ? `OK (${psu.watts}W)` : psu.status === 'fault' ? 'Falha / Sem energia' : good[psu.status] || psu.status}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* PoE Budget */}
        <div className={`${CARD} p-3.5 space-y-2.5`}>
          <div className="flex items-center justify-between">
            <span className="font-semibold text-slate-800 dark:text-slate-100 flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5 text-amber-500" /> Orçamento PoE
            </span>
            {poe.supported ? (
              <span className="font-mono text-xs font-bold text-slate-900 dark:text-slate-50">
                {poe.used_watts}W / {poe.budget_watts}W ({poePct}%)
              </span>
            ) : (
              <span className="text-[11px] text-slate-400">Switch sem PoE</span>
            )}
          </div>
          {poe.supported ? (
            <>
              <div className="h-2.5 rounded-full bg-slate-100 dark:bg-slate-700 overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all ${
                    poePct >= 80 ? 'bg-rose-500' : poePct >= 60 ? 'bg-amber-500' : 'bg-emerald-500'
                  }`}
                  style={{ width: `${poePct}%` }}
                />
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center justify-between">
                <span>{poePorts.filter((p) => p.poe.status === 'delivering').length} porta(s) fornecendo energia</span>
                <span>Disponível: {Math.max(0, Number((poe.budget_watts - poe.used_watts).toFixed(1)))}W</span>
              </div>
            </>
          ) : (
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              O switch não informa PoE.
            </p>
          )}
          {hw.stack?.enabled && (
            <div className="pt-2 border-t border-slate-100 dark:border-slate-700/60 space-y-1">
              <div className="text-[10px] uppercase font-semibold text-slate-400 flex items-center gap-1">
                <Layers className="w-3 h-3" /> Stack ({hw.stack.members.length} membros)
              </div>
              {hw.stack.members.map((m) => (
                <div key={m.number} className="flex items-center justify-between text-[11px]">
                  <span className="font-mono">
                    Switch #{m.number} ({m.role})
                  </span>
                  <span className={`font-semibold ${m.ok === false ? 'text-rose-700 dark:text-rose-300' : 'text-emerald-700 dark:text-emerald-400'}`}>{m.status} • prio {m.priority ?? '-'}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* SFP / Optical DDM Table */}
      <div className={`${CARD} p-4 space-y-3`}>
        <div className="flex items-center justify-between">
          <div className="font-semibold text-xs text-slate-800 dark:text-slate-100 flex items-center gap-1.5">
            <Cable className="w-3.5 h-3.5 text-cyan-600" /> Transceivers Ópticos (SFP / DDM)
          </div>
          <span className="text-[11px] text-slate-400">{sfpPorts.length} módulo(s) detectado(s)</span>
        </div>
        {sfpPorts.length === 0 ? (
          <p className="text-xs text-slate-400">Nenhum transceiver SFP óptico reportado neste switch.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700">
                <tr>
                  <th className="py-2 pr-3 font-semibold">Porta</th>
                  <th className="py-2 pr-3 font-semibold">Módulo</th>
                  <th className="py-2 pr-3 font-semibold">TX (dBm)</th>
                  <th className="py-2 pr-3 font-semibold">RX (dBm)</th>
                  <th className="py-2 pr-3 font-semibold">Temp.</th>
                  <th className="py-2 font-semibold">Saúde Óptica</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                {sfpPorts.map((p) => (
                  <tr
                    key={p.id}
                    onClick={() => onOpenPort?.(p)}
                    className="hover:bg-slate-50 dark:hover:bg-slate-700/40 cursor-pointer"
                  >
                    <td className="py-2 pr-3 font-mono font-semibold text-slate-900 dark:text-slate-50">{p.name}</td>
                    <td className="py-2 pr-3">
                      <div className="font-medium">{p.sfp.model || '-'}</div>
                      <div className="text-[10px] text-slate-400 font-mono">{[p.sfp.wavelength_nm && `${p.sfp.wavelength_nm} nm`, p.sfp.serial].filter(Boolean).join(' • ')}</div>
                    </td>
                    <td className="py-2 pr-3 font-mono">{p.sfp.tx_dbm ?? '-'}</td>
                    <td className={`py-2 pr-3 font-mono font-semibold ${p.sfp.status === 'warn' ? 'text-amber-700 dark:text-amber-300' : p.sfp.status === 'unknown' ? '' : 'text-emerald-700 dark:text-emerald-400'}`}>
                      {p.sfp.rx_dbm ?? '-'}
                    </td>
                    <td className="py-2 pr-3 font-mono">{p.sfp.temp_c != null ? `${p.sfp.temp_c} °C` : '-'}</td>
                    <td className="py-2">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          p.sfp.status === 'warn'
                            ? 'bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-200'
                            : p.sfp.status === 'unknown'
                            ? 'bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
                            : 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                        }`}
                      >
                        {p.sfp.status === 'warn' ? <AlertTriangle className="w-3 h-3" /> : <CheckCircle2 className="w-3 h-3" />}
                        {p.sfp.status === 'warn' ? 'Fora do limite' : p.sfp.status === 'unknown' ? 'Sem limite informado' : 'Dentro do limite'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Active PoE Ports */}
      {poePorts.length > 0 && (
        <div className={`${CARD} p-4 space-y-3`}>
          <div className="font-semibold text-xs text-slate-800 dark:text-slate-100 flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5 text-amber-500" /> Portas com alimentação PoE ({poePorts.length})
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700">
                <tr>
                  <th className="py-2 pr-3 font-semibold">Porta</th>
                  <th className="py-2 pr-3 font-semibold">Dispositivo</th>
                  <th className="py-2 pr-3 font-semibold">Classe</th>
                  <th className="py-2 pr-3 font-semibold">Consumo</th>
                  <th className="py-2 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                {poePorts.map((p) => (
                  <tr
                    key={p.id}
                    onClick={() => onOpenPort?.(p)}
                    className="hover:bg-slate-50 dark:hover:bg-slate-700/40 cursor-pointer"
                  >
                    <td className="py-2 pr-3 font-mono font-semibold">{p.name}</td>
                    <td className="py-2 pr-3">{p.connected_device_name || p.poe.device || p.description || '-'}</td>
                    <td className="py-2 pr-3 text-slate-500 dark:text-slate-400">{p.poe.pd_class || '-'}</td>
                    <td className="py-2 pr-3 font-mono font-semibold text-amber-700 dark:text-amber-300">{p.poe.watts != null ? `${p.poe.watts} W` : '-'}</td>
                    <td className="py-2">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          p.poe.status === 'fault'
                            ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                            : 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                        }`}
                      >
                        {p.poe.status === 'fault' ? 'Falha' : 'Fornecendo'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

export function SwitchLacpTab({ sw }) {
  const lags = sw.port_channels || [];
  if (lags.length === 0) {
    return (
      <div className="text-xs text-slate-500 dark:text-slate-400 text-center py-8 px-4 bg-slate-50 dark:bg-slate-700/40 rounded-2xl border border-dashed border-slate-200 dark:border-slate-700">
        Nenhum Port-Channel / LAG configurado neste switch.
      </div>
    );
  }
  return (
    <div className="space-y-4">
      {lags.map((lag) => (
        <div key={lag.name} className={`${CARD} p-4 space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Link2 className="w-4 h-4 text-emerald-600" />
              <span className="font-mono text-sm font-bold text-slate-900 dark:text-slate-50">{lag.name}</span>
              <span className="text-xs text-slate-500 dark:text-slate-400">{lag.description && `— ${lag.description}`}</span>
            </div>
            <span
              className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                lag.status === 'down'
                  ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                  : lag.status === 'degraded'
                  ? 'bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-200'
                  : 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
              }`}
            >
              {['degraded', 'down'].includes(lag.status) ? <AlertTriangle className="w-3 h-3" /> : <CheckCircle2 className="w-3 h-3" />}
              {lag.status === 'down' ? 'Fora do ar' : lag.status === 'degraded' ? 'Degradado' : 'Ativo'}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs bg-slate-50 dark:bg-slate-700/30 rounded-xl p-3">
            <div>
              <div className="text-[10px] uppercase font-semibold text-slate-400">Protocolo</div>
              <div className="font-semibold mt-0.5">{lag.protocol}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase font-semibold text-slate-400">Capacidade</div>
              <div className="font-mono font-semibold mt-0.5">{lag.aggregate_speed}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase font-semibold text-slate-400">Modo</div>
              <div className="font-semibold mt-0.5 uppercase">{lag.mode || '-'}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase font-semibold text-slate-400">Par remoto</div>
              <div className="font-mono font-semibold mt-0.5">{lag.remote_device || '-'}</div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[10px] uppercase text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700">
                <tr>
                  <th className="py-2 pr-3 font-semibold">Porta membro</th>
                  <th className="py-2 pr-3 font-semibold">Velocidade</th>
                  <th className="py-2 pr-3 font-semibold">Estado no LAG</th>
                  <th className="py-2 font-semibold">Detalhe LACP</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                {lag.members.map((m) => (
                  <tr key={m.port}>
                    <td className="py-2 pr-3 font-mono font-semibold text-slate-900 dark:text-slate-50">{m.port}</td>
                    <td className="py-2 pr-3 font-mono">{m.speed}</td>
                    <td className="py-2 pr-3">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                          m.status === 'bundled'
                            ? 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                            : 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                        }`}
                      >
                        {m.status === 'bundled' ? 'Ativa' : m.status === 'disabled' ? 'Desligada' : 'Fora do grupo'}
                      </span>
                    </td>
                    <td className="py-2 text-slate-600 dark:text-slate-300">{m.lacp_state}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  );
}
