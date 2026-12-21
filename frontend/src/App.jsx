import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Bell,
  Box,
  Building2,
  CheckCircle2,
  Clock,
  Crown,
  FileDiff,
  GitBranch,
  HardDrive,
  History,
  Image as ImageIcon,
  Link2,
  Lock,
  LogOut,
  Map,
  MapPin,
  Monitor,
  Moon,
  Network,
  Phone,
  Plus,
  RefreshCw,
  Router,
  ScrollText,
  Search,
  Server,
  Shield,
  Sun,
  Terminal,
  Trash2,
  Pencil,
  Copy,
  TrendingUp,
  Upload,
  User as UserIcon,
  UserCog,
  Wifi,
  X,
  XCircle,
} from 'lucide-react';

const API = '/api';

// ---------- Small shared UI helpers ----------

const BTN = {
  primary:
    'inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm shadow-emerald-600/20 transition active:scale-[0.98] disabled:opacity-50 disabled:pointer-events-none',
  secondary:
    'inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-50 dark:bg-emerald-500/10 hover:bg-emerald-100 dark:hover:bg-emerald-500/20 text-emerald-800 dark:text-emerald-300 text-xs font-semibold border border-emerald-200 dark:border-emerald-500/30 transition active:scale-[0.98] disabled:opacity-50 disabled:pointer-events-none',
  ghost:
    'inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 text-xs font-semibold border border-slate-200 dark:border-slate-700 transition disabled:opacity-50 disabled:pointer-events-none',
  danger:
    'inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-rose-50 hover:bg-rose-100 dark:hover:bg-rose-500/10 dark:hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 text-xs font-semibold border border-rose-200 dark:border-rose-500/30 transition',
};

const CARD = 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-sm';

const MANUAL_NODE_ICONS = {
  switch: Server,
  phone: Phone,
  pc: Monitor,
  server: HardDrive,
  router: Router,
  ap: Wifi,
  generic: Box,
};

function PageHeader({ title, subtitle, children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 className="text-xl font-bold text-slate-900 dark:text-slate-50 tracking-tight">{title}</h2>
        {subtitle && <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">{subtitle}</p>}
      </div>
      {children && <div className="flex items-center gap-2">{children}</div>}
    </div>
  );
}

function StatPill({ label, value, accent = 'text-slate-900 dark:text-slate-50', icon: Icon }) {
  return (
    <div className={`${CARD} glass-card glow-ring p-4 relative overflow-hidden`}>
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11px] uppercase tracking-wide text-slate-400 dark:text-slate-500 font-semibold">{label}</div>
        {Icon && <Icon className={`w-3.5 h-3.5 flex-shrink-0 ${accent} opacity-70`} />}
      </div>
      <div className={`text-2xl font-bold mt-1.5 ${accent}`}>{value}</div>
    </div>
  );
}

// A horizontal ranking bar whose fill length is proportional to `value`/`max`,
// in the style of a top-consumers / top-ports leaderboard.
function RankBar({ label, value, max, suffix = '', color = 'bg-emerald-500' }) {
  const pct = max > 0 ? Math.max(4, Math.round((value / max) * 100)) : 0;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="font-mono text-slate-700 dark:text-slate-200 truncate">{label}</span>
        <span className="font-mono text-slate-500 dark:text-slate-400 flex-shrink-0 ml-2">
          {value}
          {suffix}
        </span>
      </div>
      <div className="h-1.5 rounded-full bg-slate-100 dark:bg-slate-700/60 overflow-hidden">
        <div className={`rank-bar-fill h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

// A circular "environment health" gauge, 0 (critical) to 100 (healthy).
function ScoreRing({ score, label }) {
  const clamped = Math.max(0, Math.min(100, score));
  const circumference = 2 * Math.PI * 42;
  const offset = circumference * (1 - clamped / 100);
  const color = clamped >= 80 ? '#10b981' : clamped >= 50 ? '#f59e0b' : '#f43f5e';
  return (
    <div className="flex items-center gap-4">
      <svg width="96" height="96" viewBox="0 0 96 96" className="flex-shrink-0 -rotate-90">
        <circle cx="48" cy="48" r="42" fill="none" stroke="currentColor" strokeWidth="8" className="text-slate-100 dark:text-slate-700/60" />
        <circle
          cx="48"
          cy="48"
          r="42"
          fill="none"
          stroke={color}
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 0.6s cubic-bezier(0.16,1,0.3,1)' }}
        />
        <text x="48" y="48" textAnchor="middle" dominantBaseline="middle" transform="rotate(90 48 48)" className="fill-slate-900 dark:fill-slate-50 font-bold" style={{ fontSize: '22px' }}>
          {clamped}
        </text>
      </svg>
      <div>
        <div className="text-[11px] uppercase tracking-wide text-slate-400 dark:text-slate-500 font-semibold">Postura do Ambiente</div>
        <div className="text-lg font-bold mt-0.5" style={{ color }}>
          {label}
        </div>
      </div>
    </div>
  );
}

function ThemeToggle({ theme, onToggle }) {
  const isDark = theme === 'dark';
  return (
    <button
      onClick={onToggle}
      className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 transition text-left"
      title={isDark ? 'Mudar para tema claro' : 'Mudar para tema escuro'}
    >
      {isDark ? <Moon className="w-4 h-4 text-slate-300 shrink-0" /> : <Sun className="w-4 h-4 text-amber-500 shrink-0" />}
      <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 flex-1">
        {isDark ? 'Tema Escuro' : 'Tema Claro'}
      </span>
      <span
        className={`relative w-8 h-4.5 rounded-full transition-colors ${isDark ? 'bg-emerald-600' : 'bg-slate-300'}`}
      >
        <span
          className={`absolute top-0.5 w-3.5 h-3.5 rounded-full bg-white shadow transition-transform ${
            isDark ? 'translate-x-4' : 'translate-x-0.5'
          }`}
        />
      </span>
    </button>
  );
}

function StatusDot({ online }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`w-2 h-2 rounded-full ${online ? 'bg-emerald-500' : 'bg-slate-400'}`} />
    </span>
  );
}

function ToastStack({ toasts, onDismiss }) {
  const tone = {
    success: { icon: CheckCircle2, cls: 'bg-emerald-600 text-white' },
    error: { icon: XCircle, cls: 'bg-rose-600 text-white' },
    warning: { icon: AlertTriangle, cls: 'bg-amber-500 text-white' },
    info: { icon: Bell, cls: 'bg-slate-800 text-white' },
  };
  return (
    <div className="fixed bottom-5 right-5 z-[100] flex flex-col gap-2 w-80 max-w-[90vw]">
      {toasts.map((t) => {
        const { icon: Icon, cls } = tone[t.type] || tone.info;
        return (
          <div
            key={t.id}
            className={`${cls} rounded-xl shadow-lg px-4 py-3 flex items-start gap-2.5 text-xs font-medium animate-view`}
          >
            <Icon className="w-4 h-4 shrink-0 mt-0.5" />
            <span className="flex-1 leading-snug">{t.message}</span>
            <button onClick={() => onDismiss(t.id)} className="opacity-70 hover:opacity-100 shrink-0">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('nt_token') || '');
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem('nt_user');
    return saved ? JSON.parse(saved) : null;
  });

  const [loginForm, setLoginForm] = useState({ username: '', password: '' });
  const [loginError, setLoginError] = useState('');

  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem('nt_theme');
    if (saved === 'dark' || saved === 'light') return saved;
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    localStorage.setItem('nt_theme', theme);
  }, [theme]);

  const toggleTheme = () => setTheme((t) => (t === 'dark' ? 'light' : 'dark'));

  const [tab, setTab] = useState('briefing');
  const [briefing, setBriefing] = useState(null);
  const [briefingLoading, setBriefingLoading] = useState(false);
  const [briefingHours, setBriefingHours] = useState(24);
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
  const [insights, setInsights] = useState({ avg_latency_ms: 0, avg_packet_loss_pct: 0, avg_cpu_pct: 0, has_cpu_support: true, latest: null, series: [] });
  const [insightsSwitchId, setInsightsSwitchId] = useState('');
  const [insightsDays, setInsightsDays] = useState(7);
  const [macQuery, setMacQuery] = useState('');
  const [macResults, setMacResults] = useState([]);
  const [syslogs, setSyslogs] = useState([]);
  const [syslogStats, setSyslogStats] = useState(null);
  const [syslogSearch, setSyslogSearch] = useState('');

  const [appLogs, setAppLogs] = useState([]);
  const [appLogsLevel, setAppLogsLevel] = useState('');
  const [selectedPort, setSelectedPort] = useState(null);
  const [portLiveDetail, setPortLiveDetail] = useState(null);
  const [portLiveDetailLoading, setPortLiveDetailLoading] = useState(false);
  const [portLiveDetailError, setPortLiveDetailError] = useState('');

  // Config versioning state
  const [configHistory, setConfigHistory] = useState([]);
  const [selectedConfigSnapshotId, setSelectedConfigSnapshotId] = useState(null);
  const [configDiff, setConfigDiff] = useState(null);
  const [configFullText, setConfigFullText] = useState(null);
  const [configViewMode, setConfigViewMode] = useState('diff'); // 'diff' | 'full'
  const [capturingConfig, setCapturingConfig] = useState(false);
  const [loadingConfigHistory, setLoadingConfigHistory] = useState(false);

  const [recentChanges, setRecentChanges] = useState([]);
  const [seenChangeIds, setSeenChangeIds] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('nt_seen_changes') || '[]');
    } catch {
      return [];
    }
  });
  const [showChangesPanel, setShowChangesPanel] = useState(false);
  const changesLoadedOnce = useRef(false);

  // Manual topology state
  const [manualDiagrams, setManualDiagrams] = useState([]);
  const [selectedDiagramId, setSelectedDiagramId] = useState(null);
  const [diagramDetail, setDiagramDetail] = useState(null);
  const [newDiagramName, setNewDiagramName] = useState('');
  const [addNodeForm, setAddNodeForm] = useState({ switch_id: '', label: '', icon: 'generic' });
  const [connectMode, setConnectMode] = useState(false);
  const [connectFromId, setConnectFromId] = useState(null);
  const [draggingNodeId, setDraggingNodeId] = useState(null);
  const manualCanvasRef = useRef(null);

  // User management state
  const [users, setUsers] = useState([]);
  const [newUserForm, setNewUserForm] = useState({ username: '', password: '', role: 'analyst' });

  const [toasts, setToasts] = useState([]);
  const pushToast = (message, type = 'info') => {
    const id = `${Date.now()}-${Math.random()}`;
    setToasts((t) => [...t, { id, message, type }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000);
  };
  const dismissToast = (id) => setToasts((t) => t.filter((x) => x.id !== id));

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
  const [switchModalMode, setSwitchModalMode] = useState('create'); // create | edit | clone
  const [editingSwitchId, setEditingSwitchId] = useState(null);
  const [cloneSource, setCloneSource] = useState(null);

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
      if (res.status === 429) {
        setLoginError('Muitas tentativas de login. Aguarde alguns minutos.');
      } else {
        setLoginError('Usuário ou senha inválidos');
      }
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

  const fetchInsights = async (swId = insightsSwitchId, days = insightsDays) => {
    const q = swId ? `?days=${days}&switch_id=${swId}` : `?days=${days}`;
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

  const openPortDetail = (port) => {
    setSelectedPort(port);
    setPortLiveDetail(null);
    setPortLiveDetailError('');
  };

  const closePortDetail = () => {
    setSelectedPort(null);
    setPortLiveDetail(null);
    setPortLiveDetailError('');
  };

  const fetchPortLiveDetail = async () => {
    if (!selectedSwitch || !selectedPort) return;
    setPortLiveDetailLoading(true);
    setPortLiveDetailError('');
    try {
      const res = await authFetch(`${API}/switches/${selectedSwitch.id}/ports/${selectedPort.id}/live-detail`);
      if (res.ok) {
        const data = await res.json();
        setPortLiveDetail(data.raw_output);
      } else {
        const err = await res.json().catch(() => ({}));
        setPortLiveDetailError(err.detail || 'Falha ao buscar detalhes ao vivo da porta.');
      }
    } catch {
      setPortLiveDetailError('Falha ao buscar detalhes ao vivo da porta.');
    } finally {
      setPortLiveDetailLoading(false);
    }
  };

  const fetchAppLogs = async (level = appLogsLevel) => {
    const params = new URLSearchParams();
    if (level) params.set('level', level);
    const res = await authFetch(`${API}/logs?${params.toString()}`);
    if (res.ok) setAppLogs(await res.json());
  };

  const [stpOverview, setStpOverview] = useState(null);
  const fetchStpOverview = async () => {
    const res = await authFetch(`${API}/switches/stp/overview`);
    if (res.ok) setStpOverview(await res.json());
  };

  const fetchBriefing = async (hours = briefingHours) => {
    setBriefingLoading(true);
    try {
      const res = await authFetch(`${API}/syslogs/briefing?hours=${hours}`);
      if (res.ok) setBriefing(await res.json());
    } finally {
      setBriefingLoading(false);
    }
  };

  // ---------- Config versioning ----------

  const loadConfigSnapshotViews = async (switchId, snapshotId) => {
    setConfigFullText(null);
    setConfigViewMode('diff');
    const res = await authFetch(`${API}/switches/${switchId}/config/diff/${snapshotId}`);
    if (res.ok) setConfigDiff(await res.json());
  };

  const fetchConfigHistory = async (switchId) => {
    setLoadingConfigHistory(true);
    try {
      const res = await authFetch(`${API}/switches/${switchId}/config/history`);
      if (res.ok) {
        const data = await res.json();
        setConfigHistory(data);
        if (data.length > 0) {
          setSelectedConfigSnapshotId(data[0].id);
          await loadConfigSnapshotViews(switchId, data[0].id);
        } else {
          setSelectedConfigSnapshotId(null);
          setConfigDiff(null);
          setConfigFullText(null);
        }
      }
    } finally {
      setLoadingConfigHistory(false);
    }
  };

  const handleSelectConfigSnapshot = (snapshotId) => {
    setSelectedConfigSnapshotId(snapshotId);
    loadConfigSnapshotViews(selectedSwitch.id, snapshotId);
  };

  const handleViewFullConfig = async () => {
    if (!selectedSwitch || !selectedConfigSnapshotId) return;
    setConfigViewMode('full');
    if (configFullText) return;
    const res = await authFetch(`${API}/switches/${selectedSwitch.id}/config/snapshots/${selectedConfigSnapshotId}`);
    if (res.ok) setConfigFullText((await res.json()).raw_config);
  };

  const handleCaptureConfig = async () => {
    if (!selectedSwitch) return;
    setCapturingConfig(true);
    try {
      const res = await authFetch(`${API}/switches/${selectedSwitch.id}/config/capture`, { method: 'POST' });
      if (res.ok) {
        pushToast(`Configuração de ${selectedSwitch.name} capturada com sucesso.`, 'success');
        await fetchConfigHistory(selectedSwitch.id);
        fetchRecentChanges();
      } else {
        const err = await res.json();
        pushToast(`Erro ao capturar configuração: ${err.detail}`, 'error');
      }
    } finally {
      setCapturingConfig(false);
    }
  };

  const fetchRecentChanges = async () => {
    const res = await authFetch(`${API}/switches/config-changes/recent?limit=20`);
    if (res.ok) {
      const data = await res.json();
      if (changesLoadedOnce.current) {
        const newOnes = data.filter((c) => !seenChangeIds.includes(c.snapshot_id));
        newOnes.forEach((c) =>
          pushToast(
            `Config. alterada em ${c.switch_name} (dia ${c.snapshot_date}): +${c.lines_added}/-${c.lines_removed} linhas`,
            'warning'
          )
        );
      }
      changesLoadedOnce.current = true;
      setRecentChanges(data);
    }
  };

  const openChangesPanel = () => {
    setShowChangesPanel((v) => !v);
    const ids = recentChanges.map((c) => c.snapshot_id);
    setSeenChangeIds(ids);
    localStorage.setItem('nt_seen_changes', JSON.stringify(ids));
  };

  const handleGotoChange = async (change) => {
    setShowChangesPanel(false);
    setTab('switches');
    await fetchSwitchDetail(change.switch_id);
    setSwitchDetailTab('config');
  };

  const unreadChangesCount = recentChanges.filter((c) => !seenChangeIds.includes(c.snapshot_id)).length;

  // ---------- Manual topology ----------

  const fetchManualDiagrams = async () => {
    const res = await authFetch(`${API}/manual-topology`);
    if (res.ok) setManualDiagrams(await res.json());
  };

  const fetchDiagramDetail = async (id) => {
    const res = await authFetch(`${API}/manual-topology/${id}`);
    if (res.ok) setDiagramDetail(await res.json());
  };

  const handleSelectDiagram = (id) => {
    setSelectedDiagramId(id);
    setConnectMode(false);
    setConnectFromId(null);
    fetchDiagramDetail(id);
  };

  const handleCreateDiagram = async (e) => {
    e.preventDefault();
    if (!newDiagramName.trim()) return;
    const res = await authFetch(`${API}/manual-topology`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: newDiagramName.trim() }),
    });
    if (res.ok) {
      const data = await res.json();
      setNewDiagramName('');
      await fetchManualDiagrams();
      handleSelectDiagram(data.id);
      pushToast('Topologia manual criada.', 'success');
    } else {
      pushToast('Erro ao criar topologia manual.', 'error');
    }
  };

  const handleDeleteDiagram = async (id) => {
    if (!confirm('Remover esta topologia manual, incluindo imagem, elementos e conexões?')) return;
    const res = await authFetch(`${API}/manual-topology/${id}`, { method: 'DELETE' });
    if (res.ok) {
      if (selectedDiagramId === id) {
        setSelectedDiagramId(null);
        setDiagramDetail(null);
      }
      fetchManualDiagrams();
      pushToast('Topologia manual removida.', 'success');
    }
  };

  const handleUploadBackground = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !selectedDiagramId) return;
    const fd = new FormData();
    fd.append('file', file);
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/background`, {
      method: 'POST',
      body: fd,
    });
    if (res.ok) {
      pushToast('Imagem de fundo atualizada.', 'success');
      fetchDiagramDetail(selectedDiagramId);
    } else {
      const err = await res.json().catch(() => ({}));
      pushToast(err.detail || 'Erro ao enviar imagem', 'error');
    }
  };

  const handleAddNode = async (e) => {
    e.preventDefault();
    if (!selectedDiagramId) return;
    const fromSwitch = addNodeForm.switch_id ? switches.find((s) => s.id === Number(addNodeForm.switch_id)) : null;
    const label = fromSwitch ? fromSwitch.name : addNodeForm.label.trim();
    if (!label) return;
    const payload = {
      switch_id: fromSwitch ? fromSwitch.id : null,
      label,
      icon: fromSwitch ? 'switch' : addNodeForm.icon,
      x: 50,
      y: 50,
    };
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/nodes`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      setAddNodeForm({ switch_id: '', label: '', icon: 'generic' });
      fetchDiagramDetail(selectedDiagramId);
    } else {
      pushToast('Erro ao adicionar elemento.', 'error');
    }
  };

  const handleUpdateNodePosition = async (nodeId, x, y) => {
    await authFetch(`${API}/manual-topology/${selectedDiagramId}/nodes/${nodeId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ x, y }),
    });
  };

  const handleDeleteNode = async (nodeId) => {
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/nodes/${nodeId}`, {
      method: 'DELETE',
    });
    if (res.ok) fetchDiagramDetail(selectedDiagramId);
  };

  const handleDeleteEdge = async (edgeId) => {
    const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/edges/${edgeId}`, {
      method: 'DELETE',
    });
    if (res.ok) fetchDiagramDetail(selectedDiagramId);
  };

  const handleNodePointerDown = (e, node) => {
    if (!isAdmin) return;
    e.stopPropagation();
    e.preventDefault();
    if (connectMode) {
      if (!connectFromId) {
        setConnectFromId(node.id);
      } else if (connectFromId !== node.id) {
        (async () => {
          const res = await authFetch(`${API}/manual-topology/${selectedDiagramId}/edges`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ from_node_id: connectFromId, to_node_id: node.id }),
          });
          if (res.ok) {
            fetchDiagramDetail(selectedDiagramId);
            pushToast('Conexão criada.', 'success');
          }
        })();
        setConnectFromId(null);
        setConnectMode(false);
      }
      return;
    }
    setDraggingNodeId(node.id);
  };

  const handleCanvasPointerMove = (e) => {
    if (!draggingNodeId || !manualCanvasRef.current) return;
    const rect = manualCanvasRef.current.getBoundingClientRect();
    const x = Math.min(100, Math.max(0, ((e.clientX - rect.left) / rect.width) * 100));
    const y = Math.min(100, Math.max(0, ((e.clientY - rect.top) / rect.height) * 100));
    setDiagramDetail((prev) =>
      prev ? { ...prev, nodes: prev.nodes.map((n) => (n.id === draggingNodeId ? { ...n, x, y } : n)) } : prev
    );
  };

  const handleCanvasPointerUp = () => {
    if (draggingNodeId) {
      const node = diagramDetail?.nodes.find((n) => n.id === draggingNodeId);
      if (node) handleUpdateNodePosition(node.id, node.x, node.y);
      setDraggingNodeId(null);
    }
  };

  useEffect(() => {
    if (!token) return;
    fetchManualDiagrams();
  }, [token]);

  // ---------- User management ----------

  const fetchUsers = async () => {
    const res = await authFetch(`${API}/users`);
    if (res.ok) setUsers(await res.json());
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    const res = await authFetch(`${API}/users`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(newUserForm),
    });
    if (res.ok) {
      setNewUserForm({ username: '', password: '', role: 'analyst' });
      fetchUsers();
      pushToast('Usuário criado.', 'success');
    } else {
      const err = await res.json().catch(() => ({}));
      const detail = Array.isArray(err.detail)
        ? err.detail.map((d) => d.msg).join(', ')
        : err.detail || 'Erro ao criar usuário.';
      pushToast(detail, 'error');
    }
  };

  const handleDeleteUser = async (userId) => {
    if (!confirm('Remover este usuário?')) return;
    const res = await authFetch(`${API}/users/${userId}`, { method: 'DELETE' });
    if (res.ok) {
      fetchUsers();
      pushToast('Usuário removido.', 'success');
    } else {
      const err = await res.json().catch(() => ({}));
      pushToast(err.detail || 'Erro ao remover usuário.', 'error');
    }
  };

  useEffect(() => {
    if (!token || !isAdmin) return;
    fetchUsers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, isAdmin]);

  useEffect(() => {
    if (!token) return;
    fetchSites();
    fetchSwitches();
    fetchStatusSummary();
    fetchTopology();
    fetchInsights();
    fetchSyslogs();
    fetchRecentChanges();
    fetchAppLogs();
    fetchBriefing();
    fetchStpOverview();
  }, [token]);

  useEffect(() => {
    if (!token) return;
    const timer = setInterval(() => {
      fetchAppLogs();
    }, 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, appLogsLevel]);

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

  useEffect(() => {
    if (!token) return;
    const timer = setInterval(() => {
      fetchRecentChanges();
    }, 60000);
    return () => clearInterval(timer);
  }, [token, seenChangeIds]);

  useEffect(() => {
    if (selectedSwitch && switchDetailTab === 'config') {
      fetchConfigHistory(selectedSwitch.id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedSwitch?.id, switchDetailTab]);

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
      pushToast('Localidade criada com sucesso.', 'success');
    } else {
      pushToast('Erro ao criar localidade.', 'error');
    }
  };

  const blankSwitchForm = {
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
  };

  const openAddSwitch = () => {
    setSwitchModalMode('create');
    setEditingSwitchId(null);
    setCloneSource(null);
    setForm(blankSwitchForm);
    setShowAddSwitch(true);
  };

  const openEditSwitch = (sw) => {
    setSwitchModalMode('edit');
    setEditingSwitchId(sw.id);
    setCloneSource(null);
    setForm({
      name: sw.name,
      ip_address: sw.ip_address,
      site_id: sw.site_id ?? '',
      vendor: sw.vendor,
      model: sw.model || '',
      image_url: sw.image_url || '',
      protocol: sw.protocol,
      port: sw.port,
      username: sw.username,
      password: '',
      enable_secret: '',
    });
    setShowAddSwitch(true);
  };

  const openCloneSwitch = (sw) => {
    setSwitchModalMode('clone');
    setEditingSwitchId(null);
    setCloneSource(sw);
    setForm({ ...blankSwitchForm, site_id: sw.site_id ?? '' });
    setShowAddSwitch(true);
  };

  const closeSwitchModal = () => {
    setShowAddSwitch(false);
    setSwitchModalMode('create');
    setEditingSwitchId(null);
    setCloneSource(null);
    setForm(blankSwitchForm);
  };

  const handleAddSwitch = async (e) => {
    e.preventDefault();

    if (switchModalMode === 'clone' && cloneSource) {
      const res = await authFetch(`${API}/switches/${cloneSource.id}/clone`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: form.name,
          ip_address: form.ip_address,
          site_id: form.site_id ? Number(form.site_id) : null,
        }),
      });
      if (res.ok) {
        closeSwitchModal();
        fetchSwitches();
        fetchStatusSummary();
        pushToast(`Switch clonado de ${cloneSource.name} com sucesso.`, 'success');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Erro ao clonar switch' }));
        pushToast(err.detail || 'Erro ao clonar switch', 'error');
      }
      return;
    }

    if (switchModalMode === 'edit' && editingSwitchId) {
      const payload = { ...form, site_id: form.site_id ? Number(form.site_id) : null };
      if (!payload.password) delete payload.password;
      if (!payload.enable_secret) delete payload.enable_secret;
      const res = await authFetch(`${API}/switches/${editingSwitchId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        closeSwitchModal();
        fetchSwitches();
        fetchStatusSummary();
        if (selectedSwitch?.id === editingSwitchId) fetchSwitchDetail(editingSwitchId);
        pushToast('Switch atualizado com sucesso.', 'success');
      } else {
        const err = await res.json().catch(() => ({ detail: 'Erro ao atualizar switch' }));
        pushToast(err.detail || 'Erro ao atualizar switch', 'error');
      }
      return;
    }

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
      closeSwitchModal();
      fetchSwitches();
      fetchStatusSummary();
      pushToast('Switch cadastrado com sucesso.', 'success');
    } else {
      const err = await res.json().catch(() => ({ detail: 'Erro ao cadastrar switch' }));
      pushToast(err.detail || 'Erro ao cadastrar switch', 'error');
    }
  };

  const handleDeleteSwitch = async (id) => {
    if (!confirm('Remover este switch?')) return;
    const res = await authFetch(`${API}/switches/${id}`, { method: 'DELETE' });
    if (res.ok) {
      if (selectedSwitch?.id === id) setSelectedSwitch(null);
      fetchSwitches();
      fetchStatusSummary();
      pushToast('Switch removido.', 'success');
    }
  };

  const handleSeedDemo = async () => {
    const res = await authFetch(`${API}/switches/demo/seed`, { method: 'POST' });
    if (res.ok) {
      await fetchSwitches();
      await fetchStatusSummary();
      await fetchTopology();
      await fetchRecentChanges();
      await fetchManualDiagrams();
      pushToast('Ambiente de demonstração carregado.', 'success');
    }
  };

  const handleCollect = async (id) => {
    setCollectingId(id);
    try {
      const res = await authFetch(`${API}/switches/${id}/collect`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        pushToast(`Erro na coleta: ${err.detail}`, 'error');
      } else {
        await fetchSwitches();
        await fetchStatusSummary();
        await fetchTopology();
        await fetchStpOverview();
        if (selectedSwitch?.id === id) await fetchSwitchDetail(id);
        pushToast('Coleta concluída com sucesso.', 'success');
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
    if (res.ok) {
      fetchSyslogs();
      pushToast('Arquivo de log importado.', 'success');
    }
  };

  const sevColor = (label) => {
    if (['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(label)) return 'bg-rose-100 text-rose-700 border-rose-200';
    if (label === 'WARN') return 'bg-amber-100 text-amber-800 border-amber-200';
    return 'bg-emerald-100 text-emerald-800 border-emerald-200 dark:border-emerald-500/30';
  };

  const logLevelColor = (level) => {
    if (level === 'error') return 'bg-rose-100 text-rose-700 border-rose-200';
    if (level === 'warning') return 'bg-amber-100 text-amber-800 border-amber-200';
    return 'bg-sky-100 text-sky-800 border-sky-200 dark:border-sky-500/30';
  };

  const logSourceLabel = (source) => {
    const labels = {
      collector: 'Coleta SSH/Telnet',
      config_capture: 'Captura de Config (manual)',
      config_snapshot: 'Captura de Config (agendada)',
      ping_monitor: 'Monitor de Ping',
    };
    return labels[source] || source;
  };

  const greeting = () => {
    const h = new Date().getHours();
    if (h < 12) return 'Bom dia';
    if (h < 18) return 'Boa tarde';
    return 'Boa noite';
  };

  const severityBadgeClass = (label) => {
    if (['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(label)) return 'bg-rose-100 text-rose-700 border-rose-200';
    if (label === 'WARN') return 'bg-amber-100 text-amber-800 border-amber-200';
    return 'bg-sky-100 text-sky-800 border-sky-200';
  };

  if (!token) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-emerald-50 via-teal-50 to-slate-100 dark:from-slate-950 dark:via-slate-900 dark:to-slate-950 p-4 relative overflow-hidden">
        <div className="absolute -top-24 -left-24 w-72 h-72 bg-emerald-200/40 dark:bg-emerald-500/10 rounded-full blur-3xl" />
        <div className="absolute -bottom-24 -right-16 w-80 h-80 bg-teal-200/40 dark:bg-teal-500/10 rounded-full blur-3xl" />
        <div className="absolute top-4 right-4 z-10 w-44">
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
        </div>
        <div className="w-full max-w-md bg-white/90 dark:bg-slate-800/90 backdrop-blur border border-emerald-100 dark:border-emerald-500/20 rounded-3xl shadow-xl shadow-emerald-900/5 p-8 animate-view relative">
          <div className="flex flex-col items-center text-center mb-6">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 text-white flex items-center justify-center mb-3 shadow-lg shadow-emerald-600/30">
              <Network className="w-7 h-7" />
            </div>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-50">NetTools Explorer</h1>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">Documentação de Switches, Topologia & Syslog</p>
          </div>

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-200 mb-1">Usuário</label>
              <div className="relative">
                <UserIcon className="w-4 h-4 text-emerald-500 absolute left-3 top-3" />
                <input
                  required
                  value={loginForm.username}
                  onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })}
                  placeholder="admin ou analista"
                  className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400 focus:border-emerald-400 transition"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-200 mb-1">Senha</label>
              <div className="relative">
                <Lock className="w-4 h-4 text-emerald-500 absolute left-3 top-3" />
                <input
                  required
                  type="password"
                  value={loginForm.password}
                  onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                  placeholder="••••••••"
                  className="w-full pl-9 pr-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400 focus:border-emerald-400 transition"
                />
              </div>
            </div>

            {loginError && (
              <p className="text-xs text-rose-600 font-medium bg-rose-50 border border-rose-100 rounded-lg px-3 py-2">
                {loginError}
              </p>
            )}

            <button
              type="submit"
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white font-semibold text-sm shadow-md shadow-emerald-600/20 transition transform active:scale-[0.99]"
            >
              Entrar
            </button>
          </form>
        </div>
      </div>
    );
  }

  const navItems = [
    { id: 'briefing', label: 'Painel', icon: Sun },
    { id: 'status', label: 'Status (Polling)', icon: Activity },
    { id: 'insights', label: 'Network Insights', icon: TrendingUp },
    { id: 'switches', label: 'Switches', icon: Server },
    { id: 'topology', label: 'Topologia Automática', icon: GitBranch },
    { id: 'manual-topology', label: 'Topologia Manual', icon: Map },
    { id: 'macs', label: 'Busca MAC', icon: Search },
    { id: 'syslogs', label: 'Syslogs', icon: Terminal },
    { id: 'app-logs', label: 'Logs da Aplicação', icon: ScrollText },
    ...(isAdmin ? [{ id: 'users', label: 'Usuários', icon: UserCog }] : []),
  ];

  const onlineCount = statusSummary.filter((s) => s.status === 'online').length;
  const totalPorts = statusSummary.reduce((acc, s) => acc + s.total_ports, 0);
  const upPorts = statusSummary.reduce((acc, s) => acc + s.up_ports, 0);

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-slate-950">
      <div className="fixed top-0 left-0 right-0 h-[3px] accent-bar z-50" />
      {/* Sidebar */}
      <aside className="w-64 bg-white dark:bg-slate-800 border-r border-slate-200 dark:border-slate-700 flex flex-col justify-between p-4 shrink-0">
        <div>
          <div className="flex items-center gap-3 px-2 py-3 mb-6">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 text-white flex items-center justify-center shadow-md shadow-emerald-600/20">
              <Network className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-bold text-sm text-slate-900 dark:text-slate-50 leading-tight">NetTools Explorer</h1>
              <span className="text-[11px] text-emerald-600 font-medium">Gestão de Rede</span>
            </div>
          </div>

          <nav className="space-y-1">
            {navItems.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`w-full relative flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                  tab === id ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-900 dark:text-emerald-300' : 'text-slate-500 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-700/40 hover:text-slate-800 dark:hover:text-slate-100'
                }`}
              >
                {tab === id && <span className="absolute left-0 top-1.5 bottom-1.5 w-1 rounded-full bg-emerald-500" />}
                <Icon className={`w-4 h-4 ${tab === id ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-400 dark:text-slate-500'}`} />
                {label}
              </button>
            ))}
          </nav>
        </div>

        <div className="pt-4 border-t border-slate-100 dark:border-slate-700/60 space-y-3">
          <div className="relative">
            <button
              onClick={openChangesPanel}
              className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-700/40 hover:bg-slate-100 dark:hover:bg-slate-700 border border-slate-200 dark:border-slate-700 transition text-left"
            >
              <span className="relative shrink-0">
                <Bell className="w-4 h-4 text-slate-500 dark:text-slate-400" />
                {unreadChangesCount > 0 && (
                  <span className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-rose-500 text-white text-[9px] font-bold flex items-center justify-center">
                    {unreadChangesCount > 9 ? '9+' : unreadChangesCount}
                  </span>
                )}
              </span>
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-200 flex-1">Mudanças de Config</span>
            </button>

            {showChangesPanel && (
              <div className="absolute bottom-full left-0 mb-2 w-80 max-h-96 overflow-y-auto bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl shadow-xl z-50 animate-view">
                <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-700/60 flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-800 dark:text-slate-100">Histórico de Alterações</span>
                  <button onClick={() => setShowChangesPanel(false)} className="text-slate-400 dark:text-slate-500 hover:text-slate-600 dark:hover:text-slate-300">
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
                {recentChanges.length === 0 ? (
                  <div className="p-4 text-xs text-slate-500 dark:text-slate-400 text-center">Nenhuma mudança de configuração registrada ainda.</div>
                ) : (
                  <div className="divide-y divide-slate-100 dark:divide-slate-700/60">
                    {recentChanges.map((c) => (
                      <button
                        key={c.snapshot_id}
                        onClick={() => handleGotoChange(c)}
                        className="w-full text-left px-4 py-3 hover:bg-emerald-50/60 transition flex items-start gap-2.5"
                      >
                        <FileDiff className="w-3.5 h-3.5 text-amber-500 mt-0.5 shrink-0" />
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-slate-800 dark:text-slate-100 truncate">{c.switch_name}</div>
                          <div className="text-[11px] text-slate-500 dark:text-slate-400">
                            {c.snapshot_date} • <span className="text-emerald-600 font-mono">+{c.lines_added}</span>{' '}
                            <span className="text-rose-500 font-mono">-{c.lines_removed}</span> linhas
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          <ThemeToggle theme={theme} onToggle={toggleTheme} />

          <div className="px-3 py-2 rounded-xl bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-100 dark:border-emerald-500/20 flex items-center gap-2.5">
            <Shield className="w-4 h-4 text-emerald-600 shrink-0" />
            <div className="min-w-0">
              <div className="text-xs font-semibold text-slate-900 dark:text-slate-50 truncate">{user?.username}</div>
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
            <PageHeader
              title="Status & Polling"
              subtitle={`Monitoramento periódico dos switches • Última atualização: ${lastPoll || '-'}`}
            >
              <button
                onClick={() => setPollingActive(!pollingActive)}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                  pollingActive ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-500/30' : 'bg-white dark:bg-slate-800 text-slate-500 dark:text-slate-400 border-slate-200 dark:border-slate-700'
                }`}
              >
                <span className={`w-2 h-2 rounded-full ${pollingActive ? 'bg-emerald-500 animate-pulse' : 'bg-slate-400'}`} />
                {pollingActive ? 'Polling Ativo (15s)' : 'Polling Pausado'}
              </button>
              <button onClick={fetchStatusSummary} className={BTN.primary}>
                <RefreshCw className="w-3.5 h-3.5" /> Atualizar
              </button>
            </PageHeader>

            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <StatPill label="Total de Switches" value={statusSummary.length} />
              <StatPill label="Online" value={onlineCount} accent="text-emerald-600" />
              <StatPill label="Portas Ativas" value={`${upPorts} / ${totalPorts}`} />
              <StatPill label="Localidades" value={sites.length} />
            </div>

            <div className={`${CARD} overflow-hidden`}>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
                  <tr>
                    <th className="p-3.5 font-semibold">Switch</th>
                    <th className="p-3.5 font-semibold">Localidade</th>
                    <th className="p-3.5 font-semibold">IP</th>
                    <th className="p-3.5 font-semibold">Status</th>
                    <th className="p-3.5 font-semibold">Portas Up</th>
                    <th className="p-3.5 font-semibold">Uplinks</th>
                    <th className="p-3.5 font-semibold">MACs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                  {statusSummary.map((s) => (
                    <tr key={s.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/40 transition">
                      <td className="p-3.5 font-semibold text-slate-900 dark:text-slate-50">{s.name}</td>
                      <td className="p-3.5">
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 font-medium">
                          {s.site_name}
                        </span>
                      </td>
                      <td className="p-3.5 font-mono text-slate-600 dark:text-slate-300">{s.ip_address}</td>
                      <td className="p-3.5">
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-medium ${
                            s.status === 'online' ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700' : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                          }`}
                        >
                          <StatusDot online={s.status === 'online'} />
                          {s.status}
                        </span>
                      </td>
                      <td className="p-3.5">{s.up_ports} / {s.total_ports}</td>
                      <td className="p-3.5">{s.uplinks}</td>
                      <td className="p-3.5">{s.macs}</td>
                    </tr>
                  ))}
                  {statusSummary.length === 0 && (
                    <tr>
                      <td colSpan={7} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                        Nenhum switch cadastrado ainda.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'briefing' && (
          <div key="briefing" className="space-y-6 animate-view">
            <PageHeader
              title={`${greeting()}, ${user?.username || ''}!`}
              subtitle={`Resumo do ambiente com base nos logs recebidos nas últimas ${briefingHours === 24 ? '24 horas' : `${briefingHours}h`}`}
            >
              <div className="flex gap-2">
                <select
                  value={briefingHours}
                  onChange={(e) => {
                    const h = Number(e.target.value);
                    setBriefingHours(h);
                    fetchBriefing(h);
                  }}
                  className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs font-semibold text-slate-700 dark:text-slate-200"
                >
                  <option value={6}>Últimas 6h</option>
                  <option value={24}>Últimas 24h</option>
                  <option value={72}>Últimos 3 dias</option>
                  <option value={168}>Últimos 7 dias</option>
                </select>
                <button onClick={() => fetchBriefing()} disabled={briefingLoading} className={BTN.secondary}>
                  <RefreshCw className={`w-3.5 h-3.5 ${briefingLoading ? 'animate-spin' : ''}`} />
                  Atualizar
                </button>
              </div>
            </PageHeader>

            {!briefing ? (
              <div className={`${CARD} p-8 text-center text-sm text-slate-400 dark:text-slate-500`}>Carregando painel...</div>
            ) : (
              <>
                {(() => {
                  const penalty = briefing.critical_count * 4 + briefing.findings_count * 8 + briefing.silent_switches.length * 3;
                  const score = Math.max(0, 100 - penalty);
                  const label = score >= 80 ? 'Saudável' : score >= 50 ? 'Atenção' : 'Crítica';
                  return (
                    <div className={`${CARD} glass-card glow-ring p-5 flex flex-wrap items-center justify-between gap-4`}>
                      <ScoreRing score={score} label={label} />
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 flex-1 min-w-[280px]">
                        <StatPill label="Mensagens recebidas" value={briefing.total_messages} icon={Terminal} />
                        <StatPill label="Eventos críticos/erro" value={briefing.critical_count} accent="text-rose-600" icon={AlertTriangle} />
                        <StatPill label="Possíveis problemas" value={briefing.findings_count} accent="text-amber-600" icon={Link2} />
                        <StatPill label="Switches silenciosos" value={briefing.silent_switches.length} accent="text-slate-500" icon={Server} />
                      </div>
                    </div>
                  );
                })()}

                {briefing.findings_count === 0 && briefing.critical_count === 0 && (
                  <div className={`${CARD} p-5 flex items-center gap-3 border-emerald-200 dark:border-emerald-500/30 bg-emerald-50/60 dark:bg-emerald-500/5`}>
                    <Sun className="w-6 h-6 text-emerald-600 flex-shrink-0" />
                    <div className="text-sm text-emerald-800 dark:text-emerald-300">
                      Ambiente tranquilo: nenhum evento crítico nem padrão suspeito nos logs recebidos no período.
                    </div>
                  </div>
                )}

                {briefing.correlated_events.length > 0 && (
                  <div className={`${CARD} p-5 space-y-3`}>
                    <div className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-slate-50">
                      <Link2 className="w-4 h-4 text-amber-600" />
                      Eventos correlacionados entre switches
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400 -mt-2">
                      Vários switches registraram avisos/erros numa mesma janela de tempo — pode indicar uma causa em comum (reinício de um equipamento core, uplink, falha de energia/WAN).
                    </p>
                    <div className="space-y-2.5">
                      {briefing.correlated_events.map((ev, idx) => (
                        <div key={idx} className="border border-amber-200 dark:border-amber-500/20 bg-amber-50/60 dark:bg-amber-500/5 rounded-xl p-3 text-xs space-y-1.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-semibold text-amber-800 dark:text-amber-300">
                              {ev.switch_count} switches • {ev.event_count} eventos
                            </span>
                            <span className="text-slate-400 dark:text-slate-500">
                              {new Date(ev.window_start + 'Z').toLocaleString('pt-BR')} – {new Date(ev.window_end + 'Z').toLocaleTimeString('pt-BR')}
                            </span>
                          </div>
                          <div className="text-slate-600 dark:text-slate-300">
                            Switches envolvidos: {ev.switches.join(', ')}
                          </div>
                          <ul className="mt-1 space-y-0.5">
                            {ev.sample_messages.map((m, i) => (
                              <li key={i} className="text-slate-500 dark:text-slate-400 font-mono">
                                <span className="font-semibold">{m.switch_name}:</span> {m.message}
                              </li>
                            ))}
                          </ul>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {briefing.flapping_ports.length > 0 && (
                  <div className={`${CARD} p-5 space-y-3`}>
                    <div className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-slate-50">
                      <AlertTriangle className="w-4 h-4 text-rose-600" />
                      Portas com flapping (oscilando up/down)
                    </div>
                    <div className="space-y-2">
                      {briefing.flapping_ports.map((f, idx) => (
                        <div key={idx} className="flex items-center justify-between gap-3 border border-rose-200 dark:border-rose-500/20 bg-rose-50/60 dark:bg-rose-500/5 rounded-xl px-3.5 py-2.5 text-xs">
                          <div>
                            <span className="font-semibold text-rose-800 dark:text-rose-300">{f.switch_name}</span>
                            <span className="text-slate-500 dark:text-slate-400"> • porta {f.interface}</span>
                          </div>
                          <span className="font-mono text-rose-700 dark:text-rose-300">{f.occurrences}x</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {briefing.ip_mismatches?.length > 0 && (
                  <div className={`${CARD} p-5 space-y-3`}>
                    <div className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-slate-50">
                      <AlertTriangle className="w-4 h-4 text-amber-600" />
                      Switches enviando syslog de um IP diferente do cadastrado
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      Correlacionado pelo nome do switch dentro da mensagem, já que o IP de origem não bate com o IP de gerência cadastrado — pode indicar outra interface/VRF de gerência, um relay de syslog, ou um IP cadastrado desatualizado.
                    </p>
                    <div className="space-y-2">
                      {briefing.ip_mismatches.map((m) => (
                        <div key={m.switch_id} className="flex items-center justify-between gap-3 border border-amber-200 dark:border-amber-500/20 bg-amber-50/60 dark:bg-amber-500/5 rounded-xl px-3.5 py-2.5 text-xs">
                          <div>
                            <span className="font-semibold text-amber-800 dark:text-amber-300">{m.switch_name}</span>
                            <span className="text-slate-500 dark:text-slate-400"> • cadastrado: {m.registered_ip}</span>
                          </div>
                          <span className="font-mono text-amber-700 dark:text-amber-300">{m.seen_from_ips.join(', ')}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {briefing.silent_switches.length > 0 && (
                  <div className={`${CARD} p-5 space-y-3`}>
                    <div className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-slate-50">
                      <Terminal className="w-4 h-4 text-slate-400" />
                      Switches sem syslog no período
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {briefing.silent_switches.map((s) => (
                        <span key={s.switch_id} className="text-xs bg-slate-100 dark:bg-slate-700/50 text-slate-600 dark:text-slate-300 px-2.5 py-1 rounded-full">
                          {s.switch_name}{s.last_seen ? ` (último: ${new Date(s.last_seen + 'Z').toLocaleString('pt-BR')})` : ' (nunca)'}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className={`${CARD} p-5 space-y-3`}>
                    <div className="text-sm font-bold text-slate-900 dark:text-slate-50">Switches mais ativos nos logs</div>
                    <div className="space-y-2.5">
                      {(() => {
                        const max = Math.max(...briefing.top_switches.map((s) => s.count), 1);
                        return briefing.top_switches.map((s) => (
                          <RankBar
                            key={s.switch_id ?? 'unknown'}
                            label={s.switch_name}
                            value={s.count}
                            max={max}
                            color={['EMERG', 'ALERT', 'CRIT', 'ERR'].includes(s.worst_severity_label) ? 'bg-rose-500' : s.worst_severity_label === 'WARN' ? 'bg-amber-500' : 'bg-emerald-500'}
                          />
                        ));
                      })()}
                      {briefing.top_switches.length === 0 && (
                        <div className="text-xs text-slate-400 dark:text-slate-500">Sem mensagens no período.</div>
                      )}
                    </div>
                  </div>

                  <div className={`${CARD} p-5 space-y-3`}>
                    <div className="text-sm font-bold text-slate-900 dark:text-slate-50">Principais tipos de evento (mnemonic)</div>
                    <div className="space-y-2.5">
                      {(() => {
                        const max = Math.max(...briefing.top_mnemonics.map((m) => m.count), 1);
                        return briefing.top_mnemonics.map((m) => (
                          <RankBar key={m.mnemonic} label={m.mnemonic} value={m.count} max={max} color="bg-sky-500" />
                        ));
                      })()}
                      {briefing.top_mnemonics.length === 0 && (
                        <div className="text-xs text-slate-400 dark:text-slate-500">Sem mensagens classificadas no período.</div>
                      )}
                    </div>
                  </div>
                </div>

                <div className={`${CARD} p-5 space-y-3`}>
                  <div className="text-sm font-bold text-slate-900 dark:text-slate-50">Logs críticos mais recentes</div>
                  <div className="space-y-1.5 max-h-80 overflow-y-auto">
                    {briefing.headline_events.map((e) => (
                      <div key={e.id} className="flex items-start gap-3 text-xs py-1.5 border-b border-slate-50 dark:border-slate-700/40 last:border-0">
                        <span className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold flex-shrink-0 ${severityBadgeClass(e.severity_label)}`}>
                          {e.severity_label}
                        </span>
                        <span className="text-slate-400 dark:text-slate-500 flex-shrink-0 font-mono">
                          {new Date(e.received_at + 'Z').toLocaleTimeString('pt-BR')}
                        </span>
                        <span className="font-semibold text-slate-700 dark:text-slate-200 flex-shrink-0">{e.switch_name}</span>
                        <span className="text-slate-600 dark:text-slate-300">{e.message}</span>
                      </div>
                    ))}
                    {briefing.headline_events.length === 0 && (
                      <div className="text-xs text-slate-400 dark:text-slate-500">Nenhum evento crítico/aviso no período.</div>
                    )}
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {tab === 'insights' && (
          <div key="insights" className="space-y-6 animate-view">
            <PageHeader
              title={`Network Insights (Últimos ${insightsDays === 1 ? '24 horas' : `${insightsDays} dias`})`}
              subtitle="Monitoramento contínuo de Ping (latência/perda) e uso de CPU"
            >
              <div className="flex gap-2 flex-wrap">
                <select
                  value={insightsDays}
                  onChange={(e) => {
                    const d = Number(e.target.value);
                    setInsightsDays(d);
                    fetchInsights(insightsSwitchId, d);
                  }}
                  className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs font-semibold text-slate-700 dark:text-slate-200"
                >
                  <option value={1}>Últimas 24h</option>
                  <option value={7}>Últimos 7 dias</option>
                  <option value={30}>Últimos 30 dias</option>
                </select>
                <select
                  value={insightsSwitchId}
                  onChange={(e) => {
                    setInsightsSwitchId(e.target.value);
                    fetchInsights(e.target.value, insightsDays);
                  }}
                  className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-xs font-semibold text-slate-700 dark:text-slate-200"
                >
                  <option value="">Todos os Switches</option>
                  {switches.map((sw) => (
                    <option key={sw.id} value={sw.id}>
                      {sw.name} ({sw.ip_address})
                    </option>
                  ))}
                </select>
              </div>
            </PageHeader>

            {insights.latest?.recorded_at && (
              <div className={`${CARD} p-3.5 flex flex-wrap items-center gap-x-6 gap-y-1.5 text-xs`}>
                <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-600 dark:text-emerald-400">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                  Agora
                </span>
                <span className="text-slate-600 dark:text-slate-300">
                  Latência: <b className="text-slate-900 dark:text-slate-50">{insights.latest.latency_ms != null ? `${insights.latest.latency_ms} ms` : '-'}</b>
                </span>
                <span className="text-slate-600 dark:text-slate-300">
                  Perda: <b className="text-slate-900 dark:text-slate-50">{insights.latest.packet_loss_pct}%</b>
                </span>
                {insights.latest.cpu_pct != null && (
                  <span className="text-slate-600 dark:text-slate-300">
                    CPU: <b className="text-slate-900 dark:text-slate-50">{insights.latest.cpu_pct}%</b>
                  </span>
                )}
                <span className="text-slate-400 dark:text-slate-500 ml-auto">
                  Leitura em {new Date(insights.latest.recorded_at + 'Z').toLocaleString('pt-BR')}
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <StatPill label="Latência Média (Ping)" value={`${insights.avg_latency_ms} ms`} />
              <StatPill label="Perda de Pacotes Média" value={`${insights.avg_packet_loss_pct}%`} accent="text-amber-600" />
              <StatPill
                label="Uso Médio de CPU"
                value={insights.has_cpu_support ? `${insights.avg_cpu_pct}%` : 'N/D'}
                accent="text-emerald-600"
              />
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              {[
                { key: 'latency_ms', title: 'Latência (ms)', color: '#10b981', unit: 'ms' },
                { key: 'packet_loss_pct', title: 'Perda de Pacotes (%)', color: '#f59e0b', unit: '%' },
                { key: 'cpu_pct', title: 'Uso de CPU (%)', color: '#0ea5e9', unit: '%' },
              ].map((chart) => {
                const pts = (insights.series || []).filter((p) => chart.key !== 'cpu_pct' || p.cpu_pct != null);
                const maxVal = Math.max(...pts.map((p) => p[chart.key] || 0), 1);
                const poly = pts
                  .map((p, i) => {
                    const x = pts.length > 1 ? 20 + (i * 260) / (pts.length - 1) : 150;
                    const y = 110 - ((p[chart.key] || 0) / maxVal) * 85;
                    return `${x},${y}`;
                  })
                  .join(' ');
                const formatLabel = (date) => (insights.hourly ? date.slice(11, 16) : date.slice(5));
                const noCpuSupport = chart.key === 'cpu_pct' && !insights.has_cpu_support;
                return (
                  <div key={chart.key} className={`${CARD} p-4 space-y-2`}>
                    <div className="text-sm font-bold text-slate-900 dark:text-slate-50">{chart.title}</div>
                    {noCpuSupport ? (
                      <div className="h-36 flex items-center justify-center text-center text-xs text-slate-400 dark:text-slate-500 px-4">
                        Coleta de CPU ainda não suportada para o(s) fabricante(s) selecionado(s).
                      </div>
                    ) : pts.length > 0 ? (
                      <svg viewBox="0 0 300 130" className="w-full h-36">
                        <polyline fill="none" stroke={chart.color} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" points={poly} />
                        {pts.map((p, i) => {
                          const x = pts.length > 1 ? 20 + (i * 260) / (pts.length - 1) : 150;
                          const y = 110 - ((p[chart.key] || 0) / maxVal) * 85;
                          return (
                            <g key={p.date}>
                              <circle cx={x} cy={y} r="4" fill={chart.color} />
                              <text x={x} y="126" textAnchor="middle" className="fill-slate-500 dark:fill-slate-400 text-[8px]">
                                {formatLabel(p.date)}
                              </text>
                            </g>
                          );
                        })}
                      </svg>
                    ) : (
                      <div className="h-36 flex items-center justify-center text-xs text-slate-400 dark:text-slate-500">Sem dados no período</div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {tab === 'switches' && (
          <div key="switches" className="space-y-5 animate-view">
            {/* Spanning-Tree cross-switch overview */}
            {stpOverview && stpOverview.vlans.length > 0 && (
              <div className={`${CARD} p-4 space-y-2.5`}>
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-slate-50">
                    <GitBranch className="w-4 h-4 text-emerald-600" />
                    Spanning-Tree: Root Bridge por VLAN
                  </div>
                  {stpOverview.inconsistent_count > 0 && (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold bg-rose-50 text-rose-700 border border-rose-200 px-2 py-0.5 rounded-full">
                      <AlertTriangle className="w-3 h-3" />
                      {stpOverview.inconsistent_count} VLAN(s) com root divergente
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {stpOverview.vlans.map((v) => (
                    <div
                      key={v.vlan_id}
                      className={`text-xs px-3 py-1.5 rounded-xl border flex items-center gap-1.5 ${
                        v.inconsistent
                          ? 'bg-rose-50 border-rose-200 text-rose-700'
                          : 'bg-amber-50/70 dark:bg-amber-500/10 border-amber-200 dark:border-amber-500/20 text-amber-800 dark:text-amber-300'
                      }`}
                      title={v.inconsistent ? `Root divergente: ${v.all_root_addresses.join(', ')}` : v.root_address || ''}
                    >
                      {v.inconsistent ? <AlertTriangle className="w-3 h-3" /> : <Crown className="w-3 h-3" />}
                      <span className="font-mono font-semibold">VLAN {v.vlan_id}</span>
                      <span>
                        {v.inconsistent
                          ? `${v.claimed_roots.length || v.all_root_addresses.length} roots distintos`
                          : v.root_switch_name || v.root_address || 'root fora da coleta'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Site / Location Filter Bar */}
            <div className={`flex flex-wrap items-center justify-between gap-3 ${CARD} p-3`}>
              <div className="flex flex-wrap items-center gap-2">
                <MapPin className="w-4 h-4 text-emerald-600 ml-1" />
                <button
                  onClick={() => setSelectedSiteId('all')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                    selectedSiteId === 'all' ? 'bg-emerald-600 text-white' : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
                  }`}
                >
                  Todas Localidades
                </button>
                {sites.map((site) => (
                  <button
                    key={site.id}
                    onClick={() => setSelectedSiteId(site.id)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition flex items-center gap-1.5 ${
                      selectedSiteId === site.id ? 'bg-emerald-600 text-white' : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
                    }`}
                  >
                    <Building2 className="w-3.5 h-3.5" />
                    {site.name}
                  </button>
                ))}
              </div>
              {isAdmin && (
                <div className="flex gap-2">
                  <button onClick={() => setShowAddSite(true)} className={BTN.secondary}>
                    + Localidade
                  </button>
                  <button onClick={openAddSwitch} className={BTN.primary}>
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
                    className={`p-4 rounded-2xl border cursor-pointer transition-all duration-150 ${
                      selectedSwitch?.id === sw.id
                        ? 'bg-emerald-50 dark:bg-emerald-500/10 border-emerald-300 dark:border-emerald-500/40 shadow-sm ring-1 ring-emerald-200 dark:ring-emerald-500/20'
                        : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-emerald-200 dark:hover:border-emerald-500/30 hover:shadow-sm'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-sm text-slate-900 dark:text-slate-50">{sw.name}</span>
                      <span
                        className={`inline-flex items-center gap-1.5 text-[11px] px-2 py-0.5 rounded-full font-medium ${
                          sw.status === 'online' ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700' : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                        }`}
                      >
                        <StatusDot online={sw.status === 'online'} />
                        {sw.status}
                      </span>
                    </div>
                    <div className="text-xs text-slate-500 dark:text-slate-400 mt-1.5 flex items-center justify-between">
                      <span className="font-mono">{sw.ip_address} • {sw.protocol.toUpperCase()}</span>
                      {isAdmin && (
                        <div className="flex items-center gap-2">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              handleCollect(sw.id);
                            }}
                            disabled={collectingId === sw.id}
                            className="text-emerald-600 dark:text-emerald-400 hover:text-emerald-800 dark:hover:text-emerald-300 flex items-center gap-1 font-medium disabled:opacity-50"
                          >
                            <RefreshCw className={`w-3.5 h-3.5 ${collectingId === sw.id ? 'animate-spin' : ''}`} />
                            Coletar
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              openEditSwitch(sw);
                            }}
                            title="Editar switch"
                            className="text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
                          >
                            <Pencil className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              openCloneSwitch(sw);
                            }}
                            title="Clonar switch"
                            className="text-indigo-500 hover:text-indigo-700"
                          >
                            <Copy className="w-3.5 h-3.5" />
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
                  <div className="text-xs text-slate-500 dark:text-slate-400 text-center py-8 px-4 bg-white dark:bg-slate-800 rounded-2xl border border-dashed border-slate-200 dark:border-slate-700 space-y-3">
                    <div>Nenhum switch nesta localidade.</div>
                    {isAdmin && (
                      <button onClick={handleSeedDemo} className={BTN.secondary + ' mx-auto'}>
                        Carregar Demo Enterprise
                      </button>
                    )}
                  </div>
                )}
              </div>

              <div className="lg:col-span-2">
                {selectedSwitch ? (
                  <div className={`${CARD} p-5 space-y-4 animate-view`}>
                    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-700/60 pb-4">
                      <div>
                        <h3 className="text-lg font-bold text-slate-900 dark:text-slate-50">{selectedSwitch.name}</h3>
                        <p className="text-xs text-slate-500 dark:text-slate-400">
                          {selectedSwitch.ip_address} • {selectedSwitch.vendor} • {selectedSwitch.protocol.toUpperCase()}:{selectedSwitch.port}
                        </p>
                      </div>
                      <div className="flex gap-1.5 flex-wrap">
                        {['ports', 'vlans', 'macs', 'stp', 'config'].map((t) => (
                          <button
                            key={t}
                            onClick={() => setSwitchDetailTab(t)}
                            className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition flex items-center gap-1.5 ${
                              switchDetailTab === t ? 'bg-emerald-600 text-white' : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
                            }`}
                          >
                            {t === 'config' && <History className="w-3 h-3" />}
                            {t === 'stp' && <GitBranch className="w-3 h-3" />}
                            {t === 'ports'
                              ? `Portas (${selectedSwitch.ports?.length || 0})`
                              : t === 'vlans'
                              ? `VLANs (${selectedSwitch.vlans?.length || 0})`
                              : t === 'macs'
                              ? `MACs (${selectedSwitch.mac_entries?.length || 0})`
                              : t === 'stp'
                              ? `Spanning-Tree (${selectedSwitch.stp_instances?.length || 0})`
                              : 'Versionamento de Config'}
                          </button>
                        ))}
                      </div>
                    </div>

                    {switchDetailTab === 'ports' && (
                      <div className="space-y-4">
                        {/* Hardware Model & Visual Front-Panel LEDs */}
                        <div className="bg-slate-900 text-slate-50 rounded-2xl p-4 space-y-3 shadow-inner">
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div>
                              <div className="text-[11px] uppercase tracking-wider text-emerald-300 font-semibold">
                                Painel Frontal • {selectedSwitch.model || selectedSwitch.vendor}
                              </div>
                              <div className="text-xs text-slate-300">
                                Verde: Conectada • Ciano: Uplink • Cinza: Desconectada
                              </div>
                            </div>
                            {selectedSwitch.image_url && (
                              <img
                                src={selectedSwitch.image_url}
                                alt={selectedSwitch.model || selectedSwitch.name}
                                className="h-12 rounded-lg border border-slate-700 object-contain bg-white/90 px-2"
                              />
                            )}
                          </div>
                          <div className="grid grid-cols-6 sm:grid-cols-12 gap-1.5 pt-1">
                            {selectedSwitch.ports?.map((p, idx) => (
                              <div
                                key={p.id}
                                onClick={() => openPortDetail(p)}
                                title={`${p.name} | ${p.status.toUpperCase()} | ${p.description || 'Sem descrição'}${p.is_uplink ? ' | UPLINK' : ''}`}
                                className={`h-8 rounded-md border flex flex-col items-center justify-center text-[10px] font-mono transition transform hover:scale-105 cursor-pointer ${
                                  p.is_uplink && p.status === 'up'
                                    ? 'bg-cyan-500/30 border-cyan-400 text-cyan-200'
                                    : p.status === 'up'
                                    ? 'bg-emerald-500/30 border-emerald-400 text-emerald-200'
                                    : 'bg-slate-800/80 border-slate-700 text-slate-500 dark:text-slate-400'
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
                            <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
                              <tr>
                                <th className="py-2 pr-3 font-semibold">Porta</th>
                                <th className="py-2 pr-3 font-semibold">Descrição</th>
                                <th className="py-2 pr-3 font-semibold">Status</th>
                                <th className="py-2 pr-3 font-semibold">Tipo / VLAN</th>
                                <th className="py-2 font-semibold">Uplink / Vizinho</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-50 dark:divide-slate-700/40">
                              {selectedSwitch.ports?.map((p) => (
                                <tr
                                  key={p.id}
                                  onClick={() => openPortDetail(p)}
                                  className="hover:bg-slate-50 dark:hover:bg-slate-700/40 cursor-pointer"
                                >
                                  <td className="py-2 pr-3 font-mono font-semibold text-slate-900 dark:text-slate-50">{p.name}</td>
                                  <td className="py-2 pr-3 text-slate-600 dark:text-slate-300">{p.description || '-'}</td>
                                  <td className="py-2 pr-3">
                                    <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${p.status === 'up' ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700' : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'}`}>
                                      {p.status}
                                    </span>
                                  </td>
                                  <td className="py-2 pr-3">{p.port_type === 'trunk' ? 'Trunk' : `VLAN ${p.native_vlan || '-'}`}</td>
                                  <td className="py-2">
                                    {p.is_uplink ? (
                                      <span className="inline-flex items-center gap-1 text-cyan-700 bg-cyan-50 px-2 py-0.5 rounded-full font-medium">
                                        <Wifi className="w-3 h-3" />
                                        {p.uplink_remote_device ? `${p.uplink_remote_device} (${p.uplink_remote_port})` : 'Uplink'}
                                      </span>
                                    ) : (
                                      '-'
                                    )}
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
                          <div key={v.id} className="p-3 rounded-xl bg-emerald-50/70 border border-emerald-100 dark:border-emerald-500/20">
                            <div className="text-xs text-emerald-600 font-mono font-bold">VLAN {v.vlan_id}</div>
                            <div className="text-sm font-semibold text-slate-900 dark:text-slate-50 mt-0.5">{v.name}</div>
                          </div>
                        ))}
                      </div>
                    )}

                    {switchDetailTab === 'macs' && (
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
                            <tr>
                              <th className="py-2 pr-3 font-semibold">MAC Address</th>
                              <th className="py-2 pr-3 font-semibold">VLAN</th>
                              <th className="py-2 pr-3 font-semibold">Porta</th>
                              <th className="py-2 font-semibold">Tipo</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-50 dark:divide-slate-700/40">
                            {selectedSwitch.mac_entries?.map((m) => (
                              <tr key={m.id}>
                                <td className="py-2 pr-3 font-mono font-medium">{m.mac_address}</td>
                                <td className="py-2 pr-3">{m.vlan_id ?? '-'}</td>
                                <td className="py-2 pr-3 font-mono">{m.port_name}</td>
                                <td className="py-2 text-slate-600 dark:text-slate-300">{m.entry_type}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {switchDetailTab === 'stp' && (
                      <div className="space-y-4">
                        {(!selectedSwitch.stp_instances || selectedSwitch.stp_instances.length === 0) && (
                          <div className="text-xs text-slate-400 dark:text-slate-500 text-center py-8">
                            Nenhum dado de Spanning-Tree coletado ainda (clique em "Coletar" na lista de switches, ou o fabricante ainda não tem suporte verificado para STP).
                          </div>
                        )}
                        {selectedSwitch.stp_instances?.map((inst) => (
                          <div key={inst.id} className={`${CARD} p-4 space-y-3`}>
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-sm font-bold text-slate-900 dark:text-slate-50">VLAN {inst.vlan_id}</span>
                                {inst.is_root_bridge && (
                                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold bg-amber-100 text-amber-800 border border-amber-200 px-2 py-0.5 rounded-full">
                                    <Crown className="w-3 h-3" />
                                    Este switch é o Root Bridge
                                  </span>
                                )}
                              </div>
                              <span className="text-[11px] text-slate-400 dark:text-slate-500">
                                Coletado em {new Date(inst.collected_at + 'Z').toLocaleString('pt-BR')}
                              </span>
                            </div>

                            <div
                              className={`rounded-xl p-3 text-xs grid grid-cols-2 sm:grid-cols-4 gap-3 ${
                                inst.is_root_bridge
                                  ? 'bg-amber-50/70 dark:bg-amber-500/10 border border-amber-200 dark:border-amber-500/20'
                                  : 'bg-slate-50 dark:bg-slate-700/30 border border-slate-100 dark:border-slate-700'
                              }`}
                            >
                              <div>
                                <div className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Root Bridge</div>
                                <div className="font-mono text-slate-800 dark:text-slate-100 mt-0.5">{inst.root_address || '-'}</div>
                              </div>
                              <div>
                                <div className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Prioridade Root</div>
                                <div className="font-mono text-slate-800 dark:text-slate-100 mt-0.5">{inst.root_priority ?? '-'}</div>
                              </div>
                              <div>
                                <div className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Bridge ID (local)</div>
                                <div className="font-mono text-slate-800 dark:text-slate-100 mt-0.5">{inst.bridge_address || '-'}</div>
                              </div>
                              <div>
                                <div className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Porta Raiz</div>
                                <div className="font-mono text-slate-800 dark:text-slate-100 mt-0.5">{inst.root_port || (inst.is_root_bridge ? '(é a raiz)' : '-')}</div>
                              </div>
                            </div>

                            <div className="overflow-x-auto">
                              <table className="w-full text-left text-xs">
                                <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-700 uppercase tracking-wide text-[10px]">
                                  <tr>
                                    <th className="py-2 pr-3 font-semibold">Porta</th>
                                    <th className="py-2 pr-3 font-semibold">Papel (Role)</th>
                                    <th className="py-2 pr-3 font-semibold">Estado</th>
                                    <th className="py-2 pr-3 font-semibold">Custo</th>
                                    <th className="py-2 font-semibold">Prioridade</th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-50 dark:divide-slate-700/40">
                                  {inst.ports.map((p) => (
                                    <tr key={p.id}>
                                      <td className="py-2 pr-3 font-mono font-semibold text-slate-900 dark:text-slate-50">{p.interface}</td>
                                      <td className="py-2 pr-3">
                                        <span
                                          className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                                            p.role === 'root'
                                              ? 'bg-amber-100 text-amber-800'
                                              : p.role === 'designated'
                                              ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700'
                                              : p.role === 'alternate' || p.role === 'backup'
                                              ? 'bg-rose-50 text-rose-700'
                                              : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                                          }`}
                                        >
                                          {p.role}
                                        </span>
                                      </td>
                                      <td className="py-2 pr-3">
                                        <span
                                          className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                                            p.state === 'forwarding'
                                              ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700'
                                              : p.state === 'blocking'
                                              ? 'bg-rose-50 text-rose-700'
                                              : 'bg-amber-50 text-amber-700'
                                          }`}
                                        >
                                          {p.state}
                                        </span>
                                      </td>
                                      <td className="py-2 pr-3 font-mono">{p.cost ?? '-'}</td>
                                      <td className="py-2 font-mono">{p.priority ?? '-'}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    {switchDetailTab === 'config' && (
                      <div className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-xs text-slate-500 dark:text-slate-400">
                            Uma cópia diária da configuração é capturada automaticamente. Selecione um dia para ver o que mudou.
                          </p>
                          {isAdmin && (
                            <button onClick={handleCaptureConfig} disabled={capturingConfig} className={BTN.secondary}>
                              <RefreshCw className={`w-3.5 h-3.5 ${capturingConfig ? 'animate-spin' : ''}`} />
                              Capturar agora
                            </button>
                          )}
                        </div>

                        {loadingConfigHistory ? (
                          <div className="text-xs text-slate-400 dark:text-slate-500 text-center py-8">Carregando histórico...</div>
                        ) : configHistory.length === 0 ? (
                          <div className="text-xs text-slate-500 dark:text-slate-400 text-center py-8 px-4 bg-slate-50 dark:bg-slate-700/40 rounded-2xl border border-dashed border-slate-200 dark:border-slate-700">
                            Nenhuma versão de configuração capturada ainda para este switch.
                          </div>
                        ) : (
                          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                            <div className="space-y-1.5 max-h-96 overflow-y-auto pr-1">
                              {configHistory.map((snap) => (
                                <button
                                  key={snap.id}
                                  onClick={() => handleSelectConfigSnapshot(snap.id)}
                                  className={`w-full text-left px-3 py-2 rounded-xl border text-xs transition ${
                                    selectedConfigSnapshotId === snap.id
                                      ? 'bg-emerald-50 dark:bg-emerald-500/10 border-emerald-300 dark:border-emerald-500/40 ring-1 ring-emerald-200 dark:ring-emerald-500/20'
                                      : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-emerald-200 dark:hover:border-emerald-500/30'
                                  }`}
                                >
                                  <div className="flex items-center justify-between gap-2">
                                    <span className="flex items-center gap-1.5 font-semibold text-slate-800 dark:text-slate-100">
                                      <Clock className="w-3 h-3 text-slate-400 dark:text-slate-500" />
                                      {snap.snapshot_date}
                                    </span>
                                    {snap.changed_from_previous && (
                                      <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-amber-100 text-amber-800 font-bold shrink-0">
                                        Alterado
                                      </span>
                                    )}
                                  </div>
                                  {snap.changed_from_previous && (
                                    <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-1 font-mono">
                                      <span className="text-emerald-600">+{snap.lines_added}</span>{' '}
                                      <span className="text-rose-500">-{snap.lines_removed}</span> linhas
                                    </div>
                                  )}
                                </button>
                              ))}
                            </div>

                            <div className="md:col-span-2 space-y-2">
                              <div className="flex items-center gap-1.5">
                                <button
                                  onClick={() => setConfigViewMode('diff')}
                                  className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold transition ${
                                    configViewMode === 'diff' ? 'bg-slate-900 text-white' : 'bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
                                  }`}
                                >
                                  Diferenças (Diff)
                                </button>
                                <button
                                  onClick={handleViewFullConfig}
                                  className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold transition ${
                                    configViewMode === 'full' ? 'bg-slate-900 text-white' : 'bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300'
                                  }`}
                                >
                                  Config. Completa do Dia
                                </button>
                              </div>

                              {configViewMode === 'diff' && configDiff && (
                                <div className="rounded-xl border border-slate-800 bg-slate-950 overflow-hidden">
                                  <div className="px-3 py-2 bg-slate-900 text-slate-300 border-b border-slate-800 text-[11px] font-mono">
                                    {configDiff.from_date
                                      ? `Comparando ${configDiff.from_date} → ${configDiff.to_date}`
                                      : `Primeira captura registrada (${configDiff.to_date})`}
                                  </div>
                                  <div className="max-h-80 overflow-y-auto text-[11px] font-mono leading-relaxed">
                                    {configDiff.lines.map((l, i) => (
                                      <div
                                        key={i}
                                        className={`px-3 py-0.5 whitespace-pre-wrap ${
                                          l.op === 'add'
                                            ? 'bg-emerald-900/40 text-emerald-300'
                                            : l.op === 'del'
                                            ? 'bg-rose-900/40 text-rose-300'
                                            : 'text-slate-500 dark:text-slate-400'
                                        }`}
                                      >
                                        <span className="select-none mr-2 opacity-60">
                                          {l.op === 'add' ? '+' : l.op === 'del' ? '-' : ' '}
                                        </span>
                                        {l.text}
                                      </div>
                                    ))}
                                    {configDiff.lines.length === 0 && (
                                      <div className="px-3 py-3 text-slate-500 dark:text-slate-400">Sem diferenças de texto nesta captura.</div>
                                    )}
                                  </div>
                                </div>
                              )}

                              {configViewMode === 'full' && (
                                <pre className="rounded-xl border border-slate-800 bg-slate-950 text-slate-200 text-[11px] font-mono p-3 max-h-80 overflow-auto whitespace-pre-wrap">
                                  {configFullText || 'Carregando...'}
                                </pre>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="h-64 flex items-center justify-center text-sm text-slate-400 dark:text-slate-500 bg-white dark:bg-slate-800 border border-dashed border-slate-200 dark:border-slate-700 rounded-2xl">
                    Selecione um switch para visualizar portas, uplinks, VLANs, MACs e versionamento de config.
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {tab === 'topology' && (
          <div key="topology" className="space-y-6 animate-view">
            <PageHeader
              title="Topologia Automática & Uplinks"
              subtitle="Mapeamento automático de vizinhos CDP/LLDP: uplinks entre switches e telefones/estações conectados"
            />

            {/* Interactive SVG Topology Graph */}
            {topology.nodes.length > 0 && (
              <div className={`${CARD} p-4 overflow-x-auto`}>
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
                          <line x1={x} y1={y} x2={coreX} y2={coreY} stroke="#34d399" strokeWidth="2.5" strokeDasharray="6 4" />
                        )}
                        <rect x={x - 75} y={y - 26} width="150" height="52" rx="14" fill="#ecfdf5" stroke="#10b981" strokeWidth="2" />
                        <text x={x} y={y - 4} textAnchor="middle" className="fill-slate-900 dark:fill-slate-50 text-[11px] font-bold">
                          {node.name}
                        </text>
                        <text x={x} y={y + 13} textAnchor="middle" className="fill-emerald-700 dark:fill-emerald-400 text-[10px] font-mono">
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
                          Telefones & Estações ({node.connected_devices.length})
                        </div>
                        <div className="space-y-1 max-h-32 overflow-y-auto pr-1">
                          {node.connected_devices.map((dev, idx) => {
                            const DevIcon = dev.device_type === 'phone' ? Phone : Monitor;
                            return (
                              <div
                                key={idx}
                                className="text-[11px] flex items-center gap-2 bg-slate-50 dark:bg-slate-700/40 border border-slate-100 dark:border-slate-700/60 rounded-lg px-2.5 py-1.5"
                              >
                                <DevIcon className={`w-3.5 h-3.5 shrink-0 ${dev.device_type === 'phone' ? 'text-cyan-600' : 'text-violet-600'}`} />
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
        )}

        {tab === 'manual-topology' && (
          <div key="manual-topology" className="space-y-5 animate-view">
            <PageHeader
              title="Topologia Manual"
              subtitle="Documente a rede do seu jeito: suba a planta do local e posicione switches e dispositivos manualmente"
            />

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="space-y-3">
                {isAdmin && (
                  <form onSubmit={handleCreateDiagram} className={`${CARD} p-3 flex gap-2`}>
                    <input
                      value={newDiagramName}
                      onChange={(e) => setNewDiagramName(e.target.value)}
                      placeholder="Nome da topologia (ex: Planta Hospital)"
                      className="flex-1 min-w-0 bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs"
                    />
                    <button type="submit" className={BTN.primary}>
                      <Plus className="w-3.5 h-3.5" /> Nova
                    </button>
                  </form>
                )}

                <div className="space-y-2">
                  {manualDiagrams.map((d) => (
                    <div
                      key={d.id}
                      onClick={() => handleSelectDiagram(d.id)}
                      className={`p-3.5 rounded-2xl border cursor-pointer transition-all duration-150 flex items-center gap-3 ${
                        selectedDiagramId === d.id
                          ? 'bg-emerald-50 dark:bg-emerald-500/10 border-emerald-300 dark:border-emerald-500/40 ring-1 ring-emerald-200 dark:ring-emerald-500/20'
                          : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 hover:border-emerald-200 dark:hover:border-emerald-500/30'
                      }`}
                    >
                      <div className="w-9 h-9 rounded-lg bg-slate-100 dark:bg-slate-700 flex items-center justify-center shrink-0 overflow-hidden">
                        {d.background_image_url ? (
                          <img src={d.background_image_url} alt="" className="w-full h-full object-cover" />
                        ) : (
                          <Map className="w-4 h-4 text-slate-400" />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-semibold text-slate-900 dark:text-slate-50 truncate">{d.name}</div>
                        <div className="text-[10px] text-slate-400 dark:text-slate-500">
                          Atualizado em {new Date(d.updated_at).toLocaleDateString()}
                        </div>
                      </div>
                      {isAdmin && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteDiagram(d.id);
                          }}
                          className="text-rose-500 hover:text-rose-700 shrink-0"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                  {manualDiagrams.length === 0 && (
                    <div className="text-xs text-slate-500 dark:text-slate-400 text-center py-8 px-4 bg-white dark:bg-slate-800 rounded-2xl border border-dashed border-slate-200 dark:border-slate-700">
                      Nenhuma topologia manual criada ainda.
                    </div>
                  )}
                </div>
              </div>

              <div className="lg:col-span-2">
                {diagramDetail ? (
                  <div className={`${CARD} p-4 space-y-3`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">{diagramDetail.name}</h3>
                      {isAdmin && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <label className={BTN.ghost + ' cursor-pointer'}>
                            <ImageIcon className="w-3.5 h-3.5" />
                            {diagramDetail.background_image_url ? 'Trocar Imagem' : 'Enviar Imagem'}
                            <input type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" onChange={handleUploadBackground} className="hidden" />
                          </label>
                          <button
                            onClick={() => {
                              setConnectMode((v) => !v);
                              setConnectFromId(null);
                            }}
                            className={`inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                              connectMode
                                ? 'bg-amber-500 text-white border-amber-500'
                                : 'bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                            }`}
                          >
                            <Link2 className="w-3.5 h-3.5" />
                            {connectMode ? (connectFromId ? 'Clique no destino...' : 'Clique na origem...') : 'Conectar'}
                          </button>
                        </div>
                      )}
                    </div>

                    {isAdmin && (
                      <form onSubmit={handleAddNode} className="flex flex-wrap items-center gap-2 bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl p-2.5">
                        <select
                          value={addNodeForm.switch_id}
                          onChange={(e) => setAddNodeForm({ ...addNodeForm, switch_id: e.target.value })}
                          className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
                        >
                          <option value="">+ Elemento genérico...</option>
                          {switches.map((s) => (
                            <option key={s.id} value={s.id}>
                              Switch: {s.name}
                            </option>
                          ))}
                        </select>
                        {!addNodeForm.switch_id && (
                          <>
                            <input
                              value={addNodeForm.label}
                              onChange={(e) => setAddNodeForm({ ...addNodeForm, label: e.target.value })}
                              placeholder="Rótulo (ex: Telefone Recepção)"
                              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5 text-xs flex-1 min-w-[140px]"
                            />
                            <select
                              value={addNodeForm.icon}
                              onChange={(e) => setAddNodeForm({ ...addNodeForm, icon: e.target.value })}
                              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1.5 text-xs"
                            >
                              <option value="generic">Genérico</option>
                              <option value="phone">Telefone</option>
                              <option value="pc">Estação/PC</option>
                              <option value="server">Servidor</option>
                              <option value="router">Roteador</option>
                              <option value="ap">Access Point</option>
                            </select>
                          </>
                        )}
                        <button type="submit" className={BTN.secondary}>
                          <Plus className="w-3.5 h-3.5" /> Adicionar
                        </button>
                      </form>
                    )}

                    <div
                      ref={manualCanvasRef}
                      onPointerMove={handleCanvasPointerMove}
                      onPointerUp={handleCanvasPointerUp}
                      onPointerLeave={handleCanvasPointerUp}
                      style={{
                        aspectRatio: '16 / 9',
                        backgroundImage: diagramDetail.background_image_url ? `url(${diagramDetail.background_image_url})` : undefined,
                        backgroundSize: 'cover',
                        backgroundPosition: 'center',
                      }}
                      className="relative w-full rounded-2xl border border-slate-200 dark:border-slate-700 overflow-hidden bg-slate-100 dark:bg-slate-900"
                    >
                      <svg className="absolute inset-0 w-full h-full pointer-events-none">
                        {diagramDetail.edges.map((edge) => {
                          const from = diagramDetail.nodes.find((n) => n.id === edge.from_node_id);
                          const to = diagramDetail.nodes.find((n) => n.id === edge.to_node_id);
                          if (!from || !to) return null;
                          return (
                            <line
                              key={edge.id}
                              x1={`${from.x}%`}
                              y1={`${from.y}%`}
                              x2={`${to.x}%`}
                              y2={`${to.y}%`}
                              stroke="#10b981"
                              strokeWidth="2.5"
                            />
                          );
                        })}
                      </svg>

                      {diagramDetail.nodes.map((node) => {
                        const NodeIcon = MANUAL_NODE_ICONS[node.icon] || Box;
                        return (
                          <div
                            key={node.id}
                            onPointerDown={(e) => handleNodePointerDown(e, node)}
                            style={{ left: `${node.x}%`, top: `${node.y}%`, touchAction: 'none' }}
                            className={`absolute -translate-x-1/2 -translate-y-1/2 flex flex-col items-center gap-1 select-none group ${
                              isAdmin ? (connectMode ? 'cursor-pointer' : 'cursor-move') : ''
                            }`}
                          >
                            <div
                              className={`w-10 h-10 rounded-xl flex items-center justify-center text-white shadow-md ${
                                connectFromId === node.id ? 'ring-2 ring-amber-400' : ''
                              }`}
                              style={{ backgroundColor: node.color }}
                            >
                              <NodeIcon className="w-5 h-5" />
                            </div>
                            <span className="text-[10px] font-semibold bg-white/90 dark:bg-slate-800/90 px-1.5 py-0.5 rounded shadow-sm text-slate-800 dark:text-slate-100 whitespace-nowrap max-w-[110px] truncate">
                              {node.label}
                            </span>
                            {isAdmin && !connectMode && (
                              <button
                                onPointerDown={(e) => e.stopPropagation()}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleDeleteNode(node.id);
                                }}
                                className="absolute -top-2 -right-2 w-4 h-4 rounded-full bg-rose-500 text-white flex items-center justify-center opacity-0 group-hover:opacity-100 transition"
                              >
                                <X className="w-2.5 h-2.5" />
                              </button>
                            )}
                          </div>
                        );
                      })}

                      {diagramDetail.nodes.length === 0 && (
                        <div className="absolute inset-0 flex items-center justify-center text-xs text-slate-400 dark:text-slate-500 text-center px-6">
                          {isAdmin
                            ? 'Envie uma imagem de fundo (opcional) e adicione elementos acima para começar.'
                            : 'Esta topologia ainda não possui elementos.'}
                        </div>
                      )}
                    </div>

                    {diagramDetail.edges.length > 0 && isAdmin && (
                      <div className="flex flex-wrap gap-1.5">
                        {diagramDetail.edges.map((edge) => {
                          const from = diagramDetail.nodes.find((n) => n.id === edge.from_node_id);
                          const to = diagramDetail.nodes.find((n) => n.id === edge.to_node_id);
                          return (
                            <span
                              key={edge.id}
                              className="inline-flex items-center gap-1.5 text-[11px] bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-full pl-2.5 pr-1.5 py-1"
                            >
                              {from?.label || '?'} ↔ {to?.label || '?'}
                              <button onClick={() => handleDeleteEdge(edge.id)} className="text-rose-500 hover:text-rose-700">
                                <X className="w-3 h-3" />
                              </button>
                            </span>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="h-64 flex items-center justify-center text-sm text-slate-400 bg-white dark:bg-slate-800 border border-dashed border-slate-200 dark:border-slate-700 rounded-2xl">
                    Selecione ou crie uma topologia manual para começar a documentar.
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {tab === 'macs' && (
          <div key="macs" className="space-y-4 animate-view">
            <PageHeader title="Busca Global de MAC" />
            <form onSubmit={handleMacSearch} className="flex gap-2">
              <input
                value={macQuery}
                onChange={(e) => setMacQuery(e.target.value)}
                placeholder="Digite parte do MAC address (ex: 0011.2233 ou aa:bb)..."
                className="flex-1 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
              />
              <button type="submit" className={BTN.primary + ' px-5 py-2.5'}>
                Buscar
              </button>
            </form>
            <div className={`${CARD} overflow-hidden`}>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
                  <tr>
                    <th className="p-3.5 font-semibold">Switch</th>
                    <th className="p-3.5 font-semibold">IP</th>
                    <th className="p-3.5 font-semibold">MAC</th>
                    <th className="p-3.5 font-semibold">VLAN</th>
                    <th className="p-3.5 font-semibold">Porta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                  {macResults.map((r, i) => (
                    <tr key={i} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                      <td className="p-3.5 font-semibold">{r.switch_name}</td>
                      <td className="p-3.5 text-slate-600 dark:text-slate-300 font-mono">{r.switch_ip}</td>
                      <td className="p-3.5 font-mono text-slate-900 dark:text-slate-50 font-semibold">{r.mac_address}</td>
                      <td className="p-3.5">{r.vlan_id ?? '-'}</td>
                      <td className="p-3.5 font-mono">{r.port_name}</td>
                    </tr>
                  ))}
                  {macResults.length === 0 && (
                    <tr>
                      <td colSpan={5} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                        Nenhum resultado. Faça uma busca acima.
                      </td>
                    </tr>
                  )}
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
                  className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl px-3.5 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-400"
                />
                <button onClick={fetchSyslogs} className={BTN.secondary}>
                  Atualizar
                </button>
              </div>
              {isAdmin && (
                <label className={BTN.primary + ' cursor-pointer px-4 py-2'}>
                  <Upload className="w-4 h-4" />
                  Importar .log
                  <input type="file" accept=".log,.txt" onChange={handleSyslogUpload} className="hidden" />
                </label>
              )}
            </div>

            {syslogStats && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <StatPill label="Total de Eventos" value={syslogStats.total} />
                {Object.entries(syslogStats.by_severity).slice(0, 3).map(([sev, cnt]) => (
                  <StatPill key={sev} label={sev} value={cnt} />
                ))}
              </div>
            )}

            <div className={`${CARD} overflow-hidden`}>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
                  <tr>
                    <th className="p-3.5 font-semibold">Severidade</th>
                    <th className="p-3.5 font-semibold">Origem</th>
                    <th className="p-3.5 font-semibold">Mnemonic</th>
                    <th className="p-3.5 font-semibold">Mensagem</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                  {syslogs.map((l) => (
                    <tr key={l.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                      <td className="p-3.5">
                        <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${sevColor(l.severity_label)}`}>
                          {l.severity_label}
                        </span>
                      </td>
                      <td className="p-3.5 font-mono text-slate-600 dark:text-slate-300">{l.source_ip}</td>
                      <td className="p-3.5 font-mono text-emerald-700 font-semibold">{l.mnemonic || '-'}</td>
                      <td className="p-3.5 text-slate-800 dark:text-slate-100">{l.message}</td>
                    </tr>
                  ))}
                  {syslogs.length === 0 && (
                    <tr>
                      <td colSpan={4} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                        Nenhum evento de syslog ainda.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'app-logs' && (
          <div key="app-logs" className="space-y-4 animate-view">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                {['', 'error', 'warning', 'info'].map((lvl) => (
                  <button
                    key={lvl || 'all'}
                    onClick={() => {
                      setAppLogsLevel(lvl);
                      fetchAppLogs(lvl);
                    }}
                    className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                      appLogsLevel === lvl
                        ? 'bg-emerald-600 text-white'
                        : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
                    }`}
                  >
                    {lvl === '' ? 'Todos' : lvl === 'error' ? 'Erros' : lvl === 'warning' ? 'Avisos' : 'Info'}
                  </button>
                ))}
              </div>
              <button onClick={() => fetchAppLogs()} className={BTN.secondary}>
                <RefreshCw className="w-3.5 h-3.5" />
                Atualizar
              </button>
            </div>

            <div className={`${CARD} overflow-hidden`}>
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-700/40 text-slate-500 dark:text-slate-400 uppercase tracking-wide text-[10px]">
                  <tr>
                    <th className="p-3.5 font-semibold">Nível</th>
                    <th className="p-3.5 font-semibold">Data/Hora</th>
                    <th className="p-3.5 font-semibold">Origem</th>
                    <th className="p-3.5 font-semibold">Switch</th>
                    <th className="p-3.5 font-semibold">Mensagem</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                  {appLogs.map((l) => (
                    <tr key={l.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/40">
                      <td className="p-3.5">
                        <span className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${logLevelColor(l.level)}`}>
                          {l.level === 'error' ? 'ERRO' : l.level === 'warning' ? 'AVISO' : 'INFO'}
                        </span>
                      </td>
                      <td className="p-3.5 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                        {new Date(l.created_at).toLocaleString()}
                      </td>
                      <td className="p-3.5 text-slate-600 dark:text-slate-300">{logSourceLabel(l.source)}</td>
                      <td className="p-3.5 font-semibold text-slate-900 dark:text-slate-50">{l.switch_name || '-'}</td>
                      <td className="p-3.5 text-slate-800 dark:text-slate-100">{l.message}</td>
                    </tr>
                  ))}
                  {appLogs.length === 0 && (
                    <tr>
                      <td colSpan={5} className="p-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                        Nenhum evento registrado ainda.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'users' && isAdmin && (
          <div key="users" className="space-y-5 animate-view">
            <PageHeader
              title="Usuários"
              subtitle="Crie acessos administrativos ou somente-leitura: usuários somente-leitura podem ver switches, topologia e syslogs, mas não editar, adicionar ou remover nada"
            />

            <form onSubmit={handleCreateUser} className={`${CARD} p-4 flex flex-wrap items-end gap-3`}>
              <div className="flex-1 min-w-[160px]">
                <label className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Usuário</label>
                <input
                  required
                  value={newUserForm.username}
                  onChange={(e) => setNewUserForm({ ...newUserForm, username: e.target.value })}
                  placeholder="ex: joao.silva"
                  className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1"
                />
              </div>
              <div className="flex-1 min-w-[160px]">
                <label className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Senha</label>
                <input
                  required
                  type="password"
                  minLength={8}
                  value={newUserForm.password}
                  onChange={(e) => setNewUserForm({ ...newUserForm, password: e.target.value })}
                  placeholder="mínimo 8 caracteres"
                  className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1"
                />
              </div>
              <div className="min-w-[180px]">
                <label className="text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">Perfil</label>
                <select
                  value={newUserForm.role}
                  onChange={(e) => setNewUserForm({ ...newUserForm, role: e.target.value })}
                  className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm mt-1"
                >
                  <option value="analyst">Somente Leitura</option>
                  <option value="admin">Administrador</option>
                </select>
              </div>
              <button type="submit" className={BTN.primary}>
                <Plus className="w-3.5 h-3.5" /> Criar Usuário
              </button>
            </form>

            <div className={`${CARD} overflow-hidden`}>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-100 dark:border-slate-700/60 text-left text-[11px] font-semibold uppercase text-slate-400 dark:text-slate-500">
                    <th className="px-4 py-3">Usuário</th>
                    <th className="px-4 py-3">Perfil</th>
                    <th className="px-4 py-3">Criado em</th>
                    <th className="px-4 py-3"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-700/60">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="px-4 py-3 font-semibold text-slate-900 dark:text-slate-50">{u.username}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`text-[11px] px-2.5 py-0.5 rounded-full font-semibold ${
                            u.role === 'admin'
                              ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                              : 'bg-slate-100 dark:bg-slate-700/60 text-slate-600 dark:text-slate-300'
                          }`}
                        >
                          {u.role === 'admin' ? 'Administrador' : 'Somente Leitura'}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-slate-500 dark:text-slate-400">
                        {new Date(u.created_at).toLocaleDateString()}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <button onClick={() => handleDeleteUser(u.id)} className="text-rose-500 hover:text-rose-700">
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {users.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-4 py-8 text-center text-slate-400 dark:text-slate-500 text-xs">
                        Nenhum usuário encontrado.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </main>

      {/* Modal: Add Site */}
      {showAddSite && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <form onSubmit={handleAddSite} className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-sm space-y-3 shadow-xl animate-view">
            <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">Nova Localidade / Finalidade</h3>
            <input required placeholder="Nome (ex: Hospital, Clínica X)" value={siteForm.name} onChange={(e) => setSiteForm({ ...siteForm, name: e.target.value })} className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
            <input placeholder="Descrição (opcional)" value={siteForm.description} onChange={(e) => setSiteForm({ ...siteForm, description: e.target.value })} className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setShowAddSite(false)} className={BTN.ghost}>
                Cancelar
              </button>
              <button type="submit" className={BTN.primary}>
                Salvar
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Modal: Add Switch */}
      {showAddSwitch && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <form onSubmit={handleAddSwitch} className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-md space-y-3 shadow-xl animate-view max-h-[90vh] overflow-y-auto">
            <h3 className="text-base font-bold text-slate-900 dark:text-slate-50">
              {switchModalMode === 'edit' ? 'Editar Switch' : switchModalMode === 'clone' ? 'Clonar Switch' : 'Adicionar Switch'}
            </h3>

            {switchModalMode === 'clone' && cloneSource && (
              <div className="p-3 rounded-xl bg-indigo-50 dark:bg-indigo-500/10 border border-indigo-100 dark:border-indigo-500/20 text-xs text-indigo-700 dark:text-indigo-300 space-y-0.5">
                <div className="font-semibold flex items-center gap-1.5">
                  <Copy className="w-3.5 h-3.5" /> Copiando de {cloneSource.name}
                </div>
                <div>Fabricante, protocolo, usuário, senha e enable secret serão reaproveitados — defina apenas o nome e o IP do novo switch.</div>
              </div>
            )}

            <input required placeholder="Nome (ex: SW-HOSP-01)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
            <input required placeholder="IP (ex: 10.0.0.1)" value={form.ip_address} onChange={(e) => setForm({ ...form, ip_address: e.target.value })} className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
            <select value={form.site_id} onChange={(e) => setForm({ ...form, site_id: e.target.value })} className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm">
              <option value="">Selecione a Localidade...</option>
              {sites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>

            {switchModalMode !== 'clone' && (
              <>
                <div className="grid grid-cols-2 gap-2">
                  <input placeholder="Modelo (ex: Catalyst 9300)" value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} className="bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
                  <input placeholder="URL da Imagem (opcional)" value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} className="bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <select value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} className="bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm">
                    <option value="cisco_ios">Cisco IOS / IOS-XE</option>
                    <option value="cisco_nxos">Cisco NX-OS</option>
                    <option value="dell_os6">Dell N-Series (OS6 / Classic CLI)</option>
                    <option value="dell_os10">Dell OS10 (PowerSwitch)</option>
                    <option value="extreme_exos">Extreme EXOS</option>
                    <option value="juniper_junos">Juniper Junos</option>
                  </select>
                  <select
                    value={form.protocol}
                    onChange={(e) => setForm({ ...form, protocol: e.target.value, port: e.target.value === 'telnet' ? 23 : 22 })}
                    className="bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm"
                  >
                    <option value="ssh">SSH (22)</option>
                    <option value="telnet">Telnet (23)</option>
                  </select>
                </div>
                <input required placeholder="Usuário" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm" />
                <input
                  required={switchModalMode !== 'edit'}
                  type="password"
                  placeholder={switchModalMode === 'edit' ? 'Senha (deixe em branco para manter)' : 'Senha'}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm"
                />
                <input
                  type="password"
                  placeholder={switchModalMode === 'edit' ? 'Enable Secret (deixe em branco para manter)' : 'Enable Secret (opcional)'}
                  value={form.enable_secret}
                  onChange={(e) => setForm({ ...form, enable_secret: e.target.value })}
                  className="w-full bg-slate-50 dark:bg-slate-700/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-sm"
                />
                <p className="text-[11px] text-slate-400 dark:text-slate-500">As credenciais são armazenadas criptografadas e usadas apenas para coleta via SSH/Telnet.</p>
              </>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={closeSwitchModal} className={BTN.ghost}>
                Cancelar
              </button>
              <button type="submit" className={BTN.primary}>
                {switchModalMode === 'clone' ? 'Clonar' : 'Salvar'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Modal: Port Details */}
      {selectedPort && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50" onClick={closePortDetail}>
          <div
            className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto space-y-4 shadow-xl animate-view"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="text-[11px] uppercase tracking-wide text-slate-400 dark:text-slate-500 font-semibold">Detalhes da Porta</div>
                <h3 className="text-lg font-bold font-mono text-slate-900 dark:text-slate-50">{selectedPort.name}</h3>
              </div>
              <button onClick={closePortDetail} className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex items-center gap-2">
              <span
                className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                  selectedPort.status === 'up'
                    ? 'bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700'
                    : 'bg-slate-100 dark:bg-slate-700 text-slate-500 dark:text-slate-400'
                }`}
              >
                {selectedPort.status}
              </span>
              {selectedPort.is_uplink && (
                <span className="inline-flex items-center gap-1 text-cyan-700 bg-cyan-50 px-2 py-0.5 rounded-full text-[11px] font-medium">
                  <Wifi className="w-3 h-3" />
                  Uplink
                </span>
              )}
            </div>

            <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
              <div>
                <dt className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Descrição</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5">{selectedPort.description || '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Tipo</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5">
                  {selectedPort.port_type === 'trunk' ? 'Trunk' : selectedPort.port_type === 'routed' ? 'Roteada' : 'Access'}
                </dd>
              </div>
              <div>
                <dt className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">VLAN Nativa</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5">{selectedPort.native_vlan ?? '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">VLANs Permitidas</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5">{selectedPort.allowed_vlans || '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Velocidade</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5">{selectedPort.speed || '-'}</dd>
              </div>
              <div>
                <dt className="text-slate-400 dark:text-slate-500 uppercase text-[10px] font-semibold">Duplex</dt>
                <dd className="text-slate-800 dark:text-slate-100 mt-0.5">{selectedPort.duplex || '-'}</dd>
              </div>
            </dl>

            {selectedPort.is_uplink && (
              <div className="p-3 rounded-xl bg-cyan-50 dark:bg-cyan-500/10 border border-cyan-100 dark:border-cyan-500/20 text-xs space-y-1">
                <div className="font-semibold text-cyan-800 dark:text-cyan-300">Uplink / Vizinho (CDP/LLDP)</div>
                <div className="text-cyan-700 dark:text-cyan-300/90">
                  Dispositivo: {selectedPort.uplink_remote_device || '-'}
                </div>
                <div className="text-cyan-700 dark:text-cyan-300/90">
                  Porta remota: {selectedPort.uplink_remote_port || '-'}
                </div>
              </div>
            )}

            {selectedPort.connected_device_type && (
              <div className="p-3 rounded-xl bg-emerald-50/70 dark:bg-emerald-500/10 border border-emerald-100 dark:border-emerald-500/20 text-xs space-y-1">
                <div className="font-semibold text-emerald-800 dark:text-emerald-300 flex items-center gap-1.5">
                  {selectedPort.connected_device_type === 'phone' ? <Phone className="w-3.5 h-3.5" /> : <Monitor className="w-3.5 h-3.5" />}
                  Dispositivo Conectado
                </div>
                <div className="text-emerald-700 dark:text-emerald-300/90">
                  Nome: {selectedPort.connected_device_name || '-'}
                </div>
                <div className="text-emerald-700 dark:text-emerald-300/90">
                  IP: {selectedPort.connected_device_ip || '-'}
                </div>
              </div>
            )}

            <div className="pt-1 border-t border-slate-100 dark:border-slate-700/60">
              <div className="flex items-center justify-between gap-3 pt-3">
                <div className="text-[11px] uppercase tracking-wide text-slate-400 dark:text-slate-500 font-semibold">
                  Detalhes Completos (ao vivo, via SSH/Telnet)
                </div>
                <button onClick={fetchPortLiveDetail} disabled={portLiveDetailLoading} className={BTN.secondary}>
                  <RefreshCw className={`w-3.5 h-3.5 ${portLiveDetailLoading ? 'animate-spin' : ''}`} />
                  {portLiveDetailLoading ? 'Buscando...' : 'Buscar agora'}
                </button>
              </div>
              {portLiveDetailError && (
                <p className="text-xs text-rose-600 mt-2">{portLiveDetailError}</p>
              )}
              {portLiveDetail && (
                <pre className="mt-3 bg-slate-900 text-emerald-200 text-[11px] leading-relaxed rounded-xl p-3.5 overflow-x-auto whitespace-pre-wrap max-h-80 overflow-y-auto font-mono">
                  {portLiveDetail}
                </pre>
              )}
              {!portLiveDetail && !portLiveDetailError && !portLiveDetailLoading && (
                <p className="text-[11px] text-slate-400 dark:text-slate-500 mt-2">
                  Busca ao vivo o equivalente a <code className="bg-slate-100 dark:bg-slate-700 px-1 rounded">show interface {selectedPort.name}</code>, com contadores, erros, MTU, taxa de utilização e demais estatísticas do fabricante.
                </p>
              )}
            </div>

            <div className="flex justify-end pt-2">
              <button onClick={closePortDetail} className={BTN.ghost}>
                Fechar
              </button>
            </div>
          </div>
        </div>
      )}

      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
