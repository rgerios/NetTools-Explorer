import crypto from 'node:crypto';

export function utcIso(date = new Date()) {
  return new Date(date).toISOString().slice(0, 19);
}

export function utcDate(date = new Date()) {
  return new Date(date).toISOString().slice(0, 10);
}

export function minutesAgo(mins) {
  return new Date(Date.now() - mins * 60 * 1000);
}

export function hoursAgo(hours) {
  return new Date(Date.now() - hours * 3600 * 1000);
}

export function daysAgo(days) {
  return new Date(Date.now() - days * 86400 * 1000);
}

function seededRandom(seed = 42) {
  let s = seed >>> 0;
  return () => {
    s = (1664525 * s + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

export function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString('hex');
  const hash = crypto.scryptSync(password, salt, 32).toString('hex');
  return `${salt}:${hash}`;
}

export function verifyPassword(password, stored) {
  const [salt, expected] = String(stored || '').split(':');
  if (!salt || !expected) return false;
  const actual = crypto.scryptSync(password, salt, 32).toString('hex');
  return crypto.timingSafeEqual(Buffer.from(actual, 'hex'), Buffer.from(expected, 'hex'));
}

export const OUI_TABLE = {
  '001ef7': 'Cisco Systems',
  'f8b156': 'Dell Inc.',
  'd807b6': 'Intelbras S/A',
  'c056e3': 'Hikvision Digital',
  '3c5282': 'HP Inc. / Aruba',
  'acde48': 'Apple, Inc.',
  '788a20': 'Ubiquiti Networks',
  '805ec0': 'Yealink Network',
  '005056': 'VMware, Inc.',
  '001b21': 'Intel Corporate',
};

export function lookupOui(mac) {
  const hex = String(mac || '').toLowerCase().replace(/[^0-9a-f]/g, '').slice(0, 6);
  return OUI_TABLE[hex] || 'Fabricante não catalogado';
}

const SWITCH_SPECS = [
  { name: 'SW-HOSP-CORE-01', octet: 1, site: 'Hospital', vendor: 'cisco_ios', model: 'Catalyst 9500-24Y4C', uplink: null, lat: 1.1, cpu: 34, active: 18, firmware: 'IOS-XE 17.9.4a', serial: 'FCW2341A01K', uptimeDays: 184, tempC: 39, poeBudget: 0, stackCount: 2 },
  { name: 'SW-HOSP-DIST-01', octet: 2, site: 'Hospital', vendor: 'cisco_ios', model: 'Catalyst 9300-48P', uplink: 'SW-HOSP-CORE-01', lat: 1.6, cpu: 27, active: 20, firmware: 'IOS-XE 17.9.4a', serial: 'FCW2341B02M', uptimeDays: 112, tempC: 42, poeBudget: 715, stackCount: 2 },
  { name: 'SW-HOSP-ACC-01', octet: 11, site: 'Hospital', vendor: 'cisco_ios', model: 'Catalyst 2960X-24PS', uplink: 'SW-HOSP-DIST-01', lat: 2.3, cpu: 21, active: 23, firmware: 'IOS 15.2(7)E8', serial: 'FOC2118Y01A', uptimeDays: 91, tempC: 44, poeBudget: 370, stackCount: 1 },
  { name: 'SW-HOSP-ACC-02', octet: 12, site: 'Hospital', vendor: 'cisco_ios', model: 'Catalyst 2960X-24PS', uplink: 'SW-HOSP-DIST-01', lat: 2.5, cpu: 48, active: 15, firmware: 'IOS 15.2(4)E10', serial: 'FOC2118Y02B', uptimeDays: 3, tempC: 53, poeBudget: 370, stackCount: 1 },
  { name: 'SW-CLIN-DIST-01', octet: 21, site: 'Clínica X', vendor: 'dell_os6', model: 'Dell N3024', uplink: 'SW-HOSP-CORE-01', lat: 6.2, cpu: null, active: 14, firmware: 'OS6 6.7.1.20', serial: 'CN0K9X1201', uptimeDays: 67, tempC: 41, poeBudget: 0, stackCount: 1 },
  { name: 'SW-CLIN-ACC-02', octet: 22, site: 'Clínica X', vendor: 'dell_os6', model: 'Dell N1524P', uplink: 'SW-CLIN-DIST-01', lat: 7.0, cpu: null, active: 11, firmware: 'OS6 6.6.3.10', serial: 'CN0K9X1202', uptimeDays: 1, tempC: 47, poeBudget: 300, stackCount: 1 },
  { name: 'SW-ADM-DIST-01', octet: 31, site: 'Sede Adm', vendor: 'extreme_exos', model: 'ExtremeXOS X440-G2', uplink: 'SW-HOSP-CORE-01', lat: 9.4, cpu: null, active: 16, firmware: 'EXOS 31.7.2.28', serial: 'EX440G2-0881', uptimeDays: 143, tempC: 38, poeBudget: 380, stackCount: 1 },
  { name: 'SW-ADM-ACC-01', octet: 32, site: 'Sede Adm', vendor: 'extreme_exos', model: 'ExtremeXOS X440-G2', uplink: 'SW-ADM-DIST-01', lat: 10.1, cpu: null, active: 9, firmware: 'EXOS 30.7.1.1', serial: 'EX440G2-0882', uptimeDays: 215, tempC: 40, poeBudget: 380, stackCount: 1 },
];

const POSITIONS = [
  [50, 12],
  [22, 38],
  [10, 68],
  [34, 68],
  [50, 38],
  [56, 68],
  [78, 38],
  [84, 68],
];

const SEVERITY_LABELS = {
  0: 'EMERG',
  1: 'ALERT',
  2: 'CRIT',
  3: 'ERR',
  4: 'WARN',
  5: 'NOTICE',
  6: 'INFO',
  7: 'DEBUG',
};

export function createInitialState() {
  const state = {
    nextId: 1000,
    tokens: new Map(),
    users: [
      {
        id: 1,
        username: 'admin',
        password_hash: hashPassword('admin'),
        role: 'admin',
        created_at: utcIso(daysAgo(30)),
      },
      {
        id: 2,
        username: 'analista',
        password_hash: hashPassword('analista'),
        role: 'analyst',
        created_at: utcIso(daysAgo(20)),
      },
    ],
    sites: [
      { id: 1, name: 'Hospital', description: 'Switches do complexo hospitalar', color: '#10b981' },
      { id: 2, name: 'Clínica X', description: 'Unidade Clínica X', color: '#059669' },
      { id: 3, name: 'Sede Adm', description: 'Prédio administrativo', color: '#34d399' },
    ],
    switches: [],
    configSnapshots: new Map(), // switchId -> array of snapshots (newest first)
    syslogs: [],
    pingTargets: [],
    manualTopologies: [],
    sflowExporters: [],
    sflowInterfaces: [],
    knownNetworks: [],
    appRules: [
      { id: 1, name: 'PACS (DICOM)', protocol: 6, port_from: 104, port_to: 104 },
      { id: 2, name: 'ERP SQL', protocol: 6, port_from: 1433, port_to: 1433 },
    ],
    sflowDns: {
      enabled: true,
      servers: '10.0.0.10 10.0.0.11',
      cache_hours: 24,
      resolve_public: false,
      counts: { found: 38, missing: 12, failed: 1 },
    },
    firewalls: [],
    firewallLogs: [],
    firewallSettings: {
      tolerance_seconds: 120,
      max_clock_skew_seconds: 30,
    },
    alerts: [],
    alertCalendar: [],
    alertSettings: {
      enabled: true,
      timezone: 'America/Sao_Paulo',
      learning_days: 14,
      deviations: 4.5,
      mad_floor_pct: 15,
      open_windows: 3,
      close_windows: 3,
      min_excess_mbps: 25,
      min_excess_pps: 5000,
      critical_usage_pct: 80,
    },
    securityRules: [
      {
        kind: 'port_scan',
        title: 'Varredura de portas',
        about: 'Um host tenta muitas portas diferentes no mesmo destino',
        enabled: true,
        severity: 'warning',
        window_minutes: 10,
        status: 'active',
        ready_at: null,
        fields: [
          { key: 'min_ports', label: 'Mínimo de portas', kind: 'number', value: 25, min: 5, max: 1000, hint: 'Portas distintas na janela' },
        ],
      },
      {
        kind: 'host_sweep',
        title: 'Varredura de rede',
        about: 'Um host procura o mesmo serviço em muitos IPs',
        enabled: true,
        severity: 'warning',
        window_minutes: 10,
        status: 'active',
        ready_at: null,
        fields: [
          { key: 'min_hosts', label: 'Mínimo de destinos', kind: 'number', value: 20, min: 5, max: 1000, hint: 'IPs distintos na janela' },
        ],
      },
      {
        kind: 'syn_flood',
        title: 'Inundação SYN',
        about: 'Muitas tentativas de abertura TCP sem resposta',
        enabled: true,
        severity: 'critical',
        window_minutes: 5,
        status: 'active',
        ready_at: null,
        fields: [
          { key: 'min_syn_pps', label: 'Mínimo de SYN/s', kind: 'number', value: 1500, min: 100, max: 1000000, hint: 'Pacotes SYN por segundo' },
        ],
      },
      {
        kind: 'unauthorized_dns',
        title: 'DNS fora dos servidores autorizados',
        about: 'Consultas DNS indo para servidores externos ou desconhecidos',
        enabled: true,
        severity: 'warning',
        window_minutes: 15,
        status: 'active',
        ready_at: null,
        fields: [
          { key: 'allowed_servers', label: 'Servidores DNS autorizados', kind: 'networks', value: ['10.0.0.10', '10.0.0.11'], hint: 'IPs ou redes separadas por espaço' },
        ],
      },
      {
        kind: 'data_exfiltration',
        title: 'Saída atípica para a internet',
        about: 'Volume incomum enviado por um host para IPs públicos',
        enabled: true,
        severity: 'critical',
        window_minutes: 30,
        status: 'active',
        ready_at: null,
        fields: [
          { key: 'min_mb', label: 'Mínimo enviado (MB)', kind: 'number', value: 500, min: 50, max: 100000, hint: 'Volume estimado na janela' },
        ],
      },
      {
        kind: 'lateral_rdp_smb',
        title: 'Movimentação lateral (RDP/SMB)',
        about: 'Estação acessando múltiplos servidores em portas administrativas',
        enabled: true,
        severity: 'critical',
        window_minutes: 15,
        status: 'active',
        ready_at: null,
        fields: [
          { key: 'ports', label: 'Portas monitoradas', kind: 'ports', value: ['3389', '445', '5985'], hint: 'Portas TCP separadas por espaço' },
        ],
      },
    ],
    securityExceptions: [
      { id: 1, cidr: '10.0.0.20/32', name: 'Backup noturno do PACS', rules: ['data_exfiltration'] },
    ],
    capacitySettings: {
      limit_pct: 70,
      idle_pct: 5,
      min_history_days: 28,
      trend_days: 180,
      horizon_factor: 1.5,
      horizon_days: 365,
      min_day_coverage_pct: 70,
      currency: 'R$',
    },
    capacityCloud: {
      count: 6842,
      regions: ['sa-east-1', 'us-east-1', 'us-west-2', 'eu-west-1'],
      updated_at: utcIso(hoursAgo(6)),
      auto_update: true,
      error: null,
    },
    capacityPrices: [
      { id: 1, name: 'Saída da AWS (São Paulo)', src: 'aws:sa-east-1', dst: 'any', src_label: 'AWS sa-east-1', dst_label: 'Qualquer lugar', price_per_gb: 0.72, free_gb: 100 },
    ],
    dependencyPolicy: [
      { id: 1, name: 'Estações para servidores internos', action: 'allow', src: 'vlan:10', dst: 'net:10.0.0.0/24', src_label: 'VLAN 10', dst_label: '10.0.0.0/24', protocol: 6, port_from: 104, port_to: 1433 },
      { id: 2, name: 'Bloquear RDP da recepção para backup', action: 'deny', src: 'vlan:10', dst: 'net:10.0.0.50/32', src_label: 'VLAN 10', dst_label: '10.0.0.50/32', protocol: 6, port_from: 3389, port_to: 3389 },
    ],
    dependencySettings: {
      rare_samples: 3,
      internet_detail: 25,
    },
    diagnosticsSettings: {
      loss_warn_pct: 1.0,
      loss_critical_pct: 5.0,
      latency_limit_ms: 80,
      jitter_limit_ms: 30,
      stp_changes_per_hour: 4.0,
      port_errors_pct: 0.1,
      port_discards_pct: 0.5,
      port_min_events: 50,
    },
    toolsSettings: {
      external_lookups: true,
      analysts_can_test: true,
    },
    notificationChannels: [
      {
        id: 1,
        name: 'Equipe de redes (NOC)',
        kind: 'email',
        target: 'noc@hospital.local',
        enabled: true,
        group: 'all',
        min_severity: 'warning',
        include_details: false,
        send_closed: true,
        send_report: true,
        last_sent_at: utcIso(hoursAgo(2)),
        last_error: null,
      },
    ],
    notificationSilences: [],
    notificationSettings: {
      client_name: 'Complexo Hospitalar Demo',
      app_url: 'https://nettools.hospital.local',
      availability_goal: 99.5,
      group_minutes: 5,
      quiet_start: '23:00',
      quiet_end: '06:00',
      smtp_host: 'smtp.hospital.local',
      smtp_port: 587,
      smtp_security: 'starttls',
      smtp_from: 'nettools@hospital.local',
      smtp_user: 'nettools',
      has_password: true,
    },
    automation: {
      collect_enabled: true,
      collect_interval_minutes: 60,
      sflow_silent_minutes: 10,
      metrics_retention_days: 90,
      syslog_retention_days: 90,
      flow_retention_days: 30,
      firewall_retention_days: 30,
      dependency_retention_days: 90,
      flow_5m_retention_days: 90,
      flow_1h_retention_days: 365,
      app_log_retention_days: 60,
      last_collect_at: utcIso(minutesAgo(18)),
      last_collect_ok: 8,
      last_collect_failed: 0,
      last_collect_skipped: 0,
      next_collect_at: utcIso(new Date(Date.now() + 42 * 60 * 1000)),
      last_cleanup_at: utcIso(hoursAgo(9)),
      last_cleanup_removed: 14820,
      database_bytes: 184 * 1048576,
      collect_pending: false,
      progress: null,
      storage: {
        metrics_retention_days: { rows: 12480, oldest: utcIso(daysAgo(7)) },
        syslog_retention_days: { rows: 1072, oldest: utcIso(daysAgo(7)) },
        flow_retention_days: { rows: 48200, oldest: utcIso(daysAgo(15)) },
        firewall_retention_days: { rows: 3120, oldest: utcIso(daysAgo(3)) },
        dependency_retention_days: { rows: 1840, oldest: utcIso(daysAgo(15)) },
        flow_5m_retention_days: { rows: 18900, oldest: utcIso(daysAgo(29)) },
        flow_1h_retention_days: { rows: 6400, oldest: utcIso(daysAgo(150)) },
        app_log_retention_days: { rows: 86, oldest: utcIso(daysAgo(14)) },
      },
    },
    appLogs: [],
    aiSettings: {
      enabled: false,
      analysts_can_ask: false,
      provider: 'gemini',
      daily_limit: 50,
      max_steps: 6,
      timeout_seconds: 120,
      retention_days: 90,
      providers: [
        { kind: 'gemini', label: 'Google Gemini', model: 'gemini-2.5-flash', suggested_model: 'gemini-2.5-flash', has_key: false, key_url: 'https://aistudio.google.com/apikey' },
        { kind: 'anthropic', label: 'Anthropic Claude', model: 'claude-sonnet-4-20250514', suggested_model: 'claude-sonnet-4-20250514', has_key: false, key_url: 'https://console.anthropic.com/' },
        { kind: 'openai', label: 'OpenAI GPT', model: 'gpt-4o-mini', suggested_model: 'gpt-4o-mini', has_key: false, key_url: 'https://platform.openai.com/api-keys' },
        { kind: 'openrouter', label: 'OpenRouter', model: 'anthropic/claude-3.5-sonnet', suggested_model: 'anthropic/claude-3.5-sonnet', has_key: false, key_url: 'https://openrouter.ai/keys' },
      ],
    },
    aiQuestions: [],
  };

  seedDemoData(state);
  return state;
}

export function seedDemoData(state) {
  const rng = seededRandom(42);
  const siteByName = new Map(state.sites.map((s) => [s.name, s]));

  state.switches = [];
  state.configSnapshots = new Map();
  state.syslogs = [];
  state.pingTargets = [];
  state.manualTopologies = [];
  state.sflowExporters = [];
  state.sflowInterfaces = [];
  state.knownNetworks = [];
  state.firewalls = [];
  state.firewallLogs = [];
  state.alerts = [];
  state.appLogs = [];

  const byName = new Map();
  let portSeq = 1;
  let vlanSeq = 1;
  let macSeq = 1;
  let stpSeq = 1;
  let stpPortSeq = 1;
  let snapSeq = 1;
  let logSeq = 1;

  const hostOuis = ['f8b156', '3c5282', 'acde48', '001b21', '005056'];
  const phoneOuis = ['001ef7', '805ec0', 'd807b6'];
  const iotOuis = ['c056e3', '788a20', 'd807b6'];

  const makeMac = (ouiHex) => {
    const tail = Array.from({ length: 6 }, () => Math.floor(rng() * 16).toString(16)).join('');
    const full = `${ouiHex}${tail}`;
    return `${full.slice(0, 4)}.${full.slice(4, 8)}.${full.slice(8, 12)}`;
  };

  for (let idx = 0; idx < SWITCH_SPECS.length; idx++) {
    const spec = SWITCH_SPECS[idx];
    const site = siteByName.get(spec.site);
    const id = idx + 1;
    const vlansList = [
      { id: vlanSeq++, vlan_id: 10, name: 'CORP_DATA', status: 'active' },
      { id: vlanSeq++, vlan_id: 20, name: spec.site === 'Sede Adm' ? 'VOZ' : 'VOIP_MED', status: 'active' },
      { id: vlanSeq++, vlan_id: 99, name: 'MGMT_REDE', status: 'active' },
    ];
    // Intentional VLAN 30 gap: present on CORE-01 and ACC-02, missing on DIST-01!
    if (spec.name === 'SW-HOSP-CORE-01' || spec.name === 'SW-HOSP-ACC-02' || spec.name === 'SW-ADM-DIST-01') {
      vlansList.push({ id: vlanSeq++, vlan_id: 30, name: 'FINANCEIRO', status: 'active' });
    }
    if (spec.site === 'Hospital') {
      vlansList.push({ id: vlanSeq++, vlan_id: 40, name: 'WIRELESS_CORP', status: 'active' });
    }

    const sw = {
      id,
      name: spec.name,
      hostname: spec.name,
      ip_address: `192.0.2.${spec.octet}`,
      site_id: site?.id ?? null,
      site_name: site?.name ?? 'Sem localidade',
      vendor: spec.vendor,
      model: spec.model,
      image_url: '',
      protocol: 'ssh',
      port: 22,
      username: 'admin',
      status: 'online',
      base_latency: spec.lat,
      base_cpu: spec.cpu,
      uplink_to: spec.uplink,
      last_collected_at: utcIso(spec.name === 'SW-ADM-ACC-01' ? daysAgo(12) : hoursAgo(2)),
      hardware: {
        firmware_version: spec.firmware,
        serial_number: spec.serial,
        uptime_seconds: spec.uptimeDays * 86400 + (idx + 3) * 3712,
        temperature_c: spec.tempC,
        temp_status: spec.tempC >= 50 ? 'warn' : 'ok',
        fans: [
          { name: 'Fan 1', status: 'ok', rpm: 3820 + idx * 140 },
          { name: 'Fan 2', status: spec.name === 'SW-HOSP-ACC-02' ? 'warn' : 'ok', rpm: spec.name === 'SW-HOSP-ACC-02' ? 1480 : 3910 + idx * 110 },
        ],
        power_supplies: [
          { name: 'PSU 1 (Principal)', status: 'ok', watts: spec.poeBudget > 0 ? 440 : 120 },
          {
            name: 'PSU 2 (Redundante)',
            status: spec.name === 'SW-CLIN-ACC-02' ? 'fault' : spec.name.includes('-CORE-') || spec.name.includes('-DIST-') ? 'ok' : 'not_installed',
            watts: spec.name === 'SW-CLIN-ACC-02' ? 0 : spec.name.includes('-CORE-') || spec.name.includes('-DIST-') ? 440 : 0,
          },
        ],
        stack: {
          enabled: spec.stackCount > 1,
          members:
            spec.stackCount > 1
              ? [
                  { number: 1, role: 'Active', model: spec.model, serial: spec.serial, status: 'ready', priority: 15 },
                  { number: 2, role: 'Standby', model: spec.model, serial: `${spec.serial.slice(0, -1)}Z`, status: 'ready', priority: 10 },
                ]
              : [],
        },
        poe: {
          supported: spec.poeBudget > 0,
          budget_watts: spec.poeBudget,
          used_watts: 0,
        },
      },
      port_channels: [],
      ports: [],
      vlans: vlansList,
      mac_entries: [],
      stp_instances: [],
    };

    const allowedTrunkVlans =
      spec.name === 'SW-HOSP-DIST-01'
        ? '10,20,40,99'
        : spec.name === 'SW-HOSP-CORE-01' || spec.name === 'SW-HOSP-ACC-02'
        ? '10,20,30,40,99'
        : spec.name === 'SW-ADM-DIST-01'
        ? '10,20,30,99'
        : '10,20,99';

    let poeSum = 0;

    for (let i = 1; i <= 24; i++) {
      const pname = `Gi1/0/${i}`;
      const isUplink = i === 24;
      const up = isUplink || i < spec.active;
      let status = up ? 'up' : 'down';
      let speed = up ? 'a-1000' : 'auto';
      let duplex = up ? 'a-full' : 'auto';
      if (sw.name === 'SW-HOSP-ACC-02' && i === 20) status = 'err-disabled';
      if (sw.name === 'SW-ADM-ACC-01' && i === 5) {
        speed = 'a-100';
        duplex = 'a-half';
      }
      let kind = null;
      if (up && !isUplink) {
        kind = ['phone', 'host', 'host', 'ap'][i % 4];
      }

      const subnetThird = sw.site_name === 'Hospital' ? (sw.name.endsWith('01') ? 3 : 4) : sw.site_name === 'Clínica X' ? 6 : 1;
      const subnetFirstTwo = sw.site_name === 'Sede Adm' ? '10.20' : '10.10';
      const deviceIp = kind ? `${subnetFirstTwo}.${subnetThird}.${10 + i}` : null;
      const deviceName =
        kind === 'phone'
          ? `TEL-${sw.name.slice(3, 7)}-${String(i).padStart(2, '0')}`
          : kind === 'ap'
          ? `AP-${sw.name.slice(3, 7)}-${String(i).padStart(2, '0')}`
          : kind === 'host'
          ? `PC-${sw.name.slice(3, 7)}-${String(i).padStart(2, '0')}`
          : null;

      // PoE per port
      let poe = null;
      if (spec.poeBudget > 0 && !isUplink) {
        if (up && (kind === 'phone' || kind === 'ap')) {
          const watts = kind === 'ap' ? Number((14.2 + (i % 5) * 1.3).toFixed(1)) : Number((6.4 + (i % 4) * 0.9).toFixed(1));
          poeSum += watts;
          poe = {
            supported: true,
            status: 'delivering',
            watts,
            max_watts: 30.0,
            pd_class: kind === 'ap' ? 'Class 4 (PoE+)' : 'Class 3 (PoE)',
            device: kind === 'ap' ? 'UniFi / Cisco AP' : 'Cisco IP Phone 8841',
          };
        } else if (status === 'err-disabled') {
          poe = { supported: true, status: 'fault', watts: 0, max_watts: 30.0, pd_class: '-', device: 'Desligado por err-disabled' };
        } else {
          poe = { supported: true, status: 'off', watts: 0, max_watts: 30.0, pd_class: '-', device: null };
        }
      }

      // SFP / DDM on fiber uplinks (port 24)
      let sfp = null;
      if (isUplink) {
        const degraded = sw.name === 'SW-CLIN-DIST-01';
        sfp = {
          present: true,
          model: degraded ? 'GLC-LH-SMD (1000BASE-LX)' : 'SFP-10G-SR / GLC-SX-MMD',
          vendor: sw.vendor.startsWith('cisco') ? 'Cisco Systems' : sw.vendor.startsWith('dell') ? 'Dell Networking' : 'Extreme Networks',
          serial: `FNS24${String(sw.id).padStart(2, '0')}9${i}`,
          wavelength_nm: degraded ? 1310 : 850,
          tx_dbm: degraded ? -6.2 : Number((-2.4 - (sw.id % 4) * 0.3).toFixed(1)),
          rx_dbm: degraded ? -18.4 : Number((-3.8 - (sw.id % 5) * 0.6).toFixed(1)),
          temp_c: degraded ? 58.2 : Number((34.5 + (sw.id % 6) * 1.4).toFixed(1)),
          voltage_v: 3.28,
          status: degraded ? 'warn' : 'ok',
          note: degraded ? 'Sinal RX próximo ao limiar mínimo (-19 dBm). Verifique limpeza/atenuação da fibra.' : 'Potência óptica dentro da faixa nominal.',
        };
      }

      // Realistic port counters
      const faultyCrc = (sw.name === 'SW-ADM-ACC-01' && i === 5) || (sw.name === 'SW-HOSP-ACC-01' && i === 8);
      const highDrops = sw.name === 'SW-HOSP-ACC-01' && isUplink;
      const counters = {
        in_packets: up ? 1400000 + sw.id * 95000 + i * 31400 : 0,
        out_packets: up ? 1150000 + sw.id * 82000 + i * 24100 : 0,
        in_bytes: up ? 1640000000 + sw.id * 110000000 + i * 38000000 : 0,
        out_bytes: up ? 1120000000 + sw.id * 89000000 + i * 26000000 : 0,
        crc_errors: faultyCrc ? (sw.name === 'SW-ADM-ACC-01' ? 1842 : 436) : 0,
        input_errors: faultyCrc ? (sw.name === 'SW-ADM-ACC-01' ? 2110 : 512) : 0,
        output_drops: highDrops ? 8420 : faultyCrc ? 190 : 0,
        collisions: sw.name === 'SW-ADM-ACC-01' && i === 5 ? 942 : 0,
        rate_in_bps: up ? (isUplink ? 245000000 : 1850000 + i * 140000) : 0,
        rate_out_bps: up ? (isUplink ? 148000000 : 940000 + i * 95000) : 0,
      };

      const port = {
        id: portSeq++,
        switch_id: sw.id,
        name: pname,
        description: isUplink
          ? `Uplink ${spec.uplink || 'WAN'}`
          : sw.name === 'SW-HOSP-ACC-02' && i === 2
          ? 'Financeiro 02'
          : kind === 'ap'
          ? `Access Point ${String(i).padStart(2, '0')}`
          : up
          ? `Ponto ${String(i).padStart(2, '0')}`
          : null,
        status,
        port_type: isUplink ? 'trunk' : 'access',
        native_vlan: isUplink ? 99 : sw.name === 'SW-HOSP-ACC-02' && i === 2 ? 30 : kind === 'phone' ? 20 : kind === 'ap' && spec.site === 'Hospital' ? 40 : 10,
        allowed_vlans: isUplink ? allowedTrunkVlans : null,
        speed,
        duplex,
        is_uplink: isUplink,
        uplink_remote_device: isUplink ? spec.uplink : null,
        uplink_remote_port: isUplink && spec.uplink ? `Te1/1/${(sw.id % 8) + 1}` : null,
        connected_device_type: kind === 'ap' ? 'host' : kind,
        connected_device_name: deviceName,
        connected_device_ip: deviceIp,
        poe,
        sfp,
        counters,
        err_disable_reason: status === 'err-disabled' ? 'bpduguard' : null,
      };
      sw.ports.push(port);

      if (up && !isUplink) {
        const isHub = sw.name === 'SW-CLIN-ACC-02' && i === 7;
        const macCount = isHub ? 9 : 1;
        for (let m = 0; m < macCount; m++) {
          const oui =
            kind === 'phone'
              ? phoneOuis[(i + m) % phoneOuis.length]
              : kind === 'ap'
              ? iotOuis[(i + m) % iotOuis.length]
              : hostOuis[(i + m) % hostOuis.length];
          const mac = makeMac(oui);
          const entryIp = m === 0 ? deviceIp : `${subnetFirstTwo}.${subnetThird}.${140 + m}`;
          const entryHost = m === 0 ? deviceName : `HUB-DISP-${m + 1}`;
          sw.mac_entries.push({
            id: macSeq++,
            switch_id: sw.id,
            port_id: port.id,
            mac_address: mac,
            vendor_oui: lookupOui(mac),
            ip_address: entryIp,
            hostname: entryHost,
            arp_source: 'SW-HOSP-CORE-01',
            arp_age_min: Math.floor(rng() * 18) + 1,
            vlan_id: port.native_vlan,
            port_name: pname,
            is_uplink: false,
            entry_type: 'dynamic',
          });
        }
      }
    }

    sw.hardware.poe.used_watts = Number(poeSum.toFixed(1));

    // Config snapshots
    const guarded = sw.name === 'SW-HOSP-ACC-02' ? 0 : 21;
    let guardedBlocks = '';
    for (let p = 3; p < guarded; p++) {
      guardedBlocks += `interface Gi1/0/${p}\n spanning-tree portfast\n spanning-tree bpduguard enable\n storm-control broadcast level 5\n!\n`;
    }
    const baseCfg = `! Running configuration for ${sw.name}\nhostname ${sw.name}\n! Firmware: ${spec.firmware} | Serial: ${spec.serial}\n!\nvlan 10\n name CORP_DATA\nvlan 20\n name ${spec.site === 'Sede Adm' ? 'VOZ' : 'VOIP_MED'}\nvlan 99\n name MGMT_REDE\n!\ninterface Gi1/0/2\n description Estacao 02\n switchport access vlan 10\n spanning-tree bpduguard enable\n!\ninterface Gi1/0/24\n description Uplink ${spec.uplink || 'WAN'}\n switchport mode trunk\n switchport trunk native vlan 99\n switchport trunk allowed vlan ${allowedTrunkVlans}\n!\n${guardedBlocks}snmp-server community prod-ro-secret RO\nntp server 192.0.2.250\nlogging host 192.0.2.240\n!\nend`;
    const changedCfg = baseCfg
      .replace(`vlan 20\n name ${spec.site === 'Sede Adm' ? 'VOZ' : 'VOIP_MED'}\n`, `vlan 20\n name ${spec.site === 'Sede Adm' ? 'VOZ' : 'VOIP_MED'}\nvlan 30\n name FINANCEIRO\n`)
      .replace('Estacao 02\n switchport access vlan 10', 'Financeiro 02\n switchport access vlan 30');

    const changeDay = sw.name === 'SW-HOSP-ACC-02' ? 0 : sw.name === 'SW-HOSP-CORE-01' ? 3 : null;
    const snaps = [];
    let prevText = null;
    for (let d = 6; d >= 0; d--) {
      const text = changeDay !== null && d <= changeDay ? changedCfg : baseCfg;
      const changed = prevText !== null && prevText !== text;
      const when = daysAgo(d);
      snaps.push({
        id: snapSeq++,
        switch_id: sw.id,
        switch_name: sw.name,
        snapshot_date: utcDate(when),
        raw_config: text,
        changed_from_previous: changed,
        lines_added: changed ? 4 : prevText === null ? text.split('\n').length : 0,
        lines_removed: changed ? 2 : 0,
        created_at: utcIso(when),
        prev_config: prevText,
        prev_date: prevText ? utcDate(daysAgo(d + 1)) : null,
      });
      prevText = text;
    }
    state.configSnapshots.set(sw.id, snaps.reverse());

    state.switches.push(sw);
    byName.set(sw.name, sw);
  }

  // Add reverse uplink ports on upstream switches + Port-Channels (LACP/LAG) + transit MACs on uplinks
  for (const sw of state.switches) {
    if (sw.uplink_to && byName.has(sw.uplink_to)) {
      const parent = byName.get(sw.uplink_to);
      const revName = `Te1/1/${(sw.id % 8) + 1}`;
      const revPort = {
        id: portSeq++,
        switch_id: parent.id,
        name: revName,
        description: `Para ${sw.name}`,
        status: 'up',
        port_type: 'trunk',
        native_vlan: sw.name === 'SW-HOSP-ACC-02' ? 1 : 99,
        allowed_vlans: parent.name === 'SW-HOSP-DIST-01' ? '10,20,40,99' : '10,20,30,40,99',
        speed: 'a-10000',
        duplex: 'a-full',
        is_uplink: true,
        uplink_remote_device: sw.name,
        uplink_remote_port: 'Gi1/0/24',
        connected_device_type: null,
        connected_device_name: null,
        connected_device_ip: null,
        poe: null,
        sfp: {
          present: true,
          model: 'SFP-10G-SR',
          vendor: 'Cisco Systems',
          serial: `FNS99${String(parent.id).padStart(2, '0')}${sw.id}`,
          wavelength_nm: 850,
          tx_dbm: -2.1,
          rx_dbm: sw.name === 'SW-CLIN-DIST-01' ? -17.9 : -3.4,
          temp_c: 36.2,
          voltage_v: 3.31,
          status: sw.name === 'SW-CLIN-DIST-01' ? 'warn' : 'ok',
          note: sw.name === 'SW-CLIN-DIST-01' ? 'Atenuação detectada no par de fibra para SW-CLIN-DIST-01.' : 'Potência óptica nominal.',
        },
        counters: {
          in_packets: 8420000 + sw.id * 410000,
          out_packets: 7910000 + sw.id * 390000,
          in_bytes: 9120000000,
          out_bytes: 8640000000,
          crc_errors: 0,
          input_errors: 0,
          output_drops: 0,
          collisions: 0,
          rate_in_bps: 312000000,
          rate_out_bps: 268000000,
        },
        err_disable_reason: null,
      };
      parent.ports.push(revPort);

      // Add a couple of transit MAC entries learned on parent's uplink port (so edge-only filter has real effect)
      for (const childMac of sw.mac_entries.slice(0, 3)) {
        parent.mac_entries.push({
          id: macSeq++,
          switch_id: parent.id,
          port_id: revPort.id,
          mac_address: childMac.mac_address,
          vendor_oui: childMac.vendor_oui,
          ip_address: childMac.ip_address,
          hostname: childMac.hostname,
          arp_source: 'SW-HOSP-CORE-01',
          arp_age_min: childMac.arp_age_min,
          vlan_id: childMac.vlan_id,
          port_name: revPort.name,
          is_uplink: true,
          entry_type: 'dynamic',
        });
      }
    }
  }

  // Port-Channels (LACP / LAG)
  const coreSw = byName.get('SW-HOSP-CORE-01');
  const hospDist = byName.get('SW-HOSP-DIST-01');
  const clinDist = byName.get('SW-CLIN-DIST-01');
  const admDist = byName.get('SW-ADM-DIST-01');
  if (coreSw) {
    coreSw.port_channels = [
      {
        name: 'Po1',
        description: 'Uplink Agregado SW-HOSP-DIST-01',
        protocol: 'LACP (802.3ad)',
        status: 'up',
        mode: 'trunk',
        aggregate_speed: '20 Gbps',
        remote_device: 'SW-HOSP-DIST-01',
        members: [
          { port: 'Te1/1/3', status: 'bundled', speed: '10G', lacp_state: 'Active / Sync' },
          { port: 'Te1/1/4', status: 'bundled', speed: '10G', lacp_state: 'Active / Sync' },
        ],
      },
      {
        name: 'Po2',
        description: 'Firewall HA (FW-HOSP-01)',
        protocol: 'LACP (802.3ad)',
        status: 'up',
        mode: 'trunk',
        aggregate_speed: '2 Gbps',
        remote_device: 'FW-HOSP-01',
        members: [
          { port: 'Gi1/0/21', status: 'bundled', speed: '1G', lacp_state: 'Active / Sync' },
          { port: 'Gi1/0/22', status: 'bundled', speed: '1G', lacp_state: 'Active / Sync' },
        ],
      },
    ];
  }
  if (hospDist) {
    hospDist.port_channels = [
      {
        name: 'Po1',
        description: 'Core Hospital (SW-HOSP-CORE-01)',
        protocol: 'LACP (802.3ad)',
        status: 'up',
        mode: 'trunk',
        aggregate_speed: '20 Gbps',
        remote_device: 'SW-HOSP-CORE-01',
        members: [
          { port: 'Te1/1/1', status: 'bundled', speed: '10G', lacp_state: 'Active / Sync' },
          { port: 'Te1/1/2', status: 'bundled', speed: '10G', lacp_state: 'Active / Sync' },
        ],
      },
    ];
  }
  if (clinDist) {
    clinDist.port_channels = [
      {
        name: 'Po2',
        description: 'Link redundante SW-CLIN-ACC-02',
        protocol: 'LACP (802.3ad)',
        status: 'degraded',
        mode: 'trunk',
        aggregate_speed: '1 Gbps (degradado de 2 Gbps)',
        remote_device: 'SW-CLIN-ACC-02',
        members: [
          { port: 'Te1/1/7', status: 'bundled', speed: '1G', lacp_state: 'Active / Sync' },
          { port: 'Te1/1/8', status: 'suspended', speed: '1G', lacp_state: 'LACP timeout (sem resposta do par)' },
        ],
      },
    ];
  }
  if (admDist) {
    admDist.port_channels = [
      {
        name: 'LAG-1',
        description: 'Tronco Core Hospital',
        protocol: 'LACP (802.3ad)',
        status: 'up',
        mode: 'trunk',
        aggregate_speed: '2 Gbps',
        remote_device: 'SW-HOSP-CORE-01',
        members: [
          { port: 'Gi1/0/23', status: 'bundled', speed: '1G', lacp_state: 'Active / Sync' },
          { port: 'Gi1/0/24', status: 'bundled', speed: '1G', lacp_state: 'Active / Sync' },
        ],
      },
    ];
  }

  // STP instances
  const rootSw = byName.get('SW-HOSP-CORE-01');
  for (const sw of state.switches) {
    if (sw.vendor === 'extreme_exos') continue;
    const dell = sw.vendor === 'dell_os6';
    const vlans = dell ? [0] : [10, 20];
    const unstable = sw.name === 'SW-HOSP-ACC-02';
    for (const v of vlans) {
      const isRoot = sw.id === rootSw.id;
      sw.stp_instances.push({
        id: stpSeq++,
        switch_id: sw.id,
        vlan_id: v,
        mode: dell ? 'rstp' : 'rapid-pvst',
        is_root_bridge: isRoot,
        root_priority: 32768 + v,
        root_address: `0011.aaaa.${String(rootSw.id).padStart(4, '0')}`,
        bridge_priority: 32768 + v,
        bridge_address: `0011.aaaa.${String(sw.id).padStart(4, '0')}`,
        root_port: isRoot ? null : 'Gi1/0/24',
        topology_changes: unstable ? 412 : 6,
        changes_per_hour: unstable ? 18.0 : 0.1,
        last_change_at: utcIso(unstable ? minutesAgo(9) : hoursAgo(10.5)),
        collected_at: utcIso(hoursAgo(1)),
        ports: [1, 2, 23, 24].map((p) => ({
          id: stpPortSeq++,
          interface: `Gi1/0/${p}`,
          role: p === 24 && !isRoot ? 'root' : p === 23 && unstable ? 'alternate' : 'designated',
          state: p === 23 && unstable ? 'blocking' : 'forwarding',
          cost: 4,
          priority: 128,
        })),
      });
    }
  }

  // Syslogs
  const pushSyslog = (sw, when, severity, mnemonic, message) => {
    state.syslogs.push({
      id: logSeq++,
      switch_id: sw.id,
      switch_name: sw.name,
      source_ip: sw.ip_address,
      facility: 23,
      severity,
      severity_label: SEVERITY_LABELS[severity] || 'INFO',
      mnemonic,
      message,
      raw_message: `<${184 + severity}>${sw.name}: %${mnemonic}: ${message}`,
      timestamp: utcIso(when),
      received_at: utcIso(when),
    });
  };

  const routine = [
    [6, 'SYS-6-LOGGINGHOST_STARTSTOP', 'Logging to host started'],
    [5, 'SYS-5-CONFIG_I', 'Configured from console by admin on vty0'],
    [6, 'SEC_LOGIN-6-LOGIN_SUCCESS', 'Login Success [user: admin]'],
    [5, 'LINEPROTO-5-UPDOWN', 'Line protocol on Interface GigabitEthernet1/0/{p}, changed state to up'],
    [6, 'ILPOWER-6-POWER_GRANTED', 'Interface Gi1/0/{p}: Power granted'],
    [4, 'CDP-4-NATIVE_VLAN_MISMATCH', 'Native VLAN mismatch discovered on GigabitEthernet1/0/{p}'],
  ];

  for (const sw of state.switches) {
    for (let i = 0; i < 24; i++) {
      const when = minutesAgo(Math.floor(rng() * 7 * 24 * 60) + 5);
      const pick = routine[Math.floor(rng() * routine.length)];
      const p = Math.floor(rng() * 23) + 1;
      pushSyslog(sw, when, pick[0], pick[1], pick[2].replace('{p}', String(p)));
    }
  }

  const flapping = byName.get('SW-HOSP-ACC-01');
  for (let i = 0; i < 12; i++) {
    pushSyslog(
      flapping,
      minutesAgo(200 - i * 6),
      3,
      'LINK-3-UPDOWN',
      `Interface GigabitEthernet1/0/8, changed state to ${i % 2 === 0 ? 'down' : 'up'}`
    );
  }
  pushSyslog(byName.get('SW-CLIN-DIST-01'), hoursAgo(10.5), 3, 'LINK-3-UPDOWN', 'Interface Gi1/0/3, changed state to down');
  pushSyslog(byName.get('SW-CLIN-DIST-01'), hoursAgo(10.49), 4, 'SPANTREE-4-TOPOCHANGE', 'Topology change detected on VLAN 10');
  pushSyslog(byName.get('SW-HOSP-CORE-01'), hoursAgo(10.48), 4, 'SPANTREE-4-TOPOCHANGE', 'Topology change detected on VLAN 10');
  pushSyslog(byName.get('SW-ADM-DIST-01'), hoursAgo(10.47), 4, 'SPANTREE-4-TOPOCHANGE', 'Topology change detected on VLAN 10');

  const disabledSw = byName.get('SW-HOSP-ACC-02');
  pushSyslog(disabledSw, hoursAgo(3), 4, 'PM-4-ERR_DISABLE', 'bpduguard error detected on Gi1/0/20, putting Gi1/0/20 in err-disable state');
  for (let i = 0; i < 9; i++) {
    pushSyslog(
      disabledSw,
      minutesAgo(170 - i * 17),
      4,
      'SW_MATM-4-MACFLAP_NOTIF',
      'Host 0011.2233.4455 in vlan 10 is flapping between port Gi1/0/20 and port Gi1/0/24'
    );
  }
  state.syslogs.sort((a, b) => (a.received_at < b.received_at ? 1 : -1));

  // Ping targets
  state.pingTargets = [
    { id: 1, name: 'Internet (operadora)', address: '192.0.2.201', latency_limit_ms: null, enabled: true, base_lat: 14.2, jitter: 1.5, loss: 0.2 },
    { id: 2, name: 'Filial Norte (VPN)', address: '192.0.2.202', latency_limit_ms: 80, enabled: true, base_lat: 43.8, jitter: 6.4, loss: 6.8 },
    { id: 3, name: 'Servidor do ERP', address: '192.0.2.203', latency_limit_ms: 20, enabled: true, base_lat: 1.3, jitter: 0.2, loss: 0.0 },
  ];

  // Manual topology
  const nodes = SWITCH_SPECS.map((spec, i) => ({
    id: i + 1,
    switch_id: byName.get(spec.name).id,
    label: spec.name,
    icon: 'switch',
    color: '#10b981',
    x: POSITIONS[i][0],
    y: POSITIONS[i][1],
  }));
  const nodeByName = new Map(nodes.map((n) => [n.label, n.id]));
  const edges = [];
  let edgeId = 1;
  for (const spec of SWITCH_SPECS) {
    if (spec.uplink) {
      edges.push({ id: edgeId++, from_node_id: nodeByName.get(spec.uplink), to_node_id: nodeByName.get(spec.name) });
    }
  }
  state.manualTopologies = [
    {
      id: 1,
      name: 'Topologia Geral (Demo)',
      background_image_url: null,
      background_data: null,
      background_mime: null,
      updated_at: utcIso(hoursAgo(2)),
      nodes,
      edges,
    },
  ];

  // sFlow exporters & interfaces
  let expId = 1;
  let ifId = 1;
  const accSwitches = state.switches.filter((s) => s.name.includes('-ACC-'));
  for (const sw of accSwitches) {
    const isClin = sw.name === 'SW-CLIN-ACC-02';
    state.sflowExporters.push({
      id: expId++,
      agent_ip: sw.ip_address,
      switch_id: sw.id,
      switch_name: sw.name,
      status: 'ok',
      accepted: true,
      last_seen: utcIso(minutesAgo(1)),
      sampling_rate: 2048,
      datagrams: 43200,
      lost: isClin ? 820 : 12,
      lost_pct: isClin ? 1.86 : 0.03,
      flow_samples: 124800,
      counter_samples: 57600,
      agent_drops: 0,
      restarts: 0,
    });

    const chosen = [
      ...sw.ports.filter((p) => p.is_uplink).slice(0, 1),
      ...sw.ports.filter((p) => !p.is_uplink && p.status === 'up').slice(0, 4),
    ];
    chosen.forEach((p, idx) => {
      const id = ifId++;
      const isUplink = p.is_uplink;
      const inBps = isUplink ? (sw.name === 'SW-HOSP-ACC-01' ? 420e6 : isClin ? 248e6 : 195e6) : 18e6 + idx * 9e6;
      const wrong = sw.name === 'SW-HOSP-ACC-02' && idx === 1;
      const estInBps = wrong ? inBps * 0.52 : inBps * 0.98;
      state.sflowInterfaces.push({
        id,
        agent_ip: sw.ip_address,
        switch_id: sw.id,
        switch_name: sw.name,
        site_id: sw.site_id,
        site_name: sw.site_name,
        if_index: idx + 1,
        name: p.name,
        name_source: 'mac',
        speed_bps: 1e9,
        capacity_bps: isUplink && isClin ? 400e6 : null,
        oper_up: true,
        role_auto: isUplink ? 'internal' : 'access',
        role_manual: null,
        role: isUplink ? 'internal' : 'access',
        in_bps: inBps,
        est_in_bps: estInBps,
        out_bps: inBps * 0.58,
        peak_pct: isUplink ? (sw.name === 'SW-HOSP-ACC-01' ? 91 : isClin ? 68 : 42) : 12,
        errors: sw.name === 'SW-HOSP-ACC-02' && idx === 1 ? 14 : 0,
        discards: isClin && isUplink ? 128 : 0,
        check: wrong
          ? { result: 'off', diff_pct: -48.0, margin_pct: 12 }
          : { result: 'ok', diff_pct: -2.1, margin_pct: 11 },
      });
    });
  }

  // Known networks
  state.knownNetworks = [
    { id: 1, cidr: '10.0.0.0/24', name: 'Servidores', site_id: 1, vlan: 30, critical: false },
    { id: 2, cidr: '10.0.0.20/32', name: 'PACS', site_id: 1, vlan: null, critical: true },
    { id: 3, cidr: '10.0.0.30/32', name: 'Servidor ERP', site_id: 1, vlan: 30, critical: true },
  ];

  // Firewalls
  state.firewalls = [
    {
      id: 1,
      name: 'FW-HOSP-01',
      source_ip: '10.0.0.1',
      vendor: 'fortigate',
      vendor_label: 'FortiGate',
      timezone: 'America/Sao_Paulo',
      authorized: true,
      status: 'ok',
      last_log_at: utcIso(minutesAgo(1)),
      clock: 'ok',
      clock_offset: 0.4,
    },
  ];
  state.firewallLogs = [
    { id: 1, last_at: utcIso(minutesAgo(6)), records: 38, action: 'blocked', src_ip: '10.10.3.15', nat_src_ip: null, dst_ip: '10.0.0.30', nat_dst_ip: null, service: 'TCP 445 / 3389 / 1433', user: 'recepcao03', rule: 'Bloqueio implícito (ID 0)', firewall: 'FW-HOSP-01' },
    { id: 2, last_at: utcIso(minutesAgo(8)), records: 14, action: 'allowed', src_ip: '10.10.3.12', nat_src_ip: '203.0.113.10', dst_ip: '142.250.79.46', nat_dst_ip: null, service: 'HTTPS', user: 'enfermagem04', rule: 'Internet (ID 12)', firewall: 'FW-HOSP-01' },
    { id: 3, last_at: utcIso(minutesAgo(12)), records: 21, action: 'allowed', src_ip: '10.10.4.11', nat_src_ip: '203.0.113.10', dst_ip: '52.95.163.20', nat_dst_ip: null, service: 'HTTPS (AWS S3)', user: 'ti.backup', rule: 'Cloud AWS (ID 18)', firewall: 'FW-HOSP-01' },
    { id: 4, last_at: utcIso(minutesAgo(19)), records: 9, action: 'allowed', src_ip: '10.10.3.10', nat_src_ip: '203.0.113.10', dst_ip: '200.160.2.3', nat_dst_ip: null, service: 'HTTPS', user: 'recepcao01', rule: 'Internet (ID 12)', firewall: 'FW-HOSP-01' },
    { id: 5, last_at: utcIso(minutesAgo(28)), records: 6, action: 'blocked', src_ip: '10.10.6.14', nat_src_ip: null, dst_ip: '10.0.0.50', nat_dst_ip: null, service: 'RDP (3389)', user: 'clinica02', rule: 'Isolamento Backup (ID 4)', firewall: 'FW-HOSP-01' },
  ];

  // Alerts
  const hospAcc1Uplink = state.sflowInterfaces.find((i) => i.switch_name === 'SW-HOSP-ACC-01' && i.role === 'internal') || state.sflowInterfaces[0];
  state.alerts = [
    {
      id: 1,
      kind: 'traffic',
      severity: 'critical',
      started_at: utcIso(minutesAgo(45)),
      ended_at: null,
      verdict: null,
      hypothesis: 'Transferência intensa de imagens PACS (SMB/445) ocupando 91% do uplink do andar.',
      links: [
        {
          interface_id: hospAcc1Uplink.id,
          name: hospAcc1Uplink.name,
          switch_name: 'SW-HOSP-ACC-01',
          site_name: 'Hospital',
          metric: 'in_bps',
          metric_label: 'Entrada',
          expected: 185e6,
          current: 912e6,
          peak: 938e6,
          started_at: utcIso(minutesAgo(45)),
          ended_at: null,
        },
      ],
      evidence: {
        samples: 1842,
        sources: [
          { ip: '10.0.0.20', name: 'PACS', pct: 84, place: 'Servidores, VLAN 30' },
          { ip: '10.0.0.10', name: 'AD / Arquivos', pct: 11, place: 'Servidores, VLAN 30' },
        ],
        destinations: [
          { ip: '10.10.3.12', name: 'PC-HOSP-12', pct: 81, place: 'SW-HOSP-ACC-01 Gi1/0/4' },
          { ip: '10.10.3.11', name: 'PC-HOSP-11', pct: 14, place: 'SW-HOSP-ACC-01 Gi1/0/3' },
        ],
        services: [
          { label: 'SMB (445)', pct: 86 },
          { label: 'HTTPS (443)', pct: 9 },
          { label: 'PACS (104)', pct: 5 },
        ],
      },
    },
    {
      id: 2,
      kind: 'port_scan',
      title: 'Varredura de portas',
      severity: 'warning',
      subject: '10.10.3.15',
      subject_name: 'PC-HOSP-15',
      started_at: utcIso(minutesAgo(40)),
      ended_at: null,
      verdict: null,
      hypothesis: 'O host 10.10.3.15 tentou conexões TCP SYN em 118 portas distintas do Servidor ERP (10.0.0.30) em 40 minutos.',
      evidence: {
        samples: 120,
        facts: [
          { label: 'Portas distintas', text: '118' },
          { label: 'Destinos atingidos', text: '1' },
          { label: 'Pacotes SYN est.', text: '245.760' },
        ],
        lists: [
          {
            title: 'Destinos mais visados',
            rows: [{ ip: '10.0.0.30', name: 'Servidor ERP', value: 118, text: '118 portas' }],
          },
          {
            title: 'Portas mais tentadas',
            rows: [
              { label: 'TCP 445 (SMB)', value: 18, text: '18 amostras' },
              { label: 'TCP 1433 (SQL)', value: 15, text: '15 amostras' },
              { label: 'TCP 3389 (RDP)', value: 12, text: '12 amostras' },
              { label: 'TCP 22 (SSH)', value: 10, text: '10 amostras' },
            ],
          },
        ],
      },
    },
    {
      id: 3,
      kind: 'traffic',
      severity: 'warning',
      started_at: utcIso(hoursAgo(14)),
      ended_at: utcIso(hoursAgo(12)),
      verdict: 'expected',
      hypothesis: 'Backup noturno do servidor PACS para o servidor de backup (SMB/445).',
      links: [
        {
          interface_id: hospAcc1Uplink.id,
          name: 'Gi1/0/24',
          switch_name: 'SW-HOSP-DIST-01',
          site_name: 'Hospital',
          metric: 'out_bps',
          metric_label: 'Saída',
          expected: 90e6,
          current: 110e6,
          peak: 640e6,
          started_at: utcIso(hoursAgo(14)),
          ended_at: utcIso(hoursAgo(12)),
        },
      ],
      evidence: {
        samples: 2400,
        sources: [{ ip: '10.0.0.20', name: 'PACS', pct: 95, place: 'Servidores' }],
        destinations: [{ ip: '10.0.0.50', name: 'SRV-BACKUP-01', pct: 95, place: 'Servidores' }],
        services: [{ label: 'SMB (445)', pct: 97 }],
      },
    },
  ];

  // App logs
  state.appLogs = [
    { id: 1, level: 'info', source: 'scheduled_collection', switch_name: null, message: 'Coleta agendada concluída: 8 switches atualizados, 0 falhas.', created_at: utcIso(minutesAgo(18)) },
    { id: 2, level: 'warning', source: 'syslog_correlation', switch_name: 'SW-HOSP-ACC-02', message: 'Detectada oscilação de MAC (MACFLAP) entre Gi1/0/20 e Gi1/0/24.', created_at: utcIso(minutesAgo(35)) },
    { id: 3, level: 'warning', source: 'config_snapshot', switch_name: 'SW-HOSP-ACC-02', message: 'Alteração de configuração detectada (+4/-2 linhas).', created_at: utcIso(hoursAgo(2)) },
    { id: 4, level: 'error', source: 'ping_monitor', switch_name: 'SW-CLIN-ACC-02', message: 'Switch sem resposta durante 90 minutos na janela anterior.', created_at: utcIso(hoursAgo(9)) },
    { id: 5, level: 'info', source: 'cleanup', switch_name: null, message: 'Limpeza diária executada: 14.820 registros antigos removidos.', created_at: utcIso(hoursAgo(9)) },
    { id: 6, level: 'info', source: 'auth', switch_name: null, message: 'Ambiente de demonstração inicializado no servidor Node.js.', created_at: utcIso(hoursAgo(12)) },
  ];
}
