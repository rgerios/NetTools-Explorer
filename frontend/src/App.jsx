import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  BellRing,
  AlertTriangle,
  Bell,
  Building2,
  CheckCircle2,
  Clock,
  Crown,
  Stethoscope,
  Wrench,
  GitBranch,
  History,
  KeyRound,
  Lock,
  LogOut,
  LayoutDashboard,
  ArrowLeftRight,
  CalendarClock,
  Map,
  MapPin,
  Monitor,
  Network,
  Phone,
  Plus,
  RefreshCw,
  ScrollText,
  Gauge,
  MessageCircleQuestion,
  Presentation,
  Send,
  Workflow,
  RadioTower,
  ShieldHalf,
  Search,
  Server,
  Shield,
  Terminal,
  Trash2,
  Pencil,
  Copy,
  TrendingUp,
  User as UserIcon,
  UserCog,
  Wifi,
  X,
  XCircle,
} from 'lucide-react';
import AlertsView from './AlertsView';
import AskView from './AskView';
import AutomationView from './AutomationView';
import Dashboard from './Dashboard';
import FlowsView, { FLOW_FILTER } from './FlowsView';
import InsightsView from './InsightsView';
import CapacityView from './CapacityView';
import DiagnosticsView from './DiagnosticsView';
import ToolsView from './ToolsView';
import DependenciesView from './DependenciesView';
import ExecutiveView from './ExecutiveView';
import NotificationsView from './NotificationsView';
import FirewallsView from './FirewallsView';
import SflowView from './SflowView';
import { CommandPalette, LoginBackdrop, ThemeButton, TopBar } from './Shell';
import AppLogsView from './AppLogsView';
import MacsView from './MacsView';
import ManualTopologyView from './ManualTopologyView';
import PasswordDialog from './PasswordDialog';
import StatusView from './StatusView';
import SyslogsView from './SyslogsView';
import TopologyView from './TopologyView';
import UsersView from './UsersView';
import WifiView from './WifiView';
import { ErrorBoundary } from './ErrorBoundary';
import { errorText } from './errors';
import { AmbientBackground, useEffectsPreference } from './effects';
import { BTN, CARD, PageHeader, StatusDot } from './ui';

const API = '/api';

function ToastStack({ toasts, onDismiss }) {
  const tone = {
    success: { icon: CheckCircle2, color: 'var(--viz-good)' },
    error: { icon: XCircle, color: 'var(--viz-critical)' },
    warning: { icon: AlertTriangle, color: 'var(--viz-warning)' },
    info: { icon: Bell, color: 'var(--viz-1)' },
  };
  return (
    <div className="fixed bottom-5 right-5 z-[100] flex flex-col gap-2 w-80 max-w-[90vw]">
      {toasts.map((t) => {
        const { icon: Icon, color } = tone[t.type] || tone.info;
        return (
          <div
            key={t.id}
            className="nt-card rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 px-4 py-3 flex items-start gap-2.5 text-xs font-medium text-slate-800 dark:text-slate-100 animate-view"
            style={{ '--glow': color, borderLeft: `3px solid ${color}` }}
          >
            <Icon className="w-4 h-4 shrink-0 mt-0.5" style={{ color }} />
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
    try {
      return JSON.parse(localStorage.getItem('nt_user'));
    } catch {
      return null;
    }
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
  const [overview, setOverview] = useState(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewHours, setOverviewHours] = useState(24);
  const [tvMode, setTvMode] = useState(false);
  const [effectsOn, toggleEffects] = useEffectsPreference();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false); // small screens only
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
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
  const [insightsSwitchId, setInsightsSwitchId] = useState('');
  const [flowFilter, setFlowFilter] = useState(FLOW_FILTER);
  const showUsage = (filter) => {
    setFlowFilter({ ...FLOW_FILTER, ...filter });
    setTab('flows');
  };
  const [syslogSeverity, setSyslogSeverity] = useState('');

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
    // Read now: timers keep an old version of this function.
    const session = localStorage.getItem('nt_token');
    let res;
    try {
      res = await fetch(url, { ...options, headers: { ...(options.headers || {}), Authorization: `Bearer ${session}` } });
    } catch (error) {
      setOffline(true);
      throw error;
    }
    setOffline(res.status === 502 || res.status === 503);
    if (res.status === 401 && session === localStorage.getItem('nt_token')) handleLogout();
    return res;
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginError('');
    const res = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(loginForm),
    }).catch(() => null);
    if (!res?.ok) {
      const known = { 401: 'Usuário ou senha inválidos', 429: 'Muitas tentativas de login. Aguarde alguns minutos.' };
      setLoginError(known[res?.status] || 'O servidor não respondeu. Ele pode estar reiniciando: tente de novo em instantes.');
      return;
    }
    setLoginForm({ username: '', password: '' });
    openSession(await res.json());
  };

  const openSession = (data) => {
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
    // The next person may not have access to what was open.
    setTab('briefing');
    setSelectedSwitch(null);
    setMenuOpen(false);
    setPasswordOpen(false);
    setShowAddSwitch(false);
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
      setLastPoll(new Date().toLocaleTimeString('pt-BR'));
    }
  };

  const fetchTopology = async () => {
    const res = await authFetch(`${API}/switches/topology`);
    if (res.ok) setTopology(await res.json());
  };

  const fetchSwitchDetail = async (id) => {
    const res = await authFetch(`${API}/switches/${id}`);
    if (res.ok) setSelectedSwitch(await res.json());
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
        setPortLiveDetailError(await errorText(res, 'Falha ao buscar detalhes ao vivo da porta.'));
      }
    } catch {
      setPortLiveDetailError('Falha ao buscar detalhes ao vivo da porta.');
    } finally {
      setPortLiveDetailLoading(false);
    }
  };

  const [diagnosticsTab, setDiagnosticsTab] = useState('checks');
  const [pings, setPings] = useState(null);
  const fetchPings = async (hours = overviewHours) => {
    const res = await authFetch(`${API}/diagnostics/ping?hours=${hours}`);
    if (res.ok) setPings(await res.json());
  };

  // Answers may arrive out of order when the period changes.
  const wantedHours = useRef(overviewHours);
  const fetchOverview = async (fresh = false) => {
    const hours = overviewHours;
    wantedHours.current = hours;
    setOverviewLoading(true);
    fetchPings(hours).catch(() => {});
    try {
      const res = await authFetch(`${API}/insights/overview?hours=${hours}${fresh ? '&fresh=true' : ''}`);
      const data = res.ok && (await res.json());
      if (data && wantedHours.current === hours) setOverview(data);
    } catch {
      // the notice of the lost connection is already on screen
    } finally {
      setOverviewLoading(false);
    }
  };

  const openSwitch = async (id) => {
    setSelectedSiteId('all');
    setSwitchDetailTab('ports');
    setTab('switches');
    await fetchSwitchDetail(id);
  };

  const openFinding = (finding) => {
    if (finding.tab === 'switches' && finding.switch_id) {
      openSwitch(finding.switch_id);
      return;
    }
    if (finding.tab === 'diagnostics') setDiagnosticsTab(finding.category === 'ping-target' ? 'ping' : 'checks');
    if (finding.tab === 'insights') setInsightsSwitchId(String(finding.switch_id));
    if (finding.tab === 'flows') setFlowFilter({ ...FLOW_FILTER, ip: finding.ip || '' });
    if (finding.tab === 'syslogs') {
      setSyslogSeverity('4');
    }
    setTab(finding.tab);
  };

  const toggleTvMode = () => {
    if (tvMode) {
      setTvMode(false);
      if (document.fullscreenElement) document.exitFullscreen();
    } else {
      setTvMode(true);
      document.documentElement.requestFullscreen?.().catch(() => {});
    }
  };

  useEffect(() => {
    const onChange = () => !document.fullscreenElement && setTvMode(false);
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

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
        pushToast(await errorText(res, 'Erro ao capturar a configuração.'), 'error');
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

  useEffect(() => {
    if (!token) return;
    Promise.all([fetchSites(), fetchSwitches(), fetchStatusSummary(), fetchTopology(), fetchRecentChanges()]).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  useEffect(() => {
    if (!token) return;
    fetchOverview();
    const timer = setInterval(() => fetchOverview(), 60000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, overviewHours]);

  useEffect(() => {
    if (!token) return;
    fetchSwitches().catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedSiteId]);

  useEffect(() => {
    if (!token || !pollingActive) return;
    const timer = setInterval(() => {
      if (document.hidden) return;
      Promise.all([fetchStatusSummary(), fetchSwitches(), fetchOverview()]).catch(() => {});
    }, 15000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, pollingActive, overviewHours, selectedSiteId]);

  useEffect(() => {
    if (!token) return;
    const timer = setInterval(() => {
      fetchRecentChanges().catch(() => {});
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
      pushToast(await errorText(res, 'Erro ao criar localidade.'), 'error');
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
        fetchOverview(true);
        pushToast(`Switch clonado de ${cloneSource.name} com sucesso.`, 'success');
      } else {
        pushToast(await errorText(res, 'Erro ao clonar switch'), 'error');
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
        fetchOverview(true);
        if (selectedSwitch?.id === editingSwitchId) fetchSwitchDetail(editingSwitchId);
        pushToast('Switch atualizado com sucesso.', 'success');
      } else {
        pushToast(await errorText(res, 'Erro ao atualizar switch'), 'error');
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
      fetchOverview(true);
      pushToast('Switch cadastrado com sucesso.', 'success');
    } else {
      pushToast(await errorText(res, 'Erro ao cadastrar switch'), 'error');
    }
  };

  const handleDeleteSwitch = async (id) => {
    if (!confirm('Remover este switch? O histórico de ping, portas e versões de configuração dele também será apagado.')) return;
    const res = await authFetch(`${API}/switches/${id}`, { method: 'DELETE' });
    if (res.ok) {
      if (selectedSwitch?.id === id) setSelectedSwitch(null);
      fetchSwitches();
      fetchStatusSummary();
      fetchOverview(true);
      pushToast('Switch removido.', 'success');
    } else {
      pushToast(await errorText(res, 'Erro ao remover o switch.'), 'error');
    }
  };

  const handleSeedDemo = async () => {
    const res = await authFetch(`${API}/switches/demo/seed`, { method: 'POST' });
    if (res.ok) {
      await fetchSwitches();
      await fetchStatusSummary();
      await fetchTopology();
      await fetchRecentChanges();
      fetchOverview(true);
      pushToast('Ambiente de demonstração carregado.', 'success');
    }
  };

  const handleCollect = async (id) => {
    setCollectingId(id);
    try {
      const res = await authFetch(`${API}/switches/${id}/collect`, { method: 'POST' });
      if (!res.ok) {
        pushToast(await errorText(res, 'Erro na coleta.'), 'error');
      } else {
        await fetchSwitches();
        await fetchStatusSummary();
        await fetchTopology();
        if (selectedSwitch?.id === id) await fetchSwitchDetail(id);
        pushToast('Coleta concluída com sucesso.', 'success');
      }
    } catch {
      pushToast('Sem conexão com o servidor.', 'error');
    } finally {
      setCollectingId(null);
    }
  };

  if (!token) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 relative">
        <LoginBackdrop />
        <ThemeButton theme={theme} onToggle={toggleTheme} className="!absolute top-4 right-4 bg-white dark:bg-slate-800" />
        <div className="w-full max-w-md bg-white/92 dark:bg-slate-800/88 backdrop-blur-xl border border-white/50 dark:border-emerald-300/20 rounded-3xl shadow-2xl shadow-black/40 p-8 animate-view relative">
          <div className="flex flex-col items-center text-center mb-6">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 text-white flex items-center justify-center mb-3 shadow-lg shadow-emerald-500/50">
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
              className={`${BTN.primary} w-full !py-3 !text-sm`}
            >
              Entrar
            </button>
          </form>
        </div>
      </div>
    );
  }

  const navGroups = [
    {
      title: 'Monitoramento',
      items: [
        { id: 'briefing', label: 'Painel', icon: LayoutDashboard },
        { id: 'ask', label: 'Perguntar à IA', icon: MessageCircleQuestion },
        { id: 'executive', label: 'Resumo executivo', icon: Presentation },
        { id: 'insights', label: 'Desempenho', icon: TrendingUp },
        { id: 'status', label: 'Status', icon: Activity },
        { id: 'diagnostics', label: 'Diagnóstico', icon: Stethoscope },
        { id: 'flows', label: 'Tráfego', icon: ArrowLeftRight },
        { id: 'alerts', label: 'Alertas', icon: BellRing },
        { id: 'dependencies', label: 'Dependências', icon: Workflow },
        { id: 'capacity', label: 'Capacidade', icon: Gauge },
        { id: 'syslogs', label: 'Syslogs', icon: Terminal },
        { id: 'tools', label: 'Ferramentas', icon: Wrench },
      ],
    },
    {
      title: 'Inventário',
      items: [
        { id: 'switches', label: 'Switches', icon: Server },
        { id: 'wifi', label: 'Wi-Fi', icon: Wifi },
        { id: 'topology', label: 'Topologia', icon: GitBranch },
        { id: 'manual-topology', label: 'Topologia manual', icon: Map },
        { id: 'macs', label: 'Busca de MAC', icon: Search },
      ],
    },
    {
      title: 'Sistema',
      items: [
        { id: 'sflow', label: 'Coleta sFlow', icon: RadioTower },
        { id: 'firewalls', label: 'Firewalls', icon: ShieldHalf },
        ...(isAdmin ? [{ id: 'notifications', label: 'Notificações', icon: Send }] : []),
        { id: 'automation', label: 'Automação', icon: CalendarClock },
        { id: 'app-logs', label: 'Logs da aplicação', icon: ScrollText },
        ...(isAdmin ? [{ id: 'users', label: 'Usuários', icon: UserCog }] : []),
      ],
    },
  ];
  const currentGroup = navGroups.find((g) => g.items.some((i) => i.id === tab));
  const paletteItems = [
    ...navGroups.flatMap((g) => g.items.map((i) => ({ id: `tab-${i.id}`, label: i.label, hint: g.title, icon: i.icon, run: () => setTab(i.id) }))),
    ...switches.map((s) => ({ id: `switch-${s.id}`, label: s.name, hint: [s.ip_address, s.site_name].filter(Boolean).join(', '), icon: Server, run: () => openSwitch(s.id) })),
  ];
  const criticalCount = overview?.findings.filter((f) => f.severity === 'critical').length || 0;

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-slate-950">
      <AmbientBackground enabled={effectsOn} />
      {/* Sidebar */}
      {menuOpen && <div className="fixed inset-0 z-40 bg-slate-950/50 lg:hidden" onClick={() => setMenuOpen(false)} />}
      <aside
        id="menu"
        className={`${tvMode ? 'hidden' : menuOpen ? 'flex' : 'hidden lg:flex'} w-64 lg:w-60 h-dvh fixed lg:sticky top-0 z-50 lg:z-20 overflow-y-auto bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-700 flex-col justify-between p-3 shrink-0`}
      >
        <div>
          <div className="flex items-center gap-3 px-2 py-2 mb-5">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 text-white flex items-center justify-center shadow-md shadow-emerald-600/20">
              <Network className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-bold text-sm text-slate-900 dark:text-slate-50 leading-tight">NetTools Explorer</h1>
              <span className="text-[11px] text-emerald-600 font-medium">Gestão de Rede</span>
            </div>
          </div>

          <nav className="space-y-5">
            {navGroups.map((group) => (
              <div key={group.title}>
                <div className="px-3.5 mb-1.5 text-[11px] font-semibold text-slate-500 dark:text-slate-400">{group.title}</div>
                {group.items.map(({ id, label, icon: Icon }) => (
                  <button
                    key={id}
                    onClick={() => {
                      setTab(id);
                      setMenuOpen(false);
                    }}
                    aria-current={tab === id ? 'page' : undefined}
                    className={`w-full flex items-center gap-3 px-3.5 py-2 rounded-full text-[13px] font-medium transition ${
                      tab === id
                        ? 'nav-active'
                        : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white hover:translate-x-0.5'
                    }`}
                  >
                    <Icon className={`w-4 h-4 ${tab === id ? '' : 'text-slate-400'}`} />
                    {label}
                    {id === 'briefing' && criticalCount > 0 && (
                      <span className="ml-auto min-w-5 h-5 px-1.5 rounded-full bg-rose-600 text-white text-[11px] font-semibold flex items-center justify-center" title="Problemas críticos">
                        {criticalCount}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            ))}
          </nav>
        </div>

        <div className="pt-4 border-t border-slate-100 dark:border-slate-700/60 space-y-3">
          <div className="px-3 py-2 rounded-xl bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-100 dark:border-emerald-500/20 flex items-center gap-2.5">
            <Shield className="w-4 h-4 text-emerald-600 shrink-0" />
            <div className="min-w-0">
              <div className="text-xs font-semibold text-slate-900 dark:text-slate-50 truncate">{user?.username}</div>
              <div className="text-[10px] uppercase tracking-wider text-emerald-600 font-bold">
                {isAdmin ? 'Administrador' : 'Analista (Leitura)'}
              </div>
            </div>
          </div>
          <button onClick={() => setPasswordOpen(true)} className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition">
            <KeyRound className="w-3.5 h-3.5" /> Trocar senha
          </button>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl text-xs font-medium text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-500/10 transition"
          >
            <LogOut className="w-3.5 h-3.5" /> Sair
          </button>
          <p className="text-center text-[10px] text-slate-400 dark:text-slate-500">Versão {import.meta.env.VITE_APP_VERSION || 'não informada'}</p>
        </div>
      </aside>

      {/* Main Content */}
      <div className="relative flex-1 min-w-0">
        {!tvMode && (
          <TopBar
            group={currentGroup.title}
            page={currentGroup.items.find((i) => i.id === tab).label}
            criticalCount={criticalCount}
            onAlerts={() => setTab('briefing')}
            onMenu={() => setMenuOpen(true)}
            menuOpen={menuOpen}
            onSearch={() => setPaletteOpen(true)}
            changes={recentChanges}
            unread={unreadChangesCount}
            changesOpen={showChangesPanel}
            onToggleChanges={openChangesPanel}
            onSelectChange={handleGotoChange}
            effectsOn={effectsOn}
            onToggleEffects={toggleEffects}
            theme={theme}
            onToggleTheme={toggleTheme}
          />
        )}
      {offline && (
        <p role="status" className="px-5 lg:px-7 py-2 bg-amber-100 dark:bg-amber-500/15 text-amber-900 dark:text-amber-200 text-xs font-medium">
          Sem conexão com o servidor. A tela mostra os últimos dados recebidos e volta a atualizar sozinha.
        </p>
      )}
      <main className="p-4 sm:p-5 lg:p-7">
        <div className="max-w-[1680px] mx-auto">
        <ErrorBoundary key={tab}>
        {tab === 'status' && <StatusView summary={statusSummary} sites={sites} lastPoll={lastPoll} polling={pollingActive} onPolling={setPollingActive} onRefresh={fetchStatusSummary} />}

        {tab === 'briefing' && (
          <Dashboard
            data={overview}
            username={user?.username || ''}
            hours={overviewHours}
            onHours={setOverviewHours}
            loading={overviewLoading}
            onRefresh={() => fetchOverview(true)}
            tvMode={tvMode}
            onToggleTv={toggleTvMode}
            onOpenFinding={openFinding}
            pings={pings}
            onOpenPings={() => {
              setDiagnosticsTab('ping');
              setTab('diagnostics');
            }}
            onOpenSwitch={openSwitch}
          />
        )}

        {tab === 'insights' && (
          <InsightsView authFetch={authFetch} switches={switches} switchId={insightsSwitchId} onSwitchId={setInsightsSwitchId} />
        )}

        {tab === 'switches' && (
          <div key="switches" className="space-y-5 animate-view">
            <PageHeader icon={Server} title="Switches" subtitle="Portas, VLANs, MACs, spanning-tree e versões de configuração de cada equipamento" />
            {/* Site / Location Filter Bar */}
            <div className={`flex flex-wrap items-center justify-between gap-3 ${CARD} p-3`}>
              <div className="flex flex-wrap items-center gap-2">
                <MapPin className="w-4 h-4 text-emerald-600 ml-1" />
                <button
                  onClick={() => setSelectedSiteId('all')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${
                    selectedSiteId === 'all' ? 'pill-active text-white' : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
                  }`}
                >
                  Todas Localidades
                </button>
                {sites.map((site) => (
                  <button
                    key={site.id}
                    onClick={() => setSelectedSiteId(site.id)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition flex items-center gap-1.5 ${
                      selectedSiteId === site.id ? 'pill-active text-white' : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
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
                    className={`nt-card p-4 rounded-2xl border cursor-pointer transition-all duration-150 ${
                      selectedSwitch?.id === sw.id
                        ? 'bg-emerald-50 dark:bg-[#12302f] border-emerald-400 dark:border-emerald-500/60 ring-1 ring-emerald-300 dark:ring-emerald-500/30'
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
                    <div>{selectedSiteId === 'all' ? 'Nenhum switch cadastrado.' : 'Nenhum switch nesta localidade.'}</div>
                    {isAdmin && selectedSiteId === 'all' && (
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
                              switchDetailTab === t ? 'pill-active text-white' : 'bg-slate-50 dark:bg-slate-700/40 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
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
                          <div key={v.id} className="p-3 rounded-xl bg-emerald-50/70 dark:bg-emerald-500/10 border border-emerald-100 dark:border-emerald-500/20">
                            <div className="text-xs text-emerald-600 dark:text-emerald-400 font-mono font-bold">VLAN {v.vlan_id}</div>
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
                                <span className="font-mono text-sm font-bold text-slate-900 dark:text-slate-50">{inst.vlan_id ? `VLAN ${inst.vlan_id}` : 'Todas as VLANs'}</span>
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
                                      ? 'bg-emerald-50 dark:bg-[#12302f] border-emerald-400 dark:border-emerald-500/60 ring-1 ring-emerald-300 dark:ring-emerald-500/30'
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

                              {!isAdmin && (
                                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                                  Senhas, chaves e comunidades SNMP aparecem como &lt;oculto&gt;. Só administradores veem o texto completo.
                                </p>
                              )}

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

        {tab === 'wifi' && <WifiView authFetch={authFetch} isAdmin={isAdmin} onOpenSwitch={openSwitch} />}

        {tab === 'topology' && <TopologyView topology={topology} switches={overview?.switches || []} onOpenSwitch={openSwitch} />}

        {tab === 'manual-topology' && <ManualTopologyView authFetch={authFetch} isAdmin={isAdmin} switches={switches} pushToast={pushToast} />}

        {tab === 'macs' && <MacsView authFetch={authFetch} pushToast={pushToast} />}

        {tab === 'syslogs' && <SyslogsView authFetch={authFetch} isAdmin={isAdmin} pushToast={pushToast} severity={syslogSeverity} onSeverity={setSyslogSeverity} />}

        {tab === 'flows' && <FlowsView authFetch={authFetch} switches={switches} sites={sites} filter={flowFilter} onFilter={setFlowFilter} />}

        {tab === 'ask' && <AskView authFetch={authFetch} isAdmin={isAdmin} />}

        {tab === 'executive' && <ExecutiveView authFetch={authFetch} onTab={setTab} />}

        {tab === 'notifications' && isAdmin && <NotificationsView authFetch={authFetch} switches={switches} />}

        {tab === 'alerts' && (
          <AlertsView
            authFetch={authFetch}
            isAdmin={isAdmin}
            switches={switches}
            onUsage={showUsage}
          />
        )}

        {tab === 'dependencies' && <DependenciesView authFetch={authFetch} isAdmin={isAdmin} sites={sites} />}

        {tab === 'diagnostics' && <DiagnosticsView authFetch={authFetch} isAdmin={isAdmin} tab={diagnosticsTab} onTab={setDiagnosticsTab} onOpenFinding={openFinding} />}

        {tab === 'tools' && <ToolsView authFetch={authFetch} isAdmin={isAdmin} />}

        {tab === 'capacity' && <CapacityView authFetch={authFetch} isAdmin={isAdmin} sites={sites} onUsage={showUsage} />}

        {tab === 'firewalls' && <FirewallsView authFetch={authFetch} isAdmin={isAdmin} />}

        {tab === 'sflow' && <SflowView authFetch={authFetch} isAdmin={isAdmin} sites={sites} onUsage={showUsage} />}

        {tab === 'automation' && <AutomationView authFetch={authFetch} isAdmin={isAdmin} />}

        {tab === 'app-logs' && <AppLogsView authFetch={authFetch} />}

        {tab === 'users' && isAdmin && <UsersView authFetch={authFetch} me={user} pushToast={pushToast} />}
        </ErrorBoundary>
        </div>
      </main>
      </div>

      {passwordOpen && <PasswordDialog authFetch={authFetch} onSession={openSession} pushToast={pushToast} onClose={() => setPasswordOpen(false)} />}

      {paletteOpen && <CommandPalette items={paletteItems} onClose={() => setPaletteOpen(false)} />}

      {/* Modal: Add Site */}
      {showAddSite && (
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4 z-50">
          <form onSubmit={handleAddSite} className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-sm space-y-3 shadow-xl animate-view">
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
          <form onSubmit={handleAddSwitch} className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-md space-y-3 shadow-xl animate-view max-h-[90vh] overflow-y-auto">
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
            className="nt-card bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-2xl p-6 w-full max-w-2xl max-h-[90vh] overflow-y-auto space-y-4 shadow-xl animate-view"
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
