import React, { useEffect, useState } from 'react';
import {
  Activity,
  Building2,
  GitBranch,
  Lock,
  LogOut,
  MapPin,
  Network,
  Plus,
  RefreshCw,
  Search,
  Server,
  Shield,
  Terminal,
  Trash2,
  TrendingUp,
  Upload,
  User as UserIcon,
  Wifi,
} from 'lucide-react';

const API = '/api';

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('nt_token') || '');
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem('nt_user');
    return saved ? JSON.parse(saved) : null;
  });

  const [loginForm, setLoginForm] = useState({ username: '', password: '' });
  const [loginError, setLoginError] = useState('');

  const [tab, setTab] = useState('status');
  const [sites, setSites] = useState([]);
  const [selectedSiteId, setSelectedSiteId] = useState('all');
  const [switches, setSwitches] = useState([]);
  const [statusSummary, setStatusSummary] = useState([]);
  const [pollingActive, setPollingActive] = useState(true);
  const [lastPoll, setLastPoll] = useState(null);

  const [selectedSwitch, setSelectedSwitch] = useState(null);
  const [switchDetailTab, setSwitchDetailTab] = useState('ports');
  const [collectingId, setCollectingId] = useState(null);
  const [showAddSwitch, setShowAddSwitch] = useState(false);
  const [showAddSite, setShowAddSite] = useState(false);

  const [topology, setTopology] = useState({ nodes: [], edges: [] });
  const [insights, setInsights] = useState({ avg_latency_ms: 0, avg_packet_loss_pct: 0, avg_cpu_pct: 0, series: [] });
  const [insightsSwitchId, setInsightsSwitchId] = useState('');
  const [macQuery, setMacQuery] = useState('');
  const [macResults, setMacResults] = useState([]);
  const [syslogs, setSyslogs] = useState([]);
  const [syslogStats, setSyslogStats] = useState(null);
  const [syslogSearch, setSyslogSearch] = useState('');

  const [form, setForm] = useState({
    name: '',
    ip_address: '',
    site_id: '',
    vendor: 'cisco_ios',
    model: '',
    image_url: '',
    protocol: 'ssh',
    port: 22,
    username: '',
    password: '',
    enable_secret: '',
  });
  const [siteForm, setSiteForm] = useState({ name: '', description: '', color: '#10b981' });

  const isAdmin = user?.role === 'admin';

  const authFetch = async (url, options = {}) => {
    const res = await fetch(url, {
      ...options,
      headers: {
        ...(options.headers || {}),
        Authorization: `Bearer ${token}`,
      },
    });
    if (res.status === 401) {
      handleLogout();
    }
    return res;
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginError('');
    const res = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(loginForm),
    });
    if (!res.ok) {
      setLoginError('Usuário ou senha inválidos');
      return;
    }
    const data = await res.json();
    localStorage.setItem('nt_token', data.access_token);
    localStorage.setItem('nt_user', JSON.stringify(data.user));
    setToken(data.access_token);
    setUser(data.user);
  };

  const handleLogout = () => {
    localStorage.removeItem('nt_token');
    localStorage.removeItem('nt_user');
    setToken('');
    setUser(null);
  };

  const fetchSites = async () => {
    const res = await authFetch(`${API}/sites`);
    if (res.ok) setSites(await res.json());
  };

  const fetchSwitches = async () => {
    const q = selectedSiteId !== 'all' ? `?site_id=${selectedSiteId}` : '';
    const res = await authFetch(`${API}/switches${q}`);
    if (res.ok) setSwitches(await res.json());
  };

  const fetchStatusSummary = async () => {
    const res = await authFetch(`${API}/switches/status/summary`);
    if (res.ok) {
      setStatusSummary(await res.json());
      setLastPoll(new Date().toLocaleTimeString());
    }
  };

  const fetchTopology = async () => {
    const res = await authFetch(`${API}/switches/topology`);
    if (res.ok) setTopology(await res.json());
  };

  const fetchInsights = async (swId = insightsSwitchId) => {
    const q = swId ? `?days=7&switch_id=${swId}` : '?days=7';
    const res = await authFetch(`${API}/switches/insights${q}`);
    if (res.ok) setInsights(await res.json());
  };

  const fetchSwitchDetail = async (id) => {
    const res = await authFetch(`${API}/switches/${id}`);
    if (res.ok) setSelectedSwitch(await res.json());
  };

  const fetchSyslogs = async () => {
    const params = new URLSearchParams();
    if (syslogSearch) params.set('search', syslogSearch);
    const [logsRes, statsRes] = await Promise.all([
      authFetch(`${API}/syslogs?${params.toString()}`),
      authFetch(`${API}/syslogs/stats`),
    ]);
    if (logsRes.ok) setSyslogs(await logsRes.json());
    if (statsRes.ok) setSyslogStats(await statsRes.json());
  };

  useEffect(() => {
    if (!token) return;
    fetchSites();
    fetchSwitches();
    fetchStatusSummary();
    fetchTopology();
    fetchInsights();
    fetchSyslogs();
  }, [token]);

  useEffect(() => {
    if (!token) return;
    fetchSwitches();
  }, [selectedSiteId]);

  useEffect(() => {
    if (!token || !pollingActive) return;
    const timer = setInterval(() => {
      fetchStatusSummary();
    }, 15000);
    return () => clearInterval(timer);
  }, [token, pollingActive]);

  const handleAddSite = async (e) => {
    e.preventDefault();
    const res = await authFetch(`${API}/sites`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(siteForm),
    });
    if (res.ok) {
      setShowAddSite(false);
      setSiteForm({ name: '', description: '', color: '#10b981' });
      fetchSites();
    }
  };

  const handleAddSwitch = async (e) => {
    e.preventDefault();
    const payload = {
      ...form,
      site_id: form.site_id ? Number(form.site_id) : null,
    };
    const res = await authFetch(`${API}/switches`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      setShowAddSwitch(false);
      setForm({
        name: '',
        ip_address: '',
        site_id: '',
        vendor: 'cisco_ios',
        protocol: 'ssh',
        port: 22,
        username: '',
        password: '',
        enable_secret: '',
      });
      fetchSwitches();
      fetchStatusSummary();
    } else {
      alert('Erro ao cadastrar switch');
    }
  };

  const handleDeleteSwitch = async (id) => {
    if (!confirm('Remover este switch?')) return;
    const res = await authFetch(`${API}/switches/${id}`, { method: 'DELETE' });
    if (res.ok) {
      if (selectedSwitch?.id === id) setSelectedSwitch(null);
      fetchSwitches();
      fetchStatusSummary();
    }
  };

  const handleSeedDemo = async () => {
    const res = await authFetch(`${API}/switches/demo/seed`, { method: 'POST' });
    if (res.ok) {
      await fetchSwitches();
      await fetchStatusSummary();
      await fetchTopology();
    }
  };

  const handleCollect = async (id) => {
    setCollectingId(id);
    try {
      const res = await authFetch(`${API}/switches/${id}/collect`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        alert(`Erro na coleta: ${err.detail}`);
      } else {
        await fetchSwitches();
        await fetchStatusSummary();
        await fetchTopology();
        if (selectedSwitch?.id === id) await fetchSwitchDetail(id);
      }
    } finally {
      setCollectingId(null);
    }
  };

  const handleMacSearch = async (e) => {
    e.preventDefault();
    if (macQuery.trim().length < 2) return;
    const res = await authFetch(`${API}/switches/macs/search?q=${encodeURIComponent(macQuery)}`);
    if (res.ok) setMacResults(await res.json());
  };

  const handleSyslogUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const res = await authFetch(`${API}/syslogs/upload`, { method: 'POST', body: fd });
    if (res.ok) fetchSyslogs();
  };

  const sevColor = (label) => {
    if (['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(label)) return 'bg-rose-100 text-rose-700 border-rose-200';
    if (label === 'WARN') return 'bg-amber-100 text-amber-800 border-amber-200';
    return 'bg-emerald-100 text-emerald-800 border-emerald-200';
  };

  if (!token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-emerald-50 via-teal-50 to-mint-100 p-4">
        <div className="w-full max-w-md bg-white/90 backdrop-blur border border-emerald-200 rounded-3xl shadow-xl shadow-emerald-900/5 p-8 animate-view">
          <div className="flex flex-col items-center text-center mb-6">
            <div className="w-14 h-14 rounded-2xl bg-emerald-100 text-emerald-700 flex items-center justify-center mb-3 shadow-inner">
              <Network className="w-7 h-7" />
            </div>
            <h1 className="text-2xl font-bold text-emerald-950">NetTools Explorer</h1>
            <p className="text-xs text-emerald-700/80 mt-1">Documentação de Switches, Topologia & Syslog</p>
          </div>

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-emerald-900 mb-1">Usuário</label>
              <div className="relative">
                <UserIcon className="w-4 h-4 text-emerald-500 absolute left-3 top-3" />
                <input
                  required
                  value={loginForm.username}
                  onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })}
                  placeholder="admin ou analista"
                  className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-emerald-50/50 border border-emerald-200 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400 transition"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-emerald-900 mb-1">Senha</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-emerald-500 absolute left-3 top-3" />
                <input
                  required
                  type="password"
                  value={loginForm.password}
                  onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                  placeholder="••••••••"
                  className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-emerald-50/50 border border-emerald-200 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400 transition"
                />
              </div>
            </div>

            {loginError && <p className="text-xs text-rose-600 font-medium">{loginError}</p>}

            <button
              type="submit"
              className="w-full py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm shadow-md shadow-emerald-600/20 transition transform active:scale-[0.99]"
            >
              Entrar
            </button>
          </form>

          <div className="mt-6 pt-4 border-t border-emerald-100 text-[11px] text-emerald-700/80 space-y-1">
            <div className="font-semibold text-emerald-900">Perfis padrão para teste:</div>
            <div>• <strong>Admin</strong> (total): <code className="bg-emerald-100 px-1.5 py-0.5 rounded">admin / admin123</code></div>
            <div>• <strong>Analista</strong> (leitura/MAC/syslog): <code className="bg-emerald-100 px-1.5 py-0.5 rounded">analista / analista123</code></div>
          </div>
        </div>
      </div>
    );
  }

  const navItems = [
    { id: 'status', label: 'Status (Polling)', icon: Activity },
    { id: 'insights', label: 'Network Insights', icon: TrendingUp },
    { id: 'switches', label: 'Switches', icon: Server },
    { id: 'topology', label: 'Topologia', icon: GitBranch },
    { id: 'macs', label: 'Busca MAC', icon: Search },
    { id: 'syslogs', label: 'Syslogs', icon: Terminal },
  ];

  const onlineCount = statusSummary.filter((s) => s.status === 'online').length;
  const totalPorts = statusSummary.reduce((acc, s) => acc + s.total_ports, 0);
  const upPorts = statusSummary.reduce((acc, s) => acc + s.up_ports, 0);

  return (
    <div className="min-h-screen flex bg-emerald-50/60">
      {/* Sidebar */}
      <aside className="w-64 bg-white/90 backdrop-blur border-r border-emerald-200/80 flex flex-col justify-between p-4 shrink-0">
        <div>
          <div className="flex items-center gap-3 px-2 py-3 mb-6">
            <div className="w-10 h-10 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center">
              <Network className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-bold text-sm text-emerald-950 leading-tight">NetTools Explorer</h1>
              <span className="text-[11px] text-emerald-600 font-medium">Gestão de Rede</span>
            </div>
          </div>

          <nav className="space-y-1.5">
            {navItems.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-200 ${
                  tab === id
                    ? 'bg-emerald-100 text-emerald-900 shadow-sm translate-x-1'
                    : 'text-emerald-700/80 hover:bg-emerald-50 hover:text-emerald-900'
                }`}
              >
                <Icon className={`w-4 h-4 ${tab === id ? 'text-emerald-700' : 'text-emerald-500'}`} />
                {label}
              </button>
            ))}
          </nav>
        </div>

        <div className="pt-4 border-t border-emerald-100 space-y-3">
          <div className="px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-100 flex items-center gap-2.5">
            <Shield className="w-4 h-4 text-emerald-600 shrink-0" />
            <div className="min-w-0">
              <div className="text-xs font-semibold text-emerald-950 truncate">{user?.username}</div>
              <div className="text-[10px] uppercase tracking-wider text-emerald-600 font-bold">
                {isAdmin ? 'Administrador' : 'Analista (Leitura)'}
              </div>
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-rose-600 hover:bg-rose-50 transition"
          >
            <LogOut className="w-3.5 h-3.5" /> Sair
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 p-6 lg:p-8 overflow-y-auto">
        {tab === 'status' && (
          <div key="status" className="space-y-6 animate-view">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold text-emerald-950">Status & Polling</h2>
                <p className="text-xs text-emerald-700">
                  Monitoramento periódico dos switches • Última atualização: {lastPoll || '-'}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setPollingActive(!pollingActive)}
                  className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                    pollingActive
                      ? 'bg-emerald-100 text-emerald-800 border-emerald-300'
                      : 'bg-white text-slate-600 border-emerald-200'
                  }`}
                >
                  <span className={`w-2 h-2 rounded-full ${pollingActive ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
                  {pollingActive ? 'Polling Ativo (15s)' : 'Polling Pausado'}
                </button>
                <button
                  onClick={fetchStatusSummary}
                  className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold transition"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Atualizar
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Total de Switches</div>
                <div className="text-2xl font-bold text-emerald-950 mt-1">{statusSummary.length}</div>
              </div>
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Online</div>
                <div className="text-2xl font-bold text-emerald-600 mt-1">{onlineCount}</div>
              </div>
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Portas Ativas</div>
                <div className="text-2xl font-bold text-emerald-950 mt-1">{upPorts} / {totalPorts}</div>
              </div>
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Localidades</div>
                <div className="text-2xl font-bold text-emerald-950 mt-1">{sites.length}</div>
              </div>
            </div>

            <div className="bg-white border border-emerald-200/80 rounded-2xl shadow-sm overflow-hidden">
              <table className="w-full text-left text-xs">
                <thead className="bg-emerald-50/80 text-emerald-800 border-b border-emerald-100">
                  <tr>
                    <th className="p-3.5">Switch</th>
                    <th className="p-3.5">Localidade</th>
                    <th className="p-3.5">IP</th>
                    <th className="p-3.5">Status</th>
                    <th className="p-3.5">Portas Up</th>
                    <th className="p-3.5">Uplinks</th>
                    <th className="p-3.5">MACs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-emerald-100">
                  {statusSummary.map((s) => (
                    <tr key={s.id} className="hover:bg-emerald-50/50 transition">
                      <td className="p-3.5 font-semibold text-emerald-950">{s.name}</td>
                      <td className="p-3.5">
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-medium">
                          {s.site_name}
                        </span>
                      </td>
                      <td className="p-3.5 font-mono text-emerald-700">{s.ip_address}</td>
                      <td className="p-3.5">
                        <span className={`px-2.5 py-0.5 rounded-full font-medium ${s.status === 'online' ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>
                          {s.status}
                        </span>
                      </td>
                      <td className="p-3.5">{s.up_ports} / {s.total_ports}</td>
                      <td className="p-3.5">{s.uplinks}</td>
                      <td className="p-3.5">{s.macs}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'insights' && (
          <div key="insights" className="space-y-6 animate-view">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-bold text-emerald-950">Network Insights (Últimos 7 dias)</h2>
                <p className="text-xs text-emerald-700">Monitoramento contínuo de Ping (latência/perda) e desempenho de CPU</p>
              </div>
              <select
                value={insightsSwitchId}
                onChange={(e) => {
                  setInsightsSwitchId(e.target.value);
                  fetchInsights(e.target.value);
                }}
                className="bg-white border border-emerald-200 rounded-xl px-3.5 py-2 text-xs font-semibold text-emerald-900"
              >
                <option value="">Todos os Switches</option>
                {switches.map((sw) => (
                  <option key={sw.id} value={sw.id}>{sw.name} ({sw.ip_address})</option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Latência Média (Ping)</div>
                <div className="text-2xl font-bold text-emerald-950 mt-1">{insights.avg_latency_ms} ms</div>
              </div>
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Perda de Pacotes Média</div>
                <div className="text-2xl font-bold text-amber-600 mt-1">{insights.avg_packet_loss_pct}%</div>
              </div>
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm">
                <div className="text-xs text-emerald-600 font-medium">Uso Médio de CPU</div>
                <div className="text-2xl font-bold text-emerald-700 mt-1">{insights.avg_cpu_pct}%</div>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              {[
                { key: 'latency_ms', title: 'Latência (ms)', color: '#10b981', unit: 'ms' },
                { key: 'packet_loss_pct', title: 'Perda de Pacotes (%)', color: '#f59e0b', unit: '%' },
                { key: 'cpu_pct', title: 'Desempenho de CPU (%)', color: '#059669', unit: '%' },
              ].map((chart) => {
                const pts = insights.series || [];
                const maxVal = Math.max(...pts.map((p) => p[chart.key] || 0), 1);
                const poly = pts
                  .map((p, i) => {
                    const x = pts.length > 1 ? 20 + (i * 260) / (pts.length - 1) : 150;
                    const y = 110 - ((p[chart.key] || 0) / maxVal) * 85;
                    return `${x},${y}`;
                  })
                  .join(' ');
                return (
                  <div key={chart.key} className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm space-y-2">
                    <div className="text-sm font-bold text-emerald-950">{chart.title}</div>
                    {pts.length > 0 ? (
                      <svg viewBox="0 0 300 130" className="w-full h-36">
                        <polyline fill="none" stroke={chart.color} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" points={poly} />
                        {pts.map((p, i) => {
                          const x = pts.length > 1 ? 20 + (i * 260) / (pts.length - 1) : 150;
                          const y = 110 - ((p[chart.key] || 0) / maxVal) * 85;
                          return (
                            <g key={p.date}>
                              <circle cx={x} cy={y} r="4" fill={chart.color} />
                              <text x={x} y="126" textAnchor="middle" className="fill-emerald-700 text-[8px]">
                                {p.date.slice(5)}
                              </text>
                            </g>
                          );
                        })}
                      </svg>
                    ) : (
                      <div className="h-36 flex items-center justify-center text-xs text-emerald-600/70">Sem dados nos últimos 7 dias</div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {tab === 'switches' && (
          <div key="switches" className="space-y-5 animate-view">
            {/* Site / Location Filter Bar */}
            <div className="flex flex-wrap items-center justify-between gap-3 bg-white border border-emerald-200/80 p-3 rounded-2xl shadow-sm">
              <div className="flex flex-wrap items-center gap-2">
                <MapPin className="w-4 h-4 text-emerald-600 ml-1" />
                <button
                  onClick={() => setSelectedSiteId('all')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                    selectedSiteId === 'all' ? 'bg-emerald-600 text-white' : 'bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                  }`}
                >
                  Todas Localidades
                </button>
                {sites.map((site) => (
                  <button
                    key={site.id}
                    onClick={() => setSelectedSiteId(site.id)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition flex items-center gap-1.5 ${
                      selectedSiteId === site.id ? 'bg-emerald-600 text-white' : 'bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                    }`}
                  >
                    <Building2 className="w-3.5 h-3.5" />
                    {site.name}
                  </button>
                ))}
              </div>
              {isAdmin && (
                <div className="flex gap-2">
                  <button
                    onClick={() => setShowAddSite(true)}
                    className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-emerald-100 text-emerald-800 hover:bg-emerald-200 transition"
                  >
                    + Localidade
                  </button>
                  <button
                    onClick={() => setShowAddSwitch(true)}
                    className="px-3 py-1.5 rounded-xl text-xs font-semibold bg-emerald-600 text-white hover:bg-emerald-700 transition flex items-center gap-1"
                  >
                    <Plus className="w-3.5 h-3.5" /> Switch
                  </button>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="space-y-2.5">
                {switches.map((sw) => (
                  <div
                    key={sw.id}
                    onClick={() => fetchSwitchDetail(sw.id)}
                    className={`p-4 rounded-2xl border cursor-pointer transition-all duration-200 ${
                      selectedSwitch?.id === sw.id
                        ? 'bg-emerald-100/70 border-emerald-400 shadow-sm'
                        : 'bg-white border-emerald-200/80 hover:border-emerald-300'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-sm text-emerald-950">{sw.name}</span>
                      <span className={`text-[11px] px-2 py-0.5 rounded-full font-medium ${sw.status === 'online' ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>
                        {sw.status}
                      </span>
                    </div>
                    <div className="text-xs text-emerald-700 mt-1.5 flex items-center justify-between">
                      <span className="font-mono">{sw.ip_address} • {sw.protocol.toUpperCase()}</span>
                      {isAdmin && (
                        <div className="flex items-center gap-2">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleCollect(sw.id);
                            }}
                            disabled={collectingId === sw.id}
                            className="text-emerald-700 hover:text-emerald-900 flex items-center gap-1 font-medium"
                          >
                            <RefreshCw className={`w-3.5 h-3.5 ${collectingId === sw.id ? 'animate-spin' : ''}`} />
                            Coletar
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeleteSwitch(sw.id);
                            }}
                            className="text-rose-500 hover:text-rose-700"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
                {switches.length === 0 && (
                  <div className="text-xs text-emerald-700/70 text-center py-8 px-4 bg-white rounded-2xl border border-dashed border-emerald-200 space-y-3">
                    <div>Nenhum switch nesta localidade.</div>
                    {isAdmin && (
                      <button
                        onClick={handleSeedDemo}
                        className="px-3.5 py-2 rounded-xl bg-emerald-100 hover:bg-emerald-200 text-emerald-900 font-semibold transition"
                      >
                        Carregar Demo Enterprise
                      </button>
                    )}
                  </div>
                )}
              </div>

              <div className="lg:col-span-2">
                {selectedSwitch ? (
                  <div className="bg-white border border-emerald-200/80 rounded-2xl p-5 shadow-sm space-y-4 animate-view">
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-emerald-100 pb-4">
                      <div>
                        <h3 className="text-lg font-bold text-emerald-950">{selectedSwitch.name}</h3>
                        <p className="text-xs text-emerald-700">
                          {selectedSwitch.ip_address} • {selectedSwitch.vendor} • {selectedSwitch.protocol.toUpperCase()}:{selectedSwitch.port}
                        </p>
                      </div>
                      <div className="flex gap-1.5">
                        {['ports', 'vlans', 'macs'].map((t) => (
                          <button
                            key={t}
                            onClick={() => setSwitchDetailTab(t)}
                            className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                              switchDetailTab === t ? 'bg-emerald-600 text-white' : 'bg-emerald-50 text-emerald-800 hover:bg-emerald-100'
                            }`}
                          >
                            {t === 'ports' ? `Portas (${selectedSwitch.ports?.length || 0})` : t === 'vlans' ? `VLANs (${selectedSwitch.vlans?.length || 0})` : `MACs (${selectedSwitch.mac_entries?.length || 0})`}
                          </button>
                        ))}
                      </div>
                    </div>

                    {switchDetailTab === 'ports' && (
                      <div className="space-y-4">
                        {/* Hardware Model & Visual Front-Panel LEDs */}
                        <div className="bg-emerald-950 text-emerald-50 rounded-2xl p-4 space-y-3 shadow-inner">
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div>
                              <div className="text-[11px] uppercase tracking-wider text-emerald-300 font-semibold">
                                Painel Frontal • {selectedSwitch.model || selectedSwitch.vendor}
                              </div>
                              <div className="text-xs text-emerald-200/80">
                                Verde: Conectada • Azul/Ciano: Uplink • Cinza: Desconectada
                              </div>
                            </div>
                            {selectedSwitch.image_url && (
                              <img
                                src={selectedSwitch.image_url}
                                alt={selectedSwitch.model || selectedSwitch.name}
                                className="h-12 rounded-lg border border-emerald-700 object-contain bg-white/90 px-2"
                              />
                            )}
                          </div>
                          <div className="grid grid-cols-6 sm:grid-cols-12 gap-1.5 pt-1">
                            {selectedSwitch.ports?.map((p, idx) => (
                              <div
                                key={p.id}
                                title={`${p.name} | ${p.status.toUpperCase()} | ${p.description || 'Sem descrição'}${p.is_uplink ? ' | UPLINK' : ''}`}
                                className={`h-8 rounded-md border flex flex-col items-center justify-center text-[10px] font-mono transition transform hover:scale-105 cursor-default ${
                                  p.is_uplink && p.status === 'up'
                                    ? 'bg-cyan-500/30 border-cyan-400 text-cyan-200'
                                    : p.status === 'up'
                                    ? 'bg-emerald-500/30 border-emerald-400 text-emerald-200'
                                    : 'bg-slate-800/80 border-slate-700 text-slate-500'
                                }`}
                              >
                                <span className={`w-1.5 h-1.5 rounded-full mb-0.5 ${p.is_uplink ? 'bg-cyan-300' : p.status === 'up' ? 'bg-emerald-400' : 'bg-slate-600'}`} />
                                {idx + 1}
                              </div>
                            ))}
                          </div>
                        </div>

                        <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead className="text-emerald-700 border-b border-emerald-100">
                            <tr>
                              <th className="py-2 pr-3">Porta</th>
                              <th className="py-2 pr-3">Descrição</th>
                              <th className="py-2 pr-3">Status</th>
                              <th className="py-2 pr-3">Tipo / VLAN</th>
                              <th className="py-2">Uplink / Vizinho</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-emerald-50">
                            {selectedSwitch.ports?.map((p) => (
                              <tr key={p.id} className="hover:bg-emerald-50/50">
                                <td className="py-2 pr-3 font-mono font-semibold text-emerald-950">{p.name}</td>
                                <td className="py-2 pr-3 text-emerald-800">{p.description || '-'}</td>
                                <td className="py-2 pr-3">
                                  <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${p.status === 'up' ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500'}`}>
                                    {p.status}
                                  </span>
                                </td>
                                <td className="py-2 pr-3">{p.port_type === 'trunk' ? 'Trunk' : `VLAN ${p.native_vlan || '-'}`}</td>
                                <td className="py-2">
                                  {p.is_uplink ? (
                                    <span className="inline-flex items-center gap-1 text-emerald-800 bg-emerald-100 px-2 py-0.5 rounded-full font-medium">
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
                      </div>
                    )}

                    {switchDetailTab === 'vlans' && (
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                        {selectedSwitch.vlans?.map((v) => (
                          <div key={v.id} className="p-3 rounded-xl bg-emerald-50/70 border border-emerald-100">
                            <div className="text-xs text-emerald-600 font-mono font-bold">VLAN {v.vlan_id}</div>
                            <div className="text-sm font-semibold text-emerald-950 mt-0.5">{v.name}</div>
                          </div>
                        ))}
                      </div>
                    )}

                    {switchDetailTab === 'macs' && (
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead className="text-emerald-700 border-b border-emerald-100">
                            <tr>
                              <th className="py-2 pr-3">MAC Address</th>
                              <th className="py-2 pr-3">VLAN</th>
                              <th className="py-2 pr-3">Porta</th>
                              <th className="py-2">Tipo</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-emerald-50">
                            {selectedSwitch.mac_entries?.map((m) => (
                              <tr key={m.id}>
                                <td className="py-2 pr-3 font-mono font-medium">{m.mac_address}</td>
                                <td className="py-2 pr-3">{m.vlan_id ?? '-'}</td>
                                <td className="py-2 pr-3 font-mono">{m.port_name}</td>
                                <td className="py-2 text-emerald-700">{m.entry_type}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="h-64 flex items-center justify-center text-sm text-emerald-700/70 bg-white border border-dashed border-emerald-200 rounded-2xl">
                    Selecione um switch para visualizar portas, uplinks, VLANs e MACs.
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {tab === 'topology' && (
          <div key="topology" className="space-y-6 animate-view">
            <div>
              <h2 className="text-xl font-bold text-emerald-950">Topologia & Uplinks</h2>
              <p className="text-xs text-emerald-700">Mapeamento automático de vizinhos CDP/LLDP e links de uplink</p>
            </div>

            {/* Interactive SVG Topology Graph */}
            {topology.nodes.length > 0 && (
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm overflow-x-auto">
                <svg viewBox="0 0 800 280" className="w-full h-64">
                  {topology.nodes.map((node, i) => {
                    const cols = Math.max(topology.nodes.length, 1);
                    const x = 100 + (i * 600) / Math.max(cols - 1, 1);
                    const y = i === 0 ? 70 : 210;
                    const coreX = 100;
                    const coreY = 70;
                    return (
                      <g key={node.id}>
                        {i > 0 && (
                          <line
                            x1={x}
                            y1={y}
                            x2={coreX}
                            y2={coreY}
                            stroke="#34d399"
                            strokeWidth="2.5"
                            strokeDasharray="6 4"
                          />
                        )}
                        <rect
                          x={x - 75}
                          y={y - 26}
                          width="150"
                          height="52"
                          rx="14"
                          fill="#ecfdf5"
                          stroke="#10b981"
                          strokeWidth="2"
                        />
                        <text x={x} y={y - 4} textAnchor="middle" className="fill-emerald-950 text-[11px] font-bold">
                          {node.name}
                        </text>
                        <text x={x} y={y + 13} textAnchor="middle" className="fill-emerald-700 text-[10px] font-mono">
                          {node.ip_address} • {node.site_name}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            )}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {topology.nodes.map((node) => {
                const nodeEdges = topology.edges.filter((e) => e.source_id === node.id);
                return (
                  <div key={node.id} className="bg-white border border-emerald-200/80 rounded-2xl p-4 shadow-sm space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="font-bold text-sm text-emerald-950">{node.name}</div>
                        <div className="text-xs font-mono text-emerald-600">{node.ip_address}</div>
                      </div>
                      <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold">
                        {node.site_name}
                      </span>
                    </div>
                    <div className="space-y-1.5 pt-2 border-t border-emerald-100">
                      <div className="text-[11px] font-semibold uppercase text-emerald-600">Conexões / Uplinks</div>
                      {nodeEdges.length > 0 ? (
                        nodeEdges.map((edge, idx) => (
                          <div key={idx} className="text-xs bg-emerald-50/80 border border-emerald-100 rounded-xl px-3 py-2 flex items-center justify-between">
                            <span className="font-mono font-semibold text-emerald-900">{edge.local_port}</span>
                            <span className="text-emerald-600">→</span>
                            <span className="font-medium text-emerald-950 truncate max-w-[140px]">
                              {edge.target_device} ({edge.remote_port})
                            </span>
                          </div>
                        ))
                      ) : (
                        <div className="text-xs text-emerald-600/70 italic">Nenhum uplink mapeado</div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {tab === 'macs' && (
          <div key="macs" className="space-y-4 animate-view">
            <h2 className="text-xl font-bold text-emerald-950">Busca Global de MAC</h2>
            <form onSubmit={handleMacSearch} className="flex gap-2">
              <input
                value={macQuery}
                onChange={(e) => setMacQuery(e.target.value)}
                placeholder="Digite parte do MAC address (ex: 0011.2233 ou aa:bb)..."
                className="flex-1 bg-white border border-emerald-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
              />
              <button type="submit" className="bg-emerald-600 hover:bg-emerald-700 text-white px-5 py-2.5 rounded-xl text-sm font-semibold transition">
                Buscar
              </button>
            </form>
            <div className="bg-white border border-emerald-200/80 rounded-2xl shadow-sm overflow-hidden">
              <table className="w-full text-left text-xs">
                <thead className="bg-emerald-50 text-emerald-800">
                  <tr>
                    <th className="p-3.5">Switch</th>
                    <th className="p-3.5">IP</th>
                    <th className="p-3.5">MAC</th>
                    <th className="p-3.5">VLAN</th>
                    <th className="p-3.5">Porta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-emerald-100">
                  {macResults.map((r, i) => (
                    <tr key={i} className="hover:bg-emerald-50/50">
                      <td className="p-3.5 font-semibold">{r.switch_name}</td>
                      <td className="p-3.5 text-emerald-700 font-mono">{r.switch_ip}</td>
                      <td className="p-3.5 font-mono text-emerald-900 font-semibold">{r.mac_address}</td>
                      <td className="p-3.5">{r.vlan_id ?? '-'}</td>
                      <td className="p-3.5 font-mono">{r.port_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'syslogs' && (
          <div key="syslogs" className="space-y-4 animate-view">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <input
                  value={syslogSearch}
                  onChange={(e) => setSyslogSearch(e.target.value)}
                  placeholder="Filtrar mensagens..."
                  className="bg-white border border-emerald-200 rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
                />
                <button onClick={fetchSyslogs} className="bg-emerald-100 hover:bg-emerald-200 text-emerald-900 px-3.5 py-2 rounded-xl text-sm font-medium transition">
                  Atualizar
                </button>
              </div>
              {isAdmin && (
                <label className="flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 rounded-xl text-sm font-semibold cursor-pointer transition">
                  <Upload className="w-4 h-4" />
                  Importar .log
                  <input type="file" accept=".log,.txt" onChange={handleSyslogUpload} className="hidden" />
                </label>
              )}
            </div>

            {syslogStats && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="bg-white border border-emerald-200/80 p-4 rounded-2xl shadow-sm">
                  <div className="text-xs text-emerald-600 font-medium">Total de Eventos</div>
                  <div className="text-2xl font-bold text-emerald-950 mt-1">{syslogStats.total}</div>
                </div>
                {Object.entries(syslogStats.by_severity).slice(0, 3).map(([sev, cnt]) => (
                  <div key={sev} className="bg-white border border-emerald-200/80 p-4 rounded-2xl shadow-sm">
                    <div className="text-xs text-emerald-600 font-medium">{sev}</div>
                    <div className="text-2xl font-bold text-emerald-950 mt-1">{cnt}</div>
                  </div>
                ))}
              </div>
            )}

            <div className="bg-white border border-emerald-200/80 rounded-2xl shadow-sm overflow-hidden">
              <table className="w-full text-left text-xs">
                <thead className="bg-emerald-50 text-emerald-800">
                  <tr>
                    <th className="p-3.5">Severidade</th>
                    <th className="p-3.5">Origem</th>
                    <th className="p-3.5">Mnemonic</th>
                    <th className="p-3.5">Mensagem</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-emerald-100">
                  {syslogs.map((l) => (
                    <tr key={l.id} className="hover:bg-emerald-50/50">
                      <td className="p-3.5">
                        <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${sevColor(l.severity_label)}`}>
                          {l.severity_label}
                        </span>
                      </td>
                      <td className="p-3.5 font-mono text-emerald-800">{l.source_ip}</td>
                      <td className="p-3.5 font-mono text-emerald-700 font-semibold">{l.mnemonic || '-'}</td>
                      <td className="p-3.5 text-emerald-950">{l.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>

      {/* Modal: Add Site */}
      {showAddSite && (
        <div className="fixed inset-0 bg-emerald-950/30 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <form onSubmit={handleAddSite} className="bg-white border border-emerald-200 rounded-2xl p-6 w-full max-w-sm space-y-3 shadow-xl animate-view">
            <h3 className="text-base font-bold text-emerald-950">Nova Localidade / Finalidade</h3>
            <input required placeholder="Nome (ex: Hospital, Clínica X)" value={siteForm.name} onChange={(e) => setSiteForm({ ...siteForm, name: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <input placeholder="Descrição (opcional)" value={siteForm.description} onChange={(e) => setSiteForm({ ...siteForm, description: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowAddSite(false)} className="px-4 py-2 rounded-xl text-sm bg-emerald-50 text-emerald-800">Cancelar</button>
              <button type="submit" className="px-4 py-2 rounded-xl text-sm bg-emerald-600 text-white font-semibold">Salvar</button>
            </div>
          </form>
        </div>
      )}

      {/* Modal: Add Switch */}
      {showAddSwitch && (
        <div className="fixed inset-0 bg-emerald-950/30 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <form onSubmit={handleAddSwitch} className="bg-white border border-emerald-200 rounded-2xl p-6 w-full max-w-md space-y-3 shadow-xl animate-view">
            <h3 className="text-base font-bold text-emerald-950">Adicionar Switch</h3>
            <input required placeholder="Nome (ex: SW-HOSP-01)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <input required placeholder="IP (ex: 10.0.0.1)" value={form.ip_address} onChange={(e) => setForm({ ...form, ip_address: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <div className="grid grid-cols-2 gap-2">
              <input placeholder="Modelo (ex: Catalyst 9300)" value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} className="bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
              <input placeholder="URL da Imagem (opcional)" value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} className="bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            </div>
            <select value={form.site_id} onChange={(e) => setForm({ ...form, site_id: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm">
              <option value="">Selecione a Localidade...</option>
              {sites.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <select value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} className="bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm">
                <option value="cisco_ios">Cisco IOS / IOS-XE</option>
                <option value="cisco_nxos">Cisco NX-OS</option>
                <option value="dell_os10">Dell OS10</option>
                <option value="extreme_exos">Extreme EXOS</option>
                <option value="juniper_junos">Juniper Junos</option>
              </select>
              <select
                value={form.protocol}
                onChange={(e) => setForm({ ...form, protocol: e.target.value, port: e.target.value === 'telnet' ? 23 : 22 })}
                className="bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm"
              >
                <option value="ssh">SSH (22)</option>
                <option value="telnet">Telnet (23)</option>
              </select>
            </div>
            <input required placeholder="Usuário" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <input required type="password" placeholder="Senha" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <input type="password" placeholder="Enable Secret (opcional)" value={form.enable_secret} onChange={(e) => setForm({ ...form, enable_secret: e.target.value })} className="w-full bg-emerald-50/50 border border-emerald-200 rounded-xl px-3 py-2 text-sm" />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowAddSwitch(false)} className="px-4 py-2 rounded-xl text-sm bg-emerald-50 text-emerald-800">Cancelar</button>
              <button type="submit" className="px-4 py-2 rounded-xl text-sm bg-emerald-600 text-white font-semibold">Salvar</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
