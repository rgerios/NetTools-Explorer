import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Cable,
  Check,
  CheckCircle2,
  Copy,
  Monitor,
  Phone,
  Play,
  RefreshCw,
  ShieldAlert,
  Terminal,
  Wifi,
  Wrench,
  X,
  Zap,
} from 'lucide-react';
import { errorText } from './errors';
import { BTN, Segmented } from './ui';

const API = '/api';
const MODAL_TABS = [
  { value: 'overview', label: 'Resumo' },
  { value: 'live', label: 'Ao vivo' },
  { value: 'remediation', label: 'Comandos' },
];

function CopySnippet({ text }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };
  return (
    <button type="button" onClick={copy} className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px] font-medium transition">
      {copied ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
      {copied ? 'Copiado' : 'Copiar CLI'}
    </button>
  );
}

const POE_STATUS = { delivering: 'Fornecendo energia', off: 'Nada para alimentar', disabled: 'PoE desligado na configuração', fault: 'Falha' };

function elapsed(seconds) {
  if (seconds >= 86400) return `${Math.floor(seconds / 86400)} d`;
  return seconds >= 3600 ? `${Math.floor(seconds / 3600)} h` : `${Math.floor(seconds / 60)} min`;
}

export default function PortDetailModal({
  sw,
  port,
  isAdmin,
  authFetch,
  pushToast,
  onClose,
  onPortUpdated,
}) {
  const [activeTab, setActiveTab] = useState('overview');

  // Live show interface
  const [liveDetail, setLiveDetail] = useState(null);
  const [liveLoading, setLiveLoading] = useState(false);
  const [liveError, setLiveError] = useState('');

  // Counter delta T0 -> T1
  const [baseline, setBaseline] = useState(null);
  const [current, setCurrent] = useState(null);
  const [countdown, setCountdown] = useState(0);
  const [sampling, setSampling] = useState(false);

  // TDR cable test
  const [tdr, setTdr] = useState(null);
  const [tdrLoading, setTdrLoading] = useState(false);

  // Remediation CLI + admin actions
  const [remediation, setRemediation] = useState(null);
  const [reason, setReason] = useState('');
  const [runningAction, setRunningAction] = useState('');

  useEffect(() => {
    setActiveTab('overview');
    setLiveDetail(null);
    setLiveError('');
    setBaseline(null);
    setCurrent(null);
    setCountdown(0);
    setTdr(null);
    setRemediation(null);
    setReason('');
  }, [sw?.id, port?.id]);

  useEffect(() => {
    if (activeTab === 'remediation' && !remediation && sw && port) {
      authFetch(`${API}/switches/${sw.id}/ports/${port.id}/remediation`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => d && setRemediation(d))
        .catch(() => {});
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, sw?.id, port?.id]);

  useEffect(() => {
    if (countdown <= 0) return undefined;
    const timer = setTimeout(() => {
      if (countdown === 1) {
        setCountdown(0);
        sampleCounters('current');
      } else {
        setCountdown((c) => c - 1);
      }
    }, 1000);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [countdown]);

  if (!sw || !port) return null;
  // Only the demo server has these: the application never acts on a port.
  const simulated = Boolean(sw.hardware && sw.hardware.source !== 'snmp');

  const fetchLive = async () => {
    setLiveLoading(true);
    setLiveError('');
    try {
      const res = await authFetch(`${API}/switches/${sw.id}/ports/${port.id}/live-detail`);
      if (res.ok) {
        const data = await res.json();
        setLiveDetail(data.raw_output);
      } else {
        setLiveError(await errorText(res, 'Falha ao buscar detalhes ao vivo.'));
      }
    } catch {
      setLiveError('Falha ao buscar detalhes ao vivo.');
    } finally {
      setLiveLoading(false);
    }
  };

  const sampleCounters = async (slot) => {
    setSampling(true);
    try {
      const res = await authFetch(`${API}/switches/${sw.id}/ports/${port.id}/counters`);
      if (res.ok) {
        const data = await res.json();
        if (slot === 'baseline') {
          setBaseline(data);
          setCurrent(null);
        } else {
          setCurrent(data);
        }
        return true;
      } else {
        pushToast(await errorText(res, 'Falha ao ler contadores.'), 'error');
      }
      return false;
    } finally {
      setSampling(false);
    }
  };

  const startAutoDelta = async () => {
    if (await sampleCounters('baseline')) setCountdown(5);
  };

  const runTdr = async () => {
    setTdrLoading(true);
    try {
      const res = await authFetch(`${API}/switches/${sw.id}/ports/${port.id}/tdr`, { method: 'POST' });
      if (res.ok) {
        setTdr(await res.json());
      } else {
        pushToast(await errorText(res, 'Erro ao executar TDR.'), 'error');
      }
    } finally {
      setTdrLoading(false);
    }
  };

  const executeAction = async (actionKey) => {
    if (reason.trim().length < 3) {
      pushToast('Informe o motivo da intervenção (ex: Chamado #412 / loop removido) para auditoria.', 'warning');
      return;
    }
    setRunningAction(actionKey);
    try {
      const res = await authFetch(`${API}/switches/${sw.id}/ports/${port.id}/actions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: actionKey, reason: reason.trim() }),
      });
      if (res.ok) {
        const data = await res.json();
        pushToast(data.message, 'success');
        setReason('');
        setBaseline(null);
        setCurrent(null);
        if (onPortUpdated) await onPortUpdated(data.port);
        // Refresh CLI recommendations after state change
        const remRes = await authFetch(`${API}/switches/${sw.id}/ports/${port.id}/remediation`);
        if (remRes.ok) setRemediation(await remRes.json());
      } else {
        pushToast(await errorText(res, 'Falha ao executar ação.'), 'error');
      }
    } finally {
      setRunningAction('');
    }
  };

  const diff = (key) => (current[key] == null || baseline[key] == null ? null : current[key] - baseline[key]);
  const delta =
    baseline && current
      ? {
          in_packets: diff('in_packets'),
          out_packets: diff('out_packets'),
          crc_errors: diff('crc_errors'),
          input_errors: diff('input_errors'),
          output_drops: diff('output_drops'),
          collisions: diff('collisions'),
        }
      : null;

  const errorKeys = ['crc_errors', 'input_errors', 'output_drops', 'collisions'];
  const readErrors = delta && errorKeys.some((k) => delta[k] != null);
  const restarted = delta && Object.values(delta).some((v) => v < 0);
  const activeErrorsRising = delta && (delta.crc_errors > 0 || delta.input_errors > 0 || delta.collisions > 0 || delta.output_drops > 0);

  return (
    <div className="fixed inset-0 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4 z-50" onClick={onClose}>
      <div
        className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-5 sm:p-6 w-full max-w-3xl max-h-[90vh] overflow-y-auto space-y-4 shadow-2xl animate-view"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="text-[11px] uppercase tracking-wide text-slate-400 dark:text-slate-500 font-semibold">
              {sw.name} • {sw.ip_address}
            </div>
            <div className="flex flex-wrap items-center gap-2 mt-0.5">
              <h3 className="text-lg font-bold font-mono text-slate-900 dark:text-slate-50">{port.name}</h3>
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                  port.status === 'up'
                    ? 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                    : port.status === 'err-disabled'
                    ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                    : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                }`}
              >
                {port.status}
              </span>
              {port.is_uplink && (
                <span className="inline-flex items-center gap-1 text-cyan-700 dark:text-cyan-300 bg-cyan-50 dark:bg-cyan-500/15 px-2 py-0.5 rounded-full text-[11px] font-semibold">
                  <Wifi className="w-3 h-3" /> Uplink
                </span>
              )}
              {port.duplex === 'a-half' && (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-200">
                  Half-Duplex
                </span>
              )}
            </div>
          </div>
          <button onClick={onClose} aria-label="Fechar" className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1">
            <X className="w-5 h-5" />
          </button>
        </div>

        <Segmented options={MODAL_TABS} value={activeTab} onChange={setActiveTab} />

        {/* TAB 1: OVERVIEW & PHYSICAL LAYER */}
        {activeTab === 'overview' && (
          <div className="space-y-4">
            <dl className="grid grid-cols-2 sm:grid-cols-3 gap-x-4 gap-y-2.5 text-xs bg-slate-50 dark:bg-slate-900/40 rounded-xl p-3.5 border border-slate-100 dark:border-slate-700/60">
              <div>
                <dt className="text-slate-400 uppercase text-[10px] font-semibold">Descrição</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5 font-medium">{port.description || '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 uppercase text-[10px] font-semibold">Modo</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5 font-medium">
                  {port.port_type === 'trunk' ? 'Trunk' : port.port_type === 'routed' ? 'Roteada' : 'Access'}
                </dd>
              </div>
              <div>
                <dt className="text-slate-400 uppercase text-[10px] font-semibold">VLAN Nativa</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5 font-mono font-semibold">{port.native_vlan ?? '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 uppercase text-[10px] font-semibold">VLANs Permitidas</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5 font-mono">{port.allowed_vlans || '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 uppercase text-[10px] font-semibold">Velocidade</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5 font-mono">{port.speed || '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 uppercase text-[10px] font-semibold">Duplex</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5 font-mono">{port.duplex || '-'}</dd>
              </div>
            </dl>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              {port.is_uplink && (
                <div className="p-3 rounded-xl bg-cyan-50 dark:bg-cyan-500/10 border border-cyan-100 dark:border-cyan-500/20 space-y-1">
                  <div className="font-semibold text-cyan-800 dark:text-cyan-300">Uplink / Vizinho (CDP/LLDP)</div>
                  <div className="text-cyan-700 dark:text-cyan-300/90">Dispositivo: {port.uplink_remote_device || '-'}</div>
                  <div className="text-cyan-700 dark:text-cyan-300/90 font-mono">Porta remota: {port.uplink_remote_port || '-'}</div>
                </div>
              )}

              {port.connected_device_type && (
                <div className="p-3 rounded-xl bg-emerald-50/70 dark:bg-emerald-500/10 border border-emerald-100 dark:border-emerald-500/20 space-y-1">
                  <div className="font-semibold text-emerald-800 dark:text-emerald-300 flex items-center gap-1.5">
                    {port.connected_device_type === 'phone' ? <Phone className="w-3.5 h-3.5" /> : <Monitor className="w-3.5 h-3.5" />}
                    Dispositivo Conectado
                  </div>
                  <div className="text-emerald-800 dark:text-emerald-200">{port.connected_device_name || '-'}</div>
                  <div className="text-emerald-700 dark:text-emerald-300 font-mono">{port.connected_device_ip || '-'}</div>
                </div>
              )}

              {port.poe?.supported && (
                <div className="p-3 rounded-xl bg-amber-50/70 dark:bg-amber-500/10 border border-amber-200/80 dark:border-amber-500/25 space-y-1">
                  <div className="font-semibold text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
                    <Zap className="w-3.5 h-3.5" /> Alimentação PoE
                  </div>
                  <div className="font-mono font-bold text-slate-900 dark:text-slate-50">
                    {port.poe.watts != null ? `${port.poe.watts} W` : 'Consumo não informado'}
                    {port.poe.max_watts != null && <span className="font-normal text-slate-500 dark:text-slate-400"> / máx {port.poe.max_watts} W</span>}
                  </div>
                  <div className="text-[11px] text-amber-800/90 dark:text-amber-200/90">
                    {[port.poe.pd_class, port.poe.device || POE_STATUS[port.poe.status] || port.poe.status].filter(Boolean).join(' • ')}
                  </div>
                </div>
              )}

              {port.sfp?.present && (
                <div
                  className={`p-3 rounded-xl border space-y-1 ${
                    port.sfp.status === 'warn'
                      ? 'bg-amber-50 dark:bg-amber-500/15 border-amber-300 dark:border-amber-500/40'
                      : 'bg-slate-50 dark:bg-slate-700/40 border-slate-200 dark:border-slate-700'
                  }`}
                >
                  <div className="font-semibold text-slate-900 dark:text-slate-50 flex items-center gap-1.5">
                    <Cable className="w-3.5 h-3.5 text-cyan-600" /> Transceiver SFP / DDM
                  </div>
                  <div className="font-mono text-[11px] text-slate-700 dark:text-slate-200">
                    TX: <strong>{port.sfp.tx_dbm ?? '–'} dBm</strong> • RX: <strong>{port.sfp.rx_dbm ?? '–'} dBm</strong> • {port.sfp.temp_c ?? '–'} °C
                  </div>
                  <div className="text-[11px] text-slate-600 dark:text-slate-300">{port.sfp.note || [port.sfp.model, port.sfp.serial].filter(Boolean).join(' • ')}</div>
                </div>
              )}

              {(port.counters || port.changed_seconds != null) && (
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 space-y-1">
                  <div className="font-semibold text-slate-900 dark:text-slate-50">Lido por SNMP</div>
                  {port.changed_seconds != null && <div>{port.status === 'up' ? 'Ligada' : 'Neste estado'} há {elapsed(port.changed_seconds)}</div>}
                  {port.growth ? (
                    <div>
                      <strong>{port.growth.errors.toLocaleString('pt-BR')}</strong> erros e <strong>{port.growth.discards.toLocaleString('pt-BR')}</strong> descartes em {port.growth.hours.toLocaleString('pt-BR')} h
                    </div>
                  ) : (
                    port.counters && <div>{port.counters.errors.toLocaleString('pt-BR')} erros e {port.counters.discards.toLocaleString('pt-BR')} descartes desde que o switch ligou</div>
                  )}
                </div>
              )}
            </div>

            {/* Cable Diagnostics (TDR) */}
            {simulated && (<div className="pt-3 border-t border-slate-100 dark:border-slate-700/60 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400 font-semibold flex items-center gap-1.5">
                    <Cable className="w-3.5 h-3.5 text-emerald-600" /> Diagnóstico de Cabo (TDR)
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    Identifica par aberto, curto-circuito ou falha de impedância e estima a distância do defeito.
                  </p>
                </div>
                <button type="button" onClick={runTdr} disabled={tdrLoading} className={BTN.secondary}>
                  <Play className={`w-3.5 h-3.5 ${tdrLoading ? 'animate-pulse' : ''}`} />
                  {tdrLoading ? 'Testando pares...' : 'Testar cabo (TDR)'}
                </button>
              </div>

              {tdr && (
                <div
                  className={`rounded-xl border p-3.5 text-xs space-y-2.5 ${
                    tdr.verdict === 'fault'
                      ? 'border-rose-300 dark:border-rose-500/40 bg-rose-50/70 dark:bg-rose-500/10'
                      : tdr.verdict === 'warn'
                      ? 'border-amber-300 dark:border-amber-500/40 bg-amber-50/70 dark:bg-amber-500/10'
                      : 'border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/40'
                  }`}
                >
                  <div className="font-semibold text-slate-900 dark:text-slate-50">{tdr.summary}</div>
                  {tdr.pairs.length > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {tdr.pairs.map((pair) => (
                        <div key={pair.pair} className="flex items-center justify-between px-3 py-2 rounded-lg bg-white dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700">
                          <div>
                            <div className="font-mono font-semibold text-slate-800 dark:text-slate-100">{pair.pair}</div>
                            <div className="text-[10px] text-slate-500 dark:text-slate-400">{pair.detail}</div>
                          </div>
                          <div className="text-right">
                            <span
                              className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                                pair.status === 'Normal'
                                  ? 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                                  : pair.status === 'Open'
                                  ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                                  : 'bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-200'
                              }`}
                            >
                              {pair.status}
                            </span>
                            <div className="text-[10px] font-mono text-slate-500 mt-0.5">{pair.length_m}</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>)}
          </div>
        )}

        {/* TAB 2: LIVE SHOW INTERFACE + COUNTER DELTA */}
        {activeTab === 'live' && (
          <div className="space-y-4">
            {/* Delta comparator */}
            <div className="rounded-xl border border-slate-200 dark:border-slate-700 p-4 space-y-3 bg-slate-50/70 dark:bg-slate-900/40">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-bold text-slate-900 dark:text-slate-50 flex items-center gap-1.5">
                    <Activity className="w-4 h-4 text-emerald-600" /> Comparador de contadores (Delta T0 → T1)
                  </div>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                    Lê o switch duas vezes para saber se os erros estão subindo agora ou são antigos. Cada leitura abre uma conexão e leva alguns segundos.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button type="button" onClick={startAutoDelta} disabled={sampling || countdown > 0} className={BTN.primary}>
                    <Play className="w-3.5 h-3.5" />
                    {countdown > 0 ? `Medindo T1 em ${countdown}s...` : 'Medir delta (5s)'}
                  </button>
                  {baseline && (
                    <button type="button" onClick={() => sampleCounters('current')} disabled={sampling} className={BTN.secondary}>
                      <RefreshCw className={`w-3.5 h-3.5 ${sampling ? 'animate-spin' : ''}`} />
                      Nova leitura T1
                    </button>
                  )}
                </div>
              </div>

              {baseline && !delta && (
                <div className="text-xs text-slate-600 dark:text-slate-300 bg-white dark:bg-slate-800 rounded-xl p-3 border border-slate-200 dark:border-slate-700">
                  Primeira leitura feita.
                  {countdown > 0 ? ` Aguardando ${countdown}s para capturar T1...` : ' Clique em "Nova leitura T1" para comparar.'}
                </div>
              )}

              {delta && (
                <div className="space-y-2.5">
                  <div
                    className={`rounded-xl px-3.5 py-2.5 text-xs font-semibold flex items-center gap-2 ${
                      activeErrorsRising
                        ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-800 dark:text-rose-200'
                        : 'bg-emerald-50 dark:bg-emerald-500/15 text-emerald-800 dark:text-emerald-200'
                    }`}
                  >
                    {activeErrorsRising ? <AlertTriangle className="w-4 h-4 shrink-0" /> : <CheckCircle2 className="w-4 h-4 shrink-0" />}
                    {activeErrorsRising
                      ? 'Erros ou descartes estão subindo agora. Confira cabo, conector e o outro lado do link.'
                      : restarted ? 'Os contadores foram zerados entre as leituras. Meça de novo.' : readErrors ? 'Os contadores de erro lidos não subiram no intervalo. Os totais são de antes.' : 'Este modelo não informou contadores de erro.'}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                    {[
                      ['Δ Erros CRC', delta.crc_errors, current.crc_errors, true],
                      ['Δ Input Errors', delta.input_errors, current.input_errors, true],
                      ['Δ Output Drops', delta.output_drops, current.output_drops, true],
                      ['Δ Colisões', delta.collisions, current.collisions, true],
                      ['Δ Pacotes Entrada', delta.in_packets, current.in_packets, false],
                      ['Δ Pacotes Saída', delta.out_packets, current.out_packets, false],
                    ].map(([label, diff, total, isErr]) => (
                      <div key={label} className="p-2.5 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                        <div className="text-[10px] uppercase text-slate-400 font-semibold">{label}</div>
                        <div
                          className={`text-base font-mono font-bold mt-0.5 ${
                            isErr && diff > 0
                              ? 'text-rose-600 dark:text-rose-400'
                              : isErr
                              ? 'text-emerald-600 dark:text-emerald-400'
                              : 'text-slate-900 dark:text-slate-50'
                          }`}
                        >
                          {diff == null ? '–' : `${diff >= 0 ? '+' : ''}${diff.toLocaleString('pt-BR')}`}
                        </div>
                        <div className="text-[10px] text-slate-400 font-mono">Total: {total == null ? 'não informado' : total.toLocaleString('pt-BR')}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Raw show interface */}
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-3">
                <div className="text-[11px] uppercase tracking-wide text-slate-400 font-semibold">
                  Saída bruta (show interface {port.name})
                </div>
                <button type="button" onClick={fetchLive} disabled={liveLoading} className={BTN.secondary}>
                  <RefreshCw className={`w-3.5 h-3.5 ${liveLoading ? 'animate-spin' : ''}`} />
                  {liveLoading ? 'Buscando...' : 'Buscar agora'}
                </button>
              </div>
              {liveError && <p className="text-xs text-rose-600">{liveError}</p>}
              {liveDetail ? (
                <pre className="bg-slate-950 text-emerald-200 text-[11px] leading-relaxed rounded-xl p-3.5 overflow-x-auto whitespace-pre-wrap max-h-72 overflow-y-auto font-mono">
                  {liveDetail}
                </pre>
              ) : (
                <p className="text-[11px] text-slate-400">
                  Clique em “Buscar agora” para consultar ao vivo tudo o que o switch informa da porta.
                </p>
              )}
            </div>
          </div>
        )}

        {/* TAB 3: REMEDIATION CLI & CONTROLLED ADMIN ACTIONS */}
        {activeTab === 'remediation' && (
          <div className="space-y-4">
            {/* Controlled Actions (Admin only with audit trail) */}
            {simulated && (<div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50/60 dark:bg-amber-500/10 p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-bold text-slate-900 dark:text-slate-50 flex items-center gap-1.5">
                    <ShieldAlert className="w-4 h-4 text-amber-600" /> Ações simuladas (demonstração)
                  </div>
                  <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5">
                    Restrito a administradores. Toda intervenção exige motivo e é gravada em Logs da aplicação.
                  </p>
                </div>
              </div>

              {isAdmin ? (
                <div className="space-y-2.5">
                  <input
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Motivo da ação (obrigatório — ex: Chamado #418, loop físico removido na sala 2)"
                    className="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs"
                  />
                  <div className="flex flex-wrap gap-2">
                    {port.status === 'err-disabled' && (
                      <button
                        type="button"
                        disabled={Boolean(runningAction)}
                        onClick={() => executeAction('recover_errdisable')}
                        className={BTN.primary}
                      >
                        <Wrench className="w-3.5 h-3.5" />
                        {runningAction === 'recover_errdisable' ? 'Recuperando...' : 'Recuperar err-disabled'}
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={Boolean(runningAction)}
                      onClick={() => executeAction('bounce_port')}
                      className={BTN.secondary}
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${runningAction === 'bounce_port' ? 'animate-spin' : ''}`} />
                      Reiniciar porta (shut/no shut)
                    </button>
                    {port.poe?.supported && (
                      <button
                        type="button"
                        disabled={Boolean(runningAction)}
                        onClick={() => executeAction('poe_cycle')}
                        className={BTN.secondary}
                      >
                        <Zap className="w-3.5 h-3.5" />
                        Ciclo PoE
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={Boolean(runningAction)}
                      onClick={() => executeAction('clear_counters')}
                      className={BTN.ghost}
                    >
                      Zerar contadores
                    </button>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-600 dark:text-slate-300">
                  Seu perfil é <strong>Analista (somente leitura)</strong>. Use os blocos de comandos prontos abaixo para encaminhar à equipe de redes ou executar via SSH.
                </p>
              )}
            </div>)}

            {/* Vendor-specific ready-to-copy CLI */}
            <div className="space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-bold text-slate-900 dark:text-slate-50 flex items-center gap-1.5">
                  <Terminal className="w-4 h-4 text-emerald-600" /> Comandos prontos por fabricante
                </span>
                {remediation && (
                  <span className="px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-700 text-[11px] font-semibold text-slate-700 dark:text-slate-200">
                    {remediation.vendor_label}
                  </span>
                )}
              </div>

              <p className="text-[11px] text-slate-500 dark:text-slate-400">Para você copiar e executar no switch. A aplicação não envia nada. Confira a sintaxe na documentação do seu firmware.</p>
              {remediation && !remediation.blocks.length && <p className="text-xs text-slate-500 dark:text-slate-400">Ainda não há comandos para este fabricante.</p>}
              {!remediation ? (
                <div className="text-xs text-slate-400 py-4 text-center">Carregando comandos do fabricante...</div>
              ) : (
                <div className="space-y-2.5">
                  {remediation.blocks.map((block) => (
                    <div key={block.id} className="rounded-xl border border-slate-200 dark:border-slate-700 overflow-hidden">
                      <div className="px-3.5 py-2.5 bg-slate-50 dark:bg-slate-900/60 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="text-xs font-bold text-slate-900 dark:text-slate-50">{block.title}</div>
                          <div className="text-[11px] text-slate-500 dark:text-slate-400">{block.why}</div>
                        </div>
                        <CopySnippet text={block.commands} />
                      </div>
                      <pre className="bg-slate-950 text-emerald-200 text-[11px] font-mono p-3 overflow-x-auto whitespace-pre">
                        {block.commands}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        <div className="flex justify-end pt-2 border-t border-slate-100 dark:border-slate-700/60">
          <button onClick={onClose} className={BTN.ghost}>
            Fechar
          </button>
        </div>
      </div>
    </div>
  );
}
