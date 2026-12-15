import React, { useEffect, useState } from 'react';
import {
  Activity,
  Network,
  Plus,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  Terminal,
  Upload,
  Wifi,
} from 'lucide-react';

const API = '/api';

export default function App() {
  const [tab, setTab] = useState('switches');
  const [switches, setSwitches] = useState([]);
  const [selectedSwitch, setSelectedSwitch] = useState(null);
  const [switchDetailTab, setSwitchDetailTab] = useState('ports');
  const [collectingId, setCollectingId] = useState(null);
  const [showAddModal, setShowAddModal] = useState(false);

  const [macQuery, setMacQuery] = useState('');
  const [macResults, setMacResults] = useState([]);

  const [syslogs, setSyslogs] = useState([]);
  const [syslogStats, setSyslogStats] = useState(null);
  const [syslogSearch, setSyslogSearch] = useState('');

  const [form, setForm] = useState({
    name: '',
    ip_address: '',
    vendor: 'cisco_ios',
    protocol: 'ssh',
    port: 22,
    username: '',
    password: '',
    enable_secret: '',
  });

  const fetchSwitches = async () => {
    try {
      const res = await fetch(`${API}/switches`);
      if (res.ok) setSwitches(await res.json());
    } catch (e) {
      console.error(e);
    }
  };

  const fetchSwitchDetail = async (id) => {
    const res = await fetch(`${API}/switches/${id}`);
    if (res.ok) setSelectedSwitch(await res.json());
  };

  const fetchSyslogs = async () => {
    const params = new URLSearchParams();
    if (syslogSearch) params.set('search', syslogSearch);
    const [logsRes, statsRes] = await Promise.all([
      fetch(`${API}/syslogs?${params.toString()}`),
      fetch(`${API}/syslogs/stats`),
    ]);
    if (logsRes.ok) setSyslogs(await logsRes.json());
    if (statsRes.ok) setSyslogStats(await statsRes.json());
  };

  useEffect(() => {
    fetchSwitches();
    fetchSyslogs();
  }, []);

  const handleAddSwitch = async (e) => {
    e.preventDefault();
    const res = await fetch(`${API}/switches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(form),
    });
    if (res.ok) {
      setShowAddModal(false);
      setForm({
        name: '',
        ip_address: '',
        vendor: 'cisco_ios',
        protocol: 'ssh',
        port: 22,
        username: '',
        password: '',
        enable_secret: '',
      });
      fetchSwitches();
    } else {
      alert('Erro ao adicionar switch');
    }
  };

  const handleCollect = async (id) => {
    setCollectingId(id);
    try {
      const res = await fetch(`${API}/switches/${id}/collect`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        alert(`Erro na coleta: ${err.detail}`);
      } else {
        await fetchSwitches();
        if (selectedSwitch?.id === id) await fetchSwitchDetail(id);
      }
    } finally {
      setCollectingId(null);
    }
  };

  const handleMacSearch = async (e) => {
    e.preventDefault();
    if (macQuery.trim().length < 2) return;
    const res = await fetch(`${API}/switches/macs/search?q=${encodeURIComponent(macQuery)}`);
    if (res.ok) setMacResults(await res.json());
  };

  const handleSyslogUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch(`${API}/syslogs/upload`, { method: 'POST', body: fd });
    if (res.ok) {
      fetchSyslogs();
    }
  };

  const sevColor = (label) => {
    if (['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(label)) return 'bg-red-500/20 text-red-300 border-red-500/40';
    if (label === 'WARN') return 'bg-amber-500/20 text-amber-300 border-amber-500/40';
    return 'bg-sky-500/20 text-sky-300 border-sky-500/40';
  };

  return (
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Network className="w-7 h-7 text-cyan-400" />
          <div>
            <h1 className="text-lg font-bold tracking-tight">NetTools Explorer</h1>
            <p className="text-xs text-slate-400">Documentação de Switches, Uplinks, VLANs, MACs & Syslog</p>
          </div>
        </div>
        <nav className="flex gap-2">
          {[
            { id: 'switches', label: 'Switches', icon: Server },
            { id: 'macs', label: 'Busca MAC', icon: Search },
            { id: 'syslogs', label: 'Syslogs', icon: Terminal },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition ${
                tab === id ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40' : 'text-slate-400 hover:bg-slate-800'
              }`}
            >
              <Icon className="w-4 h-4" />
              {label}
            </button>
          ))}
        </nav>
      </header>

      {/* Main Content */}
      <main className="flex-1 p-6 max-w-7xl w-full mx-auto">
        {tab === 'switches' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Switch List */}
            <div className="lg:col-span-1 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-400">Inventário ({switches.length})</h2>
                <button
                  onClick={() => setShowAddModal(true)}
                  className="flex items-center gap-1.5 bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-medium px-3 py-1.5 rounded-lg"
                >
                  <Plus className="w-4 h-4" /> Adicionar
                </button>
              </div>
              <div className="space-y-2">
                {switches.map((sw) => (
                  <div
                    key={sw.id}
                    onClick={() => fetchSwitchDetail(sw.id)}
                    className={`p-4 rounded-xl border cursor-pointer transition ${
                      selectedSwitch?.id === sw.id
                        ? 'bg-slate-800/90 border-cyan-500/50'
                        : 'bg-slate-900 border-slate-800 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sm">{sw.name}</span>
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded-full border ${
                          sw.status === 'online'
                            ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30'
                            : 'bg-slate-800 text-slate-400 border-slate-700'
                        }`}
                      >
                        {sw.status}
                      </span>
                    </div>
                    <div className="text-xs text-slate-400 mt-1 flex items-center justify-between">
                      <span>{sw.ip_address} • {sw.protocol.toUpperCase()}</span>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleCollect(sw.id);
                        }}
                        disabled={collectingId === sw.id}
                        className="text-cyan-400 hover:text-cyan-300 flex items-center gap-1"
                      >
                        <RefreshCw className={`w-3.5 h-3.5 ${collectingId === sw.id ? 'animate-spin' : ''}`} />
                        Coletar
                      </button>
                    </div>
                  </div>
                ))}
                {switches.length === 0 && (
                  <p className="text-sm text-slate-500 text-center py-8 border border-dashed border-slate-800 rounded-xl">
                    Nenhum switch cadastrado.
                  </p>
                )}
              </div>
            </div>

            {/* Switch Details */}
            <div className="lg:col-span-2">
              {selectedSwitch ? (
                <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
                  <div className="flex items-center justify-between border-b border-slate-800 pb-4">
                    <div>
                      <h2 className="text-lg font-bold">{selectedSwitch.name}</h2>
                      <p className="text-xs text-slate-400">
                        {selectedSwitch.ip_address} • {selectedSwitch.vendor} • {selectedSwitch.protocol.toUpperCase()}:{selectedSwitch.port}
                      </p>
                    </div>
                    <div className="flex gap-2">
                      {['ports', 'vlans', 'macs'].map((t) => (
                        <button
                          key={t}
                          onClick={() => setSwitchDetailTab(t)}
                          className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize ${
                            switchDetailTab === t ? 'bg-cyan-600 text-white' : 'bg-slate-800 text-slate-400'
                          }`}
                        >
                          {t === 'ports' ? `Portas (${selectedSwitch.ports?.length || 0})` : t === 'vlans' ? `VLANs (${selectedSwitch.vlans?.length || 0})` : `MACs (${selectedSwitch.mac_entries?.length || 0})`}
                        </button>
                      ))}
                    </div>
                  </div>

                  {switchDetailTab === 'ports' && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="py-2 pr-3">Porta</th>
                            <th className="py-2 pr-3">Descrição</th>
                            <th className="py-2 pr-3">Status</th>
                            <th className="py-2 pr-3">Tipo / VLAN</th>
                            <th className="py-2">Uplink / Vizinho</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {selectedSwitch.ports?.map((p) => (
                            <tr key={p.id} className="hover:bg-slate-800/40">
                              <td className="py-2 pr-3 font-mono font-medium">{p.name}</td>
                              <td className="py-2 pr-3 text-slate-300">{p.description || '-'}</td>
                              <td className="py-2 pr-3">
                                <span className={`px-2 py-0.5 rounded text-[11px] ${p.status === 'up' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>
                                  {p.status}
                                </span>
                              </td>
                              <td className="py-2 pr-3">{p.port_type === 'trunk' ? 'Trunk' : `VLAN ${p.native_vlan || '-'}`}</td>
                              <td className="py-2">
                                {p.is_uplink ? (
                                  <span className="inline-flex items-center gap-1 text-cyan-300 bg-cyan-500/10 px-2 py-0.5 rounded">
                                    <Wifi className="w-3 h-3" />
                                    {p.uplink_remote_device ? `${p.uplink_remote_device} (${p.uplink_remote_port})` : 'Uplink'}
                                  </span>
                                ) : '-'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {switchDetailTab === 'vlans' && (
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                      {selectedSwitch.vlans?.map((v) => (
                        <div key={v.id} className="p-3 rounded-lg bg-slate-800/50 border border-slate-800">
                          <div className="text-xs text-cyan-400 font-mono">VLAN {v.vlan_id}</div>
                          <div className="text-sm font-medium mt-0.5">{v.name}</div>
                        </div>
                      ))}
                    </div>
                  )}

                  {switchDetailTab === 'macs' && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="py-2 pr-3">MAC Address</th>
                            <th className="py-2 pr-3">VLAN</th>
                            <th className="py-2 pr-3">Porta</th>
                            <th className="py-2">Tipo</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {selectedSwitch.mac_entries?.map((m) => (
                            <tr key={m.id}>
                              <td className="py-2 pr-3 font-mono">{m.mac_address}</td>
                              <td className="py-2 pr-3">{m.vlan_id ?? '-'}</td>
                              <td className="py-2 pr-3 font-mono">{m.port_name}</td>
                              <td className="py-2 text-slate-400">{m.entry_type}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              ) : (
                <div className="h-full flex items-center justify-center text-slate-500 border border-dashed border-slate-800 rounded-xl p-12">
                  Selecione um switch ao lado para visualizar portas, uplinks, VLANs e MACs.
                </div>
              )}
            </div>
          </div>
        )}

        {tab === 'macs' && (
          <div className="space-y-4">
            <form onSubmit={handleMacSearch} className="flex gap-2">
              <input
                value={macQuery}
                onChange={(e) => setMacQuery(e.target.value)}
                placeholder="Buscar MAC address (ex: aabb.ccdd ou 00:11:22)..."
                className="flex-1 bg-slate-900 border border-slate-800 rounded-lg px-4 py-2 text-sm"
              />
              <button type="submit" className="bg-cyan-600 hover:bg-cyan-500 px-4 py-2 rounded-lg text-sm font-medium">
                Buscar
              </button>
            </form>
            <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800/50 text-slate-400">
                  <tr>
                    <th className="p-3">Switch</th>
                    <th className="p-3">IP</th>
                    <th className="p-3">MAC</th>
                    <th className="p-3">VLAN</th>
                    <th className="p-3">Porta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {macResults.map((r, i) => (
                    <tr key={i}>
                      <td className="p-3 font-medium">{r.switch_name}</td>
                      <td className="p-3 text-slate-400">{r.switch_ip}</td>
                      <td className="p-3 font-mono text-cyan-300">{r.mac_address}</td>
                      <td className="p-3">{r.vlan_id ?? '-'}</td>
                      <td className="p-3 font-mono">{r.port_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'syslogs' && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <input
                  value={syslogSearch}
                  onChange={(e) => setSyslogSearch(e.target.value)}
                  placeholder="Filtrar mensagens..."
                  className="bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 text-sm"
                />
                <button onClick={fetchSyslogs} className="bg-slate-800 hover:bg-slate-700 px-3 py-1.5 rounded-lg text-sm">
                  Atualizar
                </button>
              </div>
              <label className="flex items-center gap-2 bg-cyan-600 hover:bg-cyan-500 px-3 py-1.5 rounded-lg text-sm font-medium cursor-pointer">
                <Upload className="w-4 h-4" />
                Importar .log
                <input type="file" accept=".log,.txt" onChange={handleSyslogUpload} className="hidden" />
              </label>
            </div>

            {syslogStats && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="bg-slate-900 border border-slate-800 p-3 rounded-xl">
                  <div className="text-xs text-slate-400">Total de Eventos</div>
                  <div className="text-xl font-bold mt-1">{syslogStats.total}</div>
                </div>
                {Object.entries(syslogStats.by_severity).slice(0, 3).map(([sev, cnt]) => (
                  <div key={sev} className="bg-slate-900 border border-slate-800 p-3 rounded-xl">
                    <div className="text-xs text-slate-400">{sev}</div>
                    <div className="text-xl font-bold mt-1">{cnt}</div>
                  </div>
                ))}
              </div>
            )}

            <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-800/50 text-slate-400">
                  <tr>
                    <th className="p-3">Severidade</th>
                    <th className="p-3">Origem</th>
                    <th className="p-3">Mnemonic</th>
                    <th className="p-3">Mensagem</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {syslogs.map((l) => (
                    <tr key={l.id}>
                      <td className="p-3">
                        <span className={`px-2 py-0.5 rounded border text-[11px] ${sevColor(l.severity_label)}`}>
                          {l.severity_label}
                        </span>
                      </td>
                      <td className="p-3 font-mono text-slate-300">{l.source_ip}</td>
                      <td className="p-3 font-mono text-cyan-300">{l.mnemonic || '-'}</td>
                      <td className="p-3 text-slate-200">{l.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>

      {/* Add Switch Modal */}
      {showAddModal && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center p-4 z-50">
          <form onSubmit={handleAddSwitch} className="bg-slate-900 border border-slate-800 rounded-xl p-6 w-full max-w-md space-y-3">
            <h3 className="text-base font-bold">Adicionar Switch</h3>
            <input required placeholder="Nome (ex: SW-CORE-01)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm" />
            <input required placeholder="IP (ex: 10.0.0.1)" value={form.ip_address} onChange={(e) => setForm({ ...form, ip_address: e.target.value })} className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm" />
            <div className="grid grid-cols-2 gap-2">
              <select value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm">
                <option value="cisco_ios">Cisco IOS / IOS-XE</option>
                <option value="cisco_nxos">Cisco NX-OS</option>
                <option value="dell_os10">Dell OS10</option>
                <option value="extreme_exos">Extreme EXOS</option>
                <option value="juniper_junos">Juniper Junos</option>
              </select>
              <select
                value={form.protocol}
                onChange={(e) => setForm({ ...form, protocol: e.target.value, port: e.target.value === 'telnet' ? 23 : 22 })}
                className="bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm"
              >
                <option value="ssh">SSH (22)</option>
                <option value="telnet">Telnet (23)</option>
              </select>
            </div>
            <input required placeholder="Usuário" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm" />
            <input required type="password" placeholder="Senha" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm" />
            <input type="password" placeholder="Enable Secret (opcional)" value={form.enable_secret} onChange={(e) => setForm({ ...form, enable_secret: e.target.value })} className="w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-sm" />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowAddModal(false)} className="px-4 py-2 rounded-lg text-sm bg-slate-800">Cancelar</button>
              <button type="submit" className="px-4 py-2 rounded-lg text-sm bg-cyan-600 hover:bg-cyan-500 font-medium">Salvar</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
