import express from 'express';
import crypto from 'node:crypto';
import dns from 'node:dns/promises';
import net from 'node:net';
import {
  createInitialState,
  seedDemoData,
  hashPassword,
  verifyPassword,
  lookupOui,
  utcIso,
  utcDate,
  minutesAgo,
  hoursAgo,
  daysAgo,
} from './demoData.js';
import {
  buildVendorCli,
  buildFindingCli,
  runCableTdr,
  samplePortCounters,
  buildVlanExplorer,
  computePathTrace,
  runTraceroute,
} from './switchTroubleshoot.js';

function nextId(state) {
  state.nextId += 1;
  return state.nextId;
}

function addAppLog(state, level, source, message, switchName = null) {
  state.appLogs.unshift({
    id: nextId(state),
    level,
    source,
    switch_name: switchName,
    message,
    created_at: utcIso(),
  });
  if (state.appLogs.length > 300) state.appLogs.length = 300;
}

function makeBuckets(hours) {
  const h = Math.max(1, Number(hours) || 24);
  const bucketSeconds = h <= 1 ? 120 : h <= 6 ? 900 : h <= 24 ? 3600 : h <= 168 ? 14400 : 86400;
  const count = Math.min(48, Math.max(12, Math.round((h * 3600) / bucketSeconds)));
  const nowSec = Math.floor(Date.now() / 1000);
  const end = Math.floor(nowSec / bucketSeconds) * bucketSeconds;
  const buckets = [];
  for (let i = count - 1; i >= 0; i--) {
    buckets.push(end - i * bucketSeconds);
  }
  return { buckets, bucketSeconds };
}

function wave(seed, idx, amp = 1) {
  return Math.sin(idx * 0.55 + seed * 1.37) * 0.6 * amp + Math.cos(idx * 0.23 + seed * 0.71) * 0.4 * amp;
}

function computeSimpleDiff(oldText, newText) {
  const a = String(oldText || '').split('\n');
  const b = String(newText || '').split('\n');
  const lines = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({ op: 'ctx', text: a[i] });
      i += 1;
      j += 1;
    } else if (j < b.length && !a.slice(i, i + 4).includes(b[j])) {
      lines.push({ op: 'add', text: b[j] });
      j += 1;
    } else if (i < a.length) {
      lines.push({ op: 'del', text: a[i] });
      i += 1;
    } else {
      lines.push({ op: 'add', text: b[j] });
      j += 1;
    }
  }
  return lines;
}

function maskSecrets(raw) {
  return String(raw || '')
    .replace(/(password|secret|community|key)\s+\S+/gi, '$1 <oculto>')
    .replace(/(snmp-server community)\s+\S+/gi, '$1 <oculto>');
}

function readRawBody(req, maxBytes = 20 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let total = 0;
    req.on('data', (chunk) => {
      total += chunk.length;
      if (total > maxBytes) {
        reject(Object.assign(new Error('Arquivo muito grande.'), { status: 413 }));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function parseMultipartFile(buffer, contentType) {
  const match = /boundary=(?:"([^"]+)"|([^;]+))/i.exec(contentType || '');
  if (!match) return { data: buffer, mime: contentType || 'application/octet-stream', filename: 'upload' };
  const boundary = Buffer.from(`--${match[1] || match[2]}`);
  const start = buffer.indexOf(boundary);
  if (start < 0) return { data: buffer, mime: 'application/octet-stream', filename: 'upload' };
  const headerStart = start + boundary.length + 2;
  const sep = Buffer.from('\r\n\r\n');
  const headerEnd = buffer.indexOf(sep, headerStart);
  if (headerEnd < 0) return { data: buffer, mime: 'application/octet-stream', filename: 'upload' };
  const headers = buffer.slice(headerStart, headerEnd).toString('utf8');
  const mimeMatch = /Content-Type:\s*([^\r\n]+)/i.exec(headers);
  const nameMatch = /filename="([^"]+)"/i.exec(headers);
  const bodyStart = headerEnd + 4;
  const nextBoundary = buffer.indexOf(Buffer.from(`\r\n--${match[1] || match[2]}`), bodyStart);
  const data = nextBoundary > bodyStart ? buffer.slice(bodyStart, nextBoundary) : buffer.slice(bodyStart);
  return {
    data,
    mime: mimeMatch ? mimeMatch[1].trim() : 'application/octet-stream',
    filename: nameMatch ? nameMatch[1] : 'upload',
  };
}

function buildMinimalPdf(lines) {
  const safe = (s) =>
    String(s)
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[\\()]/g, (c) => `\\${c}`);
  const ops = ['BT', '/F1 14 Tf', '50 760 Td', `(${safe(lines[0] || 'DCTools - Overview')}) Tj`, '/F1 10 Tf', '0 -24 Td'];
  for (const line of lines.slice(1)) {
    ops.push(`(${safe(line)}) Tj`, '0 -16 Td');
  }
  ops.push('ET');
  const stream = ops.join('\n');
  const objs = [
    '1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj',
    '2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj',
    '3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj',
    `4 0 obj << /Length ${Buffer.byteLength(stream, 'utf8')} >> stream\n${stream}\nendstream endobj`,
    '5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj',
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  for (const obj of objs) {
    offsets.push(Buffer.byteLength(pdf, 'utf8'));
    pdf += `${obj}\n`;
  }
  const xrefPos = Buffer.byteLength(pdf, 'utf8');
  pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i < offsets.length; i++) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer << /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
  return Buffer.from(pdf, 'utf8');
}

function zoneLabel(zone, sites) {
  if (!zone || zone === 'any') return 'Qualquer lugar';
  if (zone === 'internet') return 'Internet';
  if (zone === 'aws') return 'AWS';
  if (zone === 'site') return 'Qualquer localidade';
  if (zone.startsWith('aws:')) return `AWS ${zone.slice(4)}`;
  if (zone.startsWith('vlan:')) return `VLAN ${zone.slice(5)}`;
  if (zone.startsWith('net:')) return zone.slice(4);
  if (zone.startsWith('site:')) {
    const id = Number(zone.slice(5));
    return sites.find((s) => s.id === id)?.name || `Localidade ${id}`;
  }
  return zone;
}

function buildFindings(state) {
  const findings = [];
  const swByName = new Map(state.switches.map((s) => [s.name, s]));
  const hospAcc1 = swByName.get('SW-HOSP-ACC-01');
  const hospAcc2 = swByName.get('SW-HOSP-ACC-02');
  const clinAcc2 = swByName.get('SW-CLIN-ACC-02');
  const admAcc1 = swByName.get('SW-ADM-ACC-01');
  const clinDist1 = swByName.get('SW-CLIN-DIST-01');

  if (hospAcc2) {
    const errPort = hospAcc2.ports.find((p) => p.name === 'Gi1/0/20');
    if (errPort && errPort.status === 'err-disabled') {
      findings.push({
        id: 'err-disable-hosp-acc-02',
        severity: 'critical',
        title: 'Porta Gi1/0/20 em err-disabled no SW-HOSP-ACC-02',
        detail: 'BPDU Guard derrubou a porta Gi1/0/20 após detectar BPDUs inesperados e oscilação de MAC (MACFLAP).',
        action: 'Verifique se há um switch não gerenciado ou cabo em loop ligado neste ponto.',
        tab: 'switches',
        switch_id: hospAcc2.id,
        port_id: errPort.id,
        category: 'stp',
        cli: buildFindingCli(hospAcc2.vendor, 'err_disabled', 'Gi1/0/20'),
      });
    }
    findings.push({
      id: 'stp-instability-hosp-acc-02',
      severity: 'critical',
      title: 'Spanning-tree instável no SW-HOSP-ACC-02 (18 mudanças/h)',
      detail: '412 mudanças de topologia acumuladas e ausência de BPDU Guard nas portas de acesso.',
      action: 'Ative PortFast e BPDU Guard nas portas de acesso e confira a porta Gi1/0/23.',
      tab: 'diagnostics',
      switch_id: hospAcc2.id,
      category: 'stp',
      cli: buildFindingCli(hospAcc2.vendor, 'stp_guard', 'Gi1/0/3'),
    });
  }

  if (hospAcc1) {
    const flapPort = hospAcc1.ports.find((p) => p.name === 'Gi1/0/8');
    findings.push({
      id: 'link-flap-hosp-acc-01',
      severity: 'warning',
      title: 'Porta Gi1/0/8 oscilando no SW-HOSP-ACC-01',
      detail: '12 transições de link up/down registradas nos últimos 200 minutos.',
      action: 'Execute o teste de cabo (TDR) ou revise o patch cord e a tomada de rede.',
      tab: 'switches',
      switch_id: hospAcc1.id,
      port_id: flapPort?.id,
      category: 'ports',
    });
  }

  const vpnTarget = state.pingTargets.find((t) => t.loss >= state.diagnosticsSettings.loss_critical_pct);
  if (vpnTarget) {
    findings.push({
      id: `ping-loss-${vpnTarget.id}`,
      severity: 'critical',
      title: `Perda alta de pacotes para ${vpnTarget.name} (${vpnTarget.loss}%)`,
      detail: `Média de ${vpnTarget.base_lat} ms e perda de ${vpnTarget.loss}% até ${vpnTarget.address}.`,
      action: 'Execute o Traceroute / MTR em Ferramentas para isolar o salto com perda na operadora ou túnel VPN.',
      tab: 'diagnostics',
      category: 'ping',
      ip: vpnTarget.address,
    });
  }

  if (clinAcc2) {
    findings.push({
      id: 'mac-hub-clin-acc-02',
      severity: 'warning',
      title: '9 endereços MAC na mesma porta de acesso (SW-CLIN-ACC-02 Gi1/0/7)',
      detail: 'Indica provável mini-switch ou hub não documentado ligado na porta de acesso.',
      action: 'Mapeie o equipamento no local para evitar loops e pontos únicos de falha.',
      tab: 'switches',
      switch_id: clinAcc2.id,
      category: 'macs',
    });
  }

  if (admAcc1) {
    const hdPort = admAcc1.ports.find((p) => p.name === 'Gi1/0/5');
    findings.push({
      id: 'half-duplex-adm-acc-01',
      severity: 'warning',
      title: 'Porta Gi1/0/5 em 100M half-duplex no SW-ADM-ACC-01',
      detail: 'Negociação em half-duplex causa colisões e lentidão na estação conectada.',
      action: 'Execute o teste TDR na porta, revise o cabeamento e force auto-negociação nos dois lados.',
      tab: 'switches',
      switch_id: admAcc1.id,
      port_id: hdPort?.id,
      category: 'ports',
      cli: buildFindingCli(admAcc1.vendor, 'half_duplex', 'Gi1/0/5'),
    });
    findings.push({
      id: 'stale-collection-adm-acc-01',
      severity: 'info',
      title: 'SW-ADM-ACC-01 há mais de 7 dias sem coleta completa',
      detail: 'Última coleta concluída há 12 dias; portas e tabela MAC podem estar desatualizadas.',
      action: 'Execute uma coleta manual em Switches ou revise o acesso SSH.',
      tab: 'switches',
      switch_id: admAcc1.id,
      category: 'collection',
    });
  }

  if (clinDist1) {
    const degradedSfp = clinDist1.ports.find((p) => p.sfp?.status === 'warn');
    if (degradedSfp) {
      findings.push({
        id: 'sfp-attenuation-clin-dist-01',
        severity: 'warning',
        title: `Sinal óptico degradado no SFP de SW-CLIN-DIST-01 (${degradedSfp.name}: RX ${degradedSfp.sfp.rx_dbm} dBm)`,
        detail: `Transceiver ${degradedSfp.sfp.model} operando próximo ao limite mínimo de recepção (${degradedSfp.sfp.temp_c} °C).`,
        action: 'Limpe os conectores ópticos, revise o cordão de fibra ou substitua o módulo SFP preventivamente.',
        tab: 'switches',
        switch_id: clinDist1.id,
        port_id: degradedSfp.id,
        category: 'hardware',
        cli: buildFindingCli(clinDist1.vendor, 'sfp_attenuation', degradedSfp.name),
      });
    }
    const degradedLag = (clinDist1.port_channels || []).find((pc) => pc.status === 'degraded');
    if (degradedLag) {
      findings.push({
        id: 'lacp-degraded-clin-dist-01',
        severity: 'warning',
        title: `Port-Channel ${degradedLag.name} degradado no SW-CLIN-DIST-01 (1 membro suspenso)`,
        detail: 'Agregação LACP operando com metade da banda prevista; porta Te1/1/8 sem resposta LACP do par.',
        action: 'Verifique cabeamento e configuração LACP ativa nos dois lados do enlace.',
        tab: 'switches',
        switch_id: clinDist1.id,
        category: 'hardware',
        cli: buildFindingCli(clinDist1.vendor, 'lacp_degraded', 'Te1/1/8', { lag: '2' }),
      });
    }
    findings.push({
      id: 'native-vlan-mismatch',
      severity: 'info',
      title: 'Divergência de VLAN nativa entre SW-HOSP-DIST-01 e SW-HOSP-ACC-02',
      detail: 'Uplink com VLAN nativa 1 de um lado e 99 do outro.',
      action: 'Padronize a VLAN nativa nos dois lados do enlace trunk.',
      tab: 'switches',
      switch_id: hospAcc2?.id ?? clinDist1.id,
      category: 'vlan',
      cli: buildFindingCli(hospAcc2?.vendor || 'cisco_ios', 'native_vlan', 'Te1/1/5', { targetVlan: 99 }),
    });
  }

  return findings;
}

function buildOverview(state, hours) {
  const { buckets, bucketSeconds } = makeBuckets(hours);
  const findings = buildFindings(state);
  const swById = new Map(state.switches.map((s) => [s.id, s]));

  // Map downstream children count for impact analysis
  const childrenOf = new Map();
  for (const sw of state.switches) {
    if (sw.uplink_to) {
      const parent = state.switches.find((p) => p.name === sw.uplink_to);
      if (parent) {
        const list = childrenOf.get(parent.id) || [];
        list.push(sw.id);
        childrenOf.set(parent.id, list);
      }
    }
  }
  const collectDescendants = (id, seen = new Set()) => {
    for (const child of childrenOf.get(id) || []) {
      if (!seen.has(child)) {
        seen.add(child);
        collectDescendants(child, seen);
      }
    }
    return [...seen];
  };

  let totalUp = 0;
  let totalPorts = 0;
  const portUsage = { uplink: 0, host: 0, phone: 0, other: 0, error: 0, free: 0 };

  const switchesOut = state.switches.map((sw, idx) => {
    const upPorts = sw.ports.filter((p) => p.status === 'up').length;
    totalUp += upPorts;
    totalPorts += sw.ports.length;

    for (const p of sw.ports) {
      if (p.status === 'err-disabled') portUsage.error += 1;
      else if (p.status !== 'up') portUsage.free += 1;
      else if (p.is_uplink) portUsage.uplink += 1;
      else if (p.connected_device_type === 'phone') portUsage.phone += 1;
      else if (p.connected_device_type === 'host') portUsage.host += 1;
      else portUsage.other += 1;
    }

    const isClinAcc = sw.name === 'SW-CLIN-ACC-02';
    const isHospAcc2 = sw.name === 'SW-HOSP-ACC-02';
    const isHospAcc1 = sw.name === 'SW-HOSP-ACC-01';
    const isOffline = sw.status === 'offline';

    const uptime = buckets.map((_, i) => {
      if (isOffline) return 0;
      if (isClinAcc && i >= Math.floor(buckets.length * 0.55) && i <= Math.floor(buckets.length * 0.62)) return 0.2;
      return 1;
    });
    const latencySeries = buckets.map((_, i) => {
      if (isOffline) return null;
      const base = sw.base_latency || 2.5;
      const bump = isHospAcc2 && i > buckets.length - 5 ? 2.4 : 0;
      return Number(Math.max(0.4, base + bump + wave(idx + 1, i, base * 0.14)).toFixed(2));
    });
    const lossSeries = buckets.map((_, i) => {
      if (isOffline) return 100;
      if (isClinAcc && i >= Math.floor(buckets.length * 0.55) && i <= Math.floor(buckets.length * 0.62)) return 4.5;
      if (isHospAcc2 && i > buckets.length - 4) return 0.8;
      return 0;
    });
    const events = buckets.map((_, i) => {
      let c = Math.max(0, Math.round(1.5 + wave(idx + 3, i, 2.2)));
      if (isHospAcc1 && i >= buckets.length - 4) c += 5;
      if (isHospAcc2 && i >= buckets.length - 5) c += 6;
      return c;
    });

    const critEvents = state.syslogs.filter((l) => l.switch_id === sw.id && l.severity <= 3).length;
    const availPct = Number(((uptime.reduce((a, b) => a + b, 0) / uptime.length) * 100).toFixed(2));
    const avgLat = latencySeries.filter((v) => v != null);
    const latencyMs = avgLat.length ? Number((avgLat.reduce((a, b) => a + b, 0) / avgLat.length).toFixed(2)) : null;
    const sortedLat = [...avgLat].sort((a, b) => a - b);
    const latencyP95 = sortedLat.length ? sortedLat[Math.min(sortedLat.length - 1, Math.floor(sortedLat.length * 0.95))] : null;
    const packetLossPct = Number((lossSeries.reduce((a, b) => a + b, 0) / lossSeries.length).toFixed(2));

    let score = 98;
    if (isOffline) score = 20;
    else if (isHospAcc2) score = 62;
    else if (isHospAcc1) score = 79;
    else if (isClinAcc) score = 84;
    else if (sw.name === 'SW-ADM-ACC-01') score = 88;
    else score = 95 - (idx % 3);

    const isolates = collectDescendants(sw.id);
    const affectedPorts =
      upPorts +
      isolates.reduce((sum, childId) => {
        const child = swById.get(childId);
        return sum + (child ? child.ports.filter((p) => p.status === 'up').length : 0);
      }, 0);

    return {
      id: sw.id,
      name: sw.name,
      ip_address: sw.ip_address,
      site_name: sw.site_name,
      status: sw.status,
      score,
      is_core: sw.uplink_to === null,
      availability_pct: availPct,
      latency_ms: latencyMs,
      latency_p95_ms: latencyP95,
      packet_loss_pct: packetLossPct,
      cpu_pct: sw.base_cpu,
      ports_up: upPorts,
      ports_total: sw.ports.length,
      critical_events: critEvents,
      ports_affected: affectedPorts,
      isolates,
      uptime,
      latency_series: latencySeries,
      loss_series: lossSeries,
      events,
    };
  });

  const scores = switchesOut.map((s) => s.score);
  const avgScore = scores.length ? Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : null;
  const worstScore = scores.length ? Math.min(...scores) : null;
  const sharedPenalty = findings.filter((f) => f.severity === 'critical' && !f.switch_id).length * 4;
  const overallScore = avgScore == null ? null : Math.max(0, Math.round(avgScore * 0.7 + worstScore * 0.3 - sharedPenalty));

  const timeline = buckets.map((t, i) => ({
    t,
    info: Math.max(2, Math.round(14 + wave(2, i, 7))),
    warning: Math.max(0, Math.round(3 + wave(5, i, 3) + (i > buckets.length - 5 ? 4 : 0))),
    critical: i >= buckets.length - 4 ? 3 : i === Math.floor(buckets.length * 0.55) ? 2 : 0,
  }));

  const currentAvail = switchesOut.length
    ? Number((switchesOut.reduce((s, x) => s + x.availability_pct, 0) / switchesOut.length).toFixed(2))
    : null;
  const validLat = switchesOut.map((s) => s.latency_ms).filter((v) => v != null);
  const currentLat = validLat.length ? Number((validLat.reduce((a, b) => a + b, 0) / validLat.length).toFixed(2)) : null;
  const currentLoss = switchesOut.length
    ? Number((switchesOut.reduce((s, x) => s + x.packet_loss_pct, 0) / switchesOut.length).toFixed(2))
    : null;
  const validCpu = switchesOut.map((s) => s.cpu_pct).filter((v) => v != null);
  const currentCpu = validCpu.length ? Number((validCpu.reduce((a, b) => a + b, 0) / validCpu.length).toFixed(1)) : null;
  const criticalTotal = timeline.reduce((s, b) => s + b.critical, 0);
  const eventsTotal = timeline.reduce((s, b) => s + b.info + b.warning + b.critical, 0);

  const sitesOut = state.sites.map((site) => {
    const members = switchesOut.filter((s) => s.site_name === site.name);
    const siteScore = members.length ? Math.round(members.reduce((a, b) => a + b.score, 0) / members.length) : 100;
    const siteAvail = members.length
      ? Number((members.reduce((a, b) => a + b.availability_pct, 0) / members.length).toFixed(2))
      : null;
    return {
      name: site.name,
      score: siteScore,
      online: members.filter((m) => m.status === 'online').length,
      switches: members.length,
      ports_up: members.reduce((a, b) => a + b.ports_up, 0),
      ports_total: members.reduce((a, b) => a + b.ports_total, 0),
      availability_pct: siteAvail,
    };
  });

  const mnemonicCounts = new Map();
  for (const l of state.syslogs) {
    if (l.mnemonic) mnemonicCounts.set(l.mnemonic, (mnemonicCounts.get(l.mnemonic) || 0) + 1);
  }
  const topMnemonics = [...mnemonicCounts.entries()]
    .map(([mnemonic, count]) => ({ mnemonic, count }))
    .sort((a, b) => b.count - a.count);

  const headlineEvents = state.syslogs
    .filter((l) => l.severity <= 4)
    .slice(0, 12)
    .map((l) => ({
      id: l.id,
      severity_label: l.severity_label,
      switch_name: l.switch_name || l.source_ip,
      received_at: l.received_at,
      message: l.message,
    }));

  return {
    generated_at: utcIso(),
    score: overallScore,
    score_parts: { average: avgScore, worst: worstScore, shared_penalty: sharedPenalty },
    current: {
      availability_pct: currentAvail,
      latency_ms: currentLat,
      packet_loss_pct: currentLoss,
      critical_events: criticalTotal,
      events: eventsTotal,
      cpu_pct: currentCpu,
    },
    previous: {
      availability_pct: currentAvail != null ? Number(Math.min(100, currentAvail + 0.18).toFixed(2)) : null,
      latency_ms: currentLat != null ? Number(Math.max(0.5, currentLat - 0.3).toFixed(2)) : null,
      packet_loss_pct: currentLoss != null ? Number(Math.max(0, currentLoss - 0.08).toFixed(2)) : null,
      critical_events: Math.max(0, criticalTotal - 4),
      events: Math.max(0, eventsTotal - 38),
      cpu_pct: currentCpu != null ? Number(Math.max(5, currentCpu - 2.1).toFixed(1)) : null,
    },
    totals: {
      switches: state.switches.length,
      online: state.switches.filter((s) => s.status === 'online').length,
      ports_up: totalUp,
      ports_total: totalPorts,
    },
    port_usage: portUsage,
    buckets,
    bucket_seconds: bucketSeconds,
    timeline,
    unknown_source_events: 0,
    findings,
    switches: switchesOut,
    sites: sitesOut,
    top_mnemonics: topMnemonics,
    headline_events: headlineEvents,
  };
}

function buildPingData(state, hours) {
  const { buckets, bucketSeconds } = makeBuckets(hours);
  const cfg = state.diagnosticsSettings;
  const items = [];

  for (const t of state.pingTargets) {
    const series = buckets.map((ts, i) => ({
      t: ts,
      latency_ms: t.enabled ? Number(Math.max(0.5, t.base_lat + wave(t.id + 10, i, t.base_lat * 0.15)).toFixed(2)) : null,
      loss_pct: t.enabled ? Number(Math.max(0, t.loss + wave(t.id + 20, i, t.loss * 0.35)).toFixed(2)) : null,
      jitter_ms: t.enabled ? Number(Math.max(0.1, t.jitter + wave(t.id + 30, i, t.jitter * 0.3)).toFixed(2)) : null,
    }));
    const limit = t.latency_limit_ms || cfg.latency_limit_ms;
    let status = 'ok';
    if (!t.enabled) status = 'paused';
    else if (t.loss >= cfg.loss_critical_pct) status = 'loss_critical';
    else if (t.loss >= cfg.loss_warn_pct) status = 'loss';
    else if (t.base_lat > limit) status = 'slow';
    else if (t.jitter > cfg.jitter_limit_ms) status = 'jitter';

    items.push({
      key: `target-${t.id}`,
      id: t.id,
      kind: 'target',
      name: t.name,
      address: t.address,
      enabled: t.enabled,
      latency_limit_ms: t.latency_limit_ms,
      status,
      now: t.enabled
        ? { latency_ms: t.base_lat, loss_pct: t.loss, jitter_ms: t.jitter }
        : { latency_ms: null, loss_pct: null, jitter_ms: null },
      latency_ms: t.enabled ? t.base_lat : null,
      loss_pct: t.enabled ? t.loss : null,
      series,
    });
  }

  for (const sw of state.switches) {
    const offline = sw.status === 'offline';
    const base = sw.base_latency || 3.0;
    const jitter = Number((base * 0.12).toFixed(2));
    const loss = offline ? 100 : sw.name === 'SW-CLIN-ACC-02' ? 0.6 : 0;
    const series = buckets.map((ts, i) => ({
      t: ts,
      latency_ms: offline ? null : Number(Math.max(0.4, base + wave(sw.id, i, base * 0.16)).toFixed(2)),
      loss_pct: offline ? 100 : loss,
      jitter_ms: offline ? null : Number(Math.max(0.1, jitter + wave(sw.id + 5, i, jitter * 0.3)).toFixed(2)),
    }));
    items.push({
      key: `switch-${sw.id}`,
      id: sw.id,
      kind: 'switch',
      name: sw.name,
      address: sw.ip_address,
      enabled: true,
      latency_limit_ms: null,
      status: offline ? 'down' : loss >= cfg.loss_warn_pct ? 'loss' : 'ok',
      now: { latency_ms: offline ? null : base, loss_pct: loss, jitter_ms: offline ? null : jitter },
      latency_ms: offline ? null : base,
      loss_pct: loss,
      series,
    });
  }

  return { available: true, bucket_seconds: bucketSeconds, items };
}

function buildCapacityLinks(state, days) {
  const limitPct = state.capacitySettings.limit_pct;
  const idlePct = state.capacitySettings.idle_pct;

  const links = state.sflowInterfaces.map((iface) => {
    const cap = iface.capacity_bps || iface.speed_bps || 1e9;
    const inAvg = iface.in_bps || 20e6;
    const inP95 = Math.min(cap, inAvg * (iface.switch_name === 'SW-HOSP-ACC-01' && iface.role === 'internal' ? 1.82 : 1.45));
    const inPeak = Math.min(cap, inP95 * 1.18);
    const outAvg = iface.out_bps || 12e6;
    const outP95 = Math.min(cap, outAvg * 1.4);
    const outPeak = Math.min(cap, outP95 * 1.15);

    const worst = inP95 >= outP95 ? 'in' : 'out';
    const worstP95 = worst === 'in' ? inP95 : outP95;
    const worstPeak = worst === 'in' ? inPeak : outPeak;
    const p95Pct = (100 * worstP95) / cap;
    const peakPct = (100 * worstPeak) / cap;

    let linkState = 'ok';
    if (p95Pct >= limitPct) linkState = 'saturated';
    else if (peakPct >= limitPct) linkState = 'peaks';
    else if (p95Pct < idlePct) linkState = 'idle';

    let projection = { status: 'stable', side: worst, history_days: 90, needed_days: state.capacitySettings.min_history_days };
    if (linkState === 'saturated') {
      projection = { status: 'reached', side: worst, history_days: 90, needed_days: state.capacitySettings.min_history_days };
    } else if (iface.switch_name === 'SW-CLIN-ACC-02' && iface.role === 'internal') {
      projection = {
        status: 'growing',
        side: 'in',
        date: utcDate(new Date(Date.now() + 74 * 86400000)),
        earliest: utcDate(new Date(Date.now() + 52 * 86400000)),
        latest: utcDate(new Date(Date.now() + 108 * 86400000)),
        horizon: utcDate(new Date(Date.now() + 365 * 86400000)),
        history_days: 90,
        needed_days: state.capacitySettings.min_history_days,
      };
    } else if (iface.role === 'internal') {
      projection = {
        status: 'beyond',
        side: worst,
        earliest: utcDate(new Date(Date.now() + 260 * 86400000)),
        horizon: utcDate(new Date(Date.now() + 365 * 86400000)),
        history_days: 90,
        needed_days: state.capacitySettings.min_history_days,
      };
    }

    return {
      id: iface.id,
      name: iface.name,
      switch_id: iface.switch_id,
      switch_name: iface.switch_name,
      site_name: iface.site_name,
      role: iface.role,
      speed_bps: iface.speed_bps,
      capacity_bps: iface.capacity_bps,
      worst,
      state: linkState,
      p95_pct: Number(p95Pct.toFixed(1)),
      peak_pct: Number(peakPct.toFixed(1)),
      limit_pct: limitPct,
      sides: {
        in: {
          avg_bps: inAvg,
          p95_bps: inP95,
          peak_bps: inPeak,
          above_pct: inP95 >= (cap * limitPct) / 100 ? 11.4 : inPeak >= (cap * limitPct) / 100 ? 1.8 : 0,
        },
        out: {
          avg_bps: outAvg,
          p95_bps: outP95,
          peak_bps: outPeak,
          above_pct: outP95 >= (cap * limitPct) / 100 ? 4.2 : 0,
        },
      },
      projection,
    };
  });

  return {
    days: Number(days) || 30,
    limit_pct: limitPct,
    p95_minutes: 5,
    links,
  };
}

function buildDependencyData(state, days) {
  const scale = Math.max(1, Number(days) || 7);
  const until = utcDate();
  const since = utcDate(daysAgo(scale));
  const before = utcDate(daysAgo(scale * 2));

  const baseConversations = [
    {
      client: { ip: '10.10.3.12', name: 'PC-HOSP-12', site: 'Hospital', vlan: 10, network: '10.10.3.0/24', public: false },
      server: { ip: '10.0.0.20', name: 'PACS', site: 'Hospital', vlan: 30, network: '10.0.0.0/24', public: false },
      app: 'PACS (DICOM)',
      protocol: 6,
      port: 104,
      bytes: 92e9 * (scale / 7),
      samples: Math.round(3180 * (scale / 7)),
      last_seen: utcIso(minutesAgo(4)),
      new: false,
      rare: false,
      attempt: false,
    },
    {
      client: { ip: '10.10.3.11', name: 'PC-HOSP-11', site: 'Hospital', vlan: 10, network: '10.10.3.0/24', public: false },
      server: { ip: '10.0.0.30', name: 'Servidor ERP', site: 'Hospital', vlan: 30, network: '10.0.0.0/24', public: false },
      app: 'ERP SQL',
      protocol: 6,
      port: 1433,
      bytes: 48e9 * (scale / 7),
      samples: Math.round(1640 * (scale / 7)),
      last_seen: utcIso(minutesAgo(2)),
      new: false,
      rare: false,
      attempt: false,
    },
    {
      client: { ip: '10.10.6.14', name: 'PC-CLIN-14', site: 'Clínica X', vlan: 10, network: '10.10.6.0/24', public: false },
      server: { ip: '10.0.0.50', name: 'SRV-BACKUP-01', site: 'Hospital', vlan: 30, network: '10.0.0.0/24', public: false },
      app: 'RDP (3389)',
      protocol: 6,
      port: 3389,
      bytes: 1.4e9 * (scale / 7),
      samples: Math.round(48 * (scale / 7)),
      last_seen: utcIso(minutesAgo(14)),
      new: true,
      rare: false,
      attempt: false,
    },
    {
      client: { ip: '10.10.4.11', name: 'SRV-APP-02', site: 'Hospital', vlan: 30, network: '10.0.0.0/24', public: false },
      server: { ip: '52.95.163.20', name: 'AWS sa-east-1', site: 'AWS', vlan: null, network: 'AWS', public: true },
      app: 'HTTPS (443)',
      protocol: 6,
      port: 443,
      bytes: 34e9 * (scale / 7),
      samples: Math.round(1120 * (scale / 7)),
      last_seen: utcIso(minutesAgo(7)),
      new: false,
      rare: false,
      attempt: false,
    },
    {
      client: { ip: '10.20.1.10', name: 'PC-ADM-10', site: 'Sede Adm', vlan: 10, network: '10.20.1.0/24', public: false },
      server: { ip: '10.0.0.30', name: 'Servidor ERP', site: 'Hospital', vlan: 30, network: '10.0.0.0/24', public: false },
      app: 'ERP SQL',
      protocol: 6,
      port: 1433,
      bytes: 19e9 * (scale / 7),
      samples: Math.round(690 * (scale / 7)),
      last_seen: utcIso(minutesAgo(9)),
      new: false,
      rare: false,
      attempt: false,
    },
    {
      client: { ip: '10.10.3.15', name: 'PC-HOSP-15', site: 'Hospital', vlan: 10, network: '10.10.3.0/24', public: false },
      server: { ip: '10.0.0.30', name: 'Servidor ERP', site: 'Hospital', vlan: 30, network: '10.0.0.0/24', public: false },
      app: 'SMB (445)',
      protocol: 6,
      port: 445,
      bytes: 28e6,
      samples: 2,
      last_seen: utcIso(minutesAgo(11)),
      new: true,
      rare: true,
      attempt: true,
    },
    {
      client: { ip: '10.10.3.20', name: 'TEL-HOSP-20', site: 'Hospital', vlan: 20, network: '10.10.20.0/24', public: false },
      server: { ip: '10.0.0.15', name: 'PABX VoIP', site: 'Hospital', vlan: 20, network: '10.0.0.0/24', public: false },
      app: 'SIP / RTP',
      protocol: 17,
      port: 5060,
      bytes: 8.6e9 * (scale / 7),
      samples: Math.round(410 * (scale / 7)),
      last_seen: utcIso(minutesAgo(3)),
      new: false,
      rare: false,
      attempt: false,
    },
  ];

  const matchZone = (host, zone) => {
    if (!zone || zone === 'any') return true;
    if (zone === 'internet') return host.public;
    if (zone === 'aws') return host.site === 'AWS';
    if (zone.startsWith('vlan:')) return String(host.vlan) === zone.slice(5);
    if (zone.startsWith('site:')) {
      const s = state.sites.find((x) => x.id === Number(zone.slice(5)));
      return s && host.site === s.name;
    }
    if (zone.startsWith('net:')) {
      const target = zone.slice(4).split('/')[0];
      return host.ip === target || host.ip.startsWith(target.split('.').slice(0, 3).join('.') + '.');
    }
    return false;
  };

  const rows = baseConversations.map((c) => {
    let verdict = state.dependencyPolicy.length ? 'uncovered' : 'allow';
    let rule = null;
    for (const r of state.dependencyPolicy) {
      const protoOk = !r.protocol || r.protocol === c.protocol;
      const portOk = !r.port_from || (c.port >= r.port_from && c.port <= (r.port_to || r.port_from));
      if (matchZone(c.client, r.src) && matchZone(c.server, r.dst) && protoOk && portOk) {
        verdict = r.action;
        rule = r.name;
        break;
      }
    }
    return { ...c, verdict, rule, rare: c.samples <= state.dependencySettings.rare_samples };
  });

  return { since, until, before, rows };
}

export function createApiRouter() {
  const router = express.Router();
  const state = createInitialState();

  const issueToken = (user) => {
    const token = crypto.randomBytes(24).toString('hex');
    state.tokens.set(token, { userId: user.id, issuedAt: Date.now() });
    return token;
  };

  const publicUser = (u) => ({ id: u.id, username: u.username, role: u.role, created_at: u.created_at });

  // ---------- Auth ----------
  router.post('/auth/login', (req, res) => {
    const { username, password } = req.body || {};
    const user = state.users.find((u) => u.username === String(username || '').trim());
    if (!user || !verifyPassword(String(password || ''), user.password_hash)) {
      return res.status(401).json({ detail: 'Usuário ou senha inválidos.' });
    }
    const token = issueToken(user);
    return res.json({ access_token: token, user: publicUser(user) });
  });

  // Auth middleware for all subsequent /api routes
  router.use((req, res, next) => {
    const auth = req.headers.authorization || '';
    const token = auth.startsWith('Bearer ') ? auth.slice(7).trim() : '';
    const session = token ? state.tokens.get(token) : null;
    if (!session) {
      return res.status(401).json({ detail: 'Sessão expirada ou não autenticada.' });
    }
    const user = state.users.find((u) => u.id === session.userId);
    if (!user) {
      return res.status(401).json({ detail: 'Usuário não encontrado.' });
    }
    req.user = user;
    req.token = token;
    return next();
  });

  const requireAdmin = (req, res, next) => {
    if (req.user.role !== 'admin') {
      return res.status(403).json({ detail: 'Apenas administradores podem realizar esta ação.' });
    }
    return next();
  };

  router.post('/auth/password', (req, res) => {
    const { current, new: nextPassword } = req.body || {};
    if (!verifyPassword(String(current || ''), req.user.password_hash)) {
      return res.status(400).json({ detail: 'A senha atual não confere.' });
    }
    if (!nextPassword || String(nextPassword).length < 8) {
      return res.status(400).json({ detail: 'A nova senha precisa ter pelo menos 8 caracteres.' });
    }
    req.user.password_hash = hashPassword(String(nextPassword));
    const token = issueToken(req.user);
    addAppLog(state, 'info', 'auth', `Senha alterada por ${req.user.username}.`);
    return res.json({ access_token: token, user: publicUser(req.user) });
  });

  // ---------- Sites ----------
  router.get('/sites', (_req, res) => res.json(state.sites));

  router.post('/sites', requireAdmin, (req, res) => {
    const name = String(req.body?.name || '').trim();
    if (!name) return res.status(400).json({ detail: 'Informe o nome da localidade.' });
    if (state.sites.some((s) => s.name.toLowerCase() === name.toLowerCase())) {
      return res.status(400).json({ detail: 'Já existe uma localidade com esse nome.' });
    }
    const site = {
      id: nextId(state),
      name,
      description: String(req.body?.description || ''),
      color: req.body?.color || '#10b981',
    };
    state.sites.push(site);
    return res.status(201).json(site);
  });

  // ---------- Switches ----------
  router.get('/switches/status/summary', (_req, res) => {
    const rows = state.switches.map((sw) => ({
      id: sw.id,
      name: sw.name,
      site_name: sw.site_name,
      ip_address: sw.ip_address,
      status: sw.status,
      up_ports: sw.ports.filter((p) => p.status === 'up').length,
      total_ports: sw.ports.length,
      uplinks: sw.ports.filter((p) => p.is_uplink).length,
      macs: sw.mac_entries.length,
    }));
    res.json(rows);
  });

  router.get('/switches/topology', (_req, res) => {
    const byName = new Map(state.switches.map((s) => [s.name, s]));
    const nodes = state.switches.map((sw) => ({
      id: sw.id,
      name: sw.name,
      ip_address: sw.ip_address,
      site_name: sw.site_name,
      status: sw.status,
      connected_devices: sw.ports
        .filter((p) => !p.is_uplink && p.status === 'up' && p.connected_device_type)
        .slice(0, 8)
        .map((p) => ({
          port_name: p.name,
          device_type: p.connected_device_type,
          device_name: p.connected_device_name,
          device_ip: p.connected_device_ip,
        })),
    }));
    const edges = [];
    for (const sw of state.switches) {
      for (const p of sw.ports) {
        if (p.is_uplink && p.uplink_remote_device) {
          const target = byName.get(p.uplink_remote_device);
          if (!target || sw.id > target.id) {
            edges.push({
              source_id: sw.id,
              target_id: target ? target.id : null,
              target_device: p.uplink_remote_device,
              local_port: p.name,
              remote_port: p.uplink_remote_port,
              status: p.status === 'up' ? 'up' : 'down',
            });
          }
        }
      }
    }
    res.json({ nodes, edges });
  });

  router.get('/switches/insights', (req, res) => {
    const days = Math.max(1, Number(req.query.days) || 7);
    const swId = req.query.switch_id ? Number(req.query.switch_id) : null;
    const sw = swId ? state.switches.find((s) => s.id === swId) : null;
    const { buckets, bucketSeconds } = makeBuckets(days * 24);
    const hasCpu = sw ? sw.base_cpu != null : true;
    const baseLat = sw ? sw.base_latency || 3.0 : 4.8;
    const baseCpu = sw ? sw.base_cpu : 32.5;
    const seed = sw ? sw.id : 9;

    const series = buckets.map((t, i) => {
      const lat = Number(Math.max(0.5, baseLat + wave(seed, i, baseLat * 0.2)).toFixed(2));
      const latMax = Number((lat * 1.45 + 0.8).toFixed(2));
      const cpu = hasCpu ? Number(Math.min(98, Math.max(4, baseCpu + wave(seed + 4, i, 12))).toFixed(1)) : null;
      const cpuMax = hasCpu ? Number(Math.min(100, cpu + 14 + Math.abs(wave(seed + 7, i, 6))).toFixed(1)) : null;
      const dip = (!sw || sw.name === 'SW-CLIN-ACC-02') && i === Math.floor(buckets.length * 0.6);
      return {
        t,
        latency_ms: lat,
        latency_max_ms: latMax,
        cpu_pct: cpu,
        cpu_max_pct: cpuMax,
        availability_pct: dip ? 94.5 : 100,
        packet_loss_pct: dip ? 1.8 : Number(Math.max(0, wave(seed + 2, i, 0.2)).toFixed(2)),
      };
    });

    res.json({ bucket_seconds: bucketSeconds, has_cpu_support: hasCpu, series });
  });

  router.get('/switches/macs/search', (req, res) => {
    const raw = String(req.query.q || '').trim().toLowerCase();
    const cleanMac = raw.replace(/[:.\-]/g, '');
    const edgeOnly = req.query.edge_only === 'true' || req.query.edge_only === '1';
    const results = [];
    for (const sw of state.switches) {
      const portByName = new Map(sw.ports.map((p) => [p.name, p]));
      for (const m of sw.mac_entries) {
        if (edgeOnly && m.is_uplink) continue;
        const port = portByName.get(m.port_name);
        const vendorOui = m.vendor_oui || lookupOui(m.mac_address);
        const mClean = m.mac_address.toLowerCase().replace(/[:.\-]/g, '');
        const haystack = [
          m.mac_address,
          m.ip_address,
          m.hostname,
          vendorOui,
          m.port_name,
          port?.description,
          sw.name,
          sw.site_name,
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();

        if (!raw || (cleanMac.length >= 2 && mClean.includes(cleanMac)) || haystack.includes(raw)) {
          results.push({
            switch_id: sw.id,
            switch_name: sw.name,
            switch_ip: sw.ip_address,
            site_name: sw.site_name,
            port_id: port?.id ?? m.port_id ?? null,
            port_name: m.port_name,
            port_status: port?.status || 'up',
            port_description: port?.description || null,
            is_uplink: Boolean(m.is_uplink || port?.is_uplink),
            mac_address: m.mac_address,
            vendor_oui: vendorOui,
            ip_address: m.ip_address || port?.connected_device_ip || null,
            hostname: m.hostname || port?.connected_device_name || null,
            arp_source: m.arp_source || 'SW-HOSP-CORE-01',
            arp_age_min: m.arp_age_min ?? 4,
            vlan_id: m.vlan_id,
          });
        }
      }
    }
    // Edge ports first, then by switch/port
    results.sort((a, b) => Number(a.is_uplink) - Number(b.is_uplink) || a.switch_name.localeCompare(b.switch_name));
    res.json(results.slice(0, 120));
  });

  router.get('/switches/path-trace', (req, res) => {
    const from = String(req.query.from || '').trim();
    const to = String(req.query.to || '').trim();
    if (!from || !to) return res.status(400).json({ detail: 'Informe origem e destino (IP, MAC, hostname ou switch).' });
    const trace = computePathTrace(state.switches, from, to);
    if (trace.error) return res.status(404).json({ detail: trace.error });
    res.json(trace);
  });

  router.get('/switches/vlans/explorer', (_req, res) => {
    res.json(buildVlanExplorer(state.switches));
  });

  router.get('/switches/configs/search', (req, res) => {
    const q = String(req.query.q || '').trim();
    if (q.length < 2) return res.status(400).json({ detail: 'Informe ao menos 2 caracteres para buscar nas configurações.' });
    const lower = q.toLowerCase();
    const matches = [];
    for (const sw of state.switches) {
      const snaps = state.configSnapshots.get(sw.id) || [];
      const latest = snaps[0];
      if (!latest) continue;
      const text = req.user.role === 'admin' ? latest.raw_config : maskSecrets(latest.raw_config);
      const lines = text.split('\n');
      const swHits = [];
      lines.forEach((line, idx) => {
        if (line.toLowerCase().includes(lower)) {
          swHits.push({ line_number: idx + 1, text: line });
        }
      });
      if (swHits.length) {
        matches.push({
          switch_id: sw.id,
          switch_name: sw.name,
          switch_ip: sw.ip_address,
          site_name: sw.site_name,
          vendor: sw.vendor,
          snapshot_date: latest.snapshot_date,
          count: swHits.length,
          hits: swHits.slice(0, 40),
        });
      }
    }
    res.json({ query: q, total_switches: matches.length, total_matches: matches.reduce((s, m) => s + m.count, 0), results: matches });
  });

  router.get('/switches/configs/compare', (req, res) => {
    const leftId = Number(req.query.left_id);
    const rightId = Number(req.query.right_id);
    const leftSw = state.switches.find((s) => s.id === leftId);
    const rightSw = state.switches.find((s) => s.id === rightId);
    if (!leftSw || !rightSw) return res.status(404).json({ detail: 'Selecione dois switches válidos para comparar.' });
    const leftSnap = (state.configSnapshots.get(leftSw.id) || [])[0];
    const rightSnap = (state.configSnapshots.get(rightSw.id) || [])[0];
    const leftText = leftSnap ? (req.user.role === 'admin' ? leftSnap.raw_config : maskSecrets(leftSnap.raw_config)) : '';
    const rightText = rightSnap ? (req.user.role === 'admin' ? rightSnap.raw_config : maskSecrets(rightSnap.raw_config)) : '';
    const lines = computeSimpleDiff(leftText, rightText);
    res.json({
      left: { id: leftSw.id, name: leftSw.name, model: leftSw.model, date: leftSnap?.snapshot_date || null },
      right: { id: rightSw.id, name: rightSw.name, model: rightSw.model, date: rightSnap?.snapshot_date || null },
      added: lines.filter((l) => l.op === 'add').length,
      removed: lines.filter((l) => l.op === 'del').length,
      lines,
    });
  });

  router.get('/switches/inventory', (_req, res) => {
    res.json(
      state.switches.map((sw) => ({
        id: sw.id,
        name: sw.name,
        ip_address: sw.ip_address,
        site_name: sw.site_name,
        vendor: sw.vendor,
        model: sw.model,
        status: sw.status,
        firmware_version: sw.hardware?.firmware_version || '-',
        serial_number: sw.hardware?.serial_number || '-',
        uptime_seconds: sw.hardware?.uptime_seconds ?? null,
        temperature_c: sw.hardware?.temperature_c ?? null,
        poe: sw.hardware?.poe || { supported: false, budget_watts: 0, used_watts: 0 },
        sfp_warnings: sw.ports.filter((p) => p.sfp?.status === 'warn' || p.sfp?.status === 'critical').length,
        lag_degraded: (sw.port_channels || []).filter((pc) => pc.status === 'degraded').length,
      }))
    );
  });

  router.get('/switches/config-changes/recent', (req, res) => {
    const limit = Math.max(1, Number(req.query.limit) || 20);
    const changes = [];
    for (const snaps of state.configSnapshots.values()) {
      for (const s of snaps) {
        if (s.changed_from_previous) {
          changes.push({
            snapshot_id: s.id,
            switch_id: s.switch_id,
            switch_name: s.switch_name,
            snapshot_date: s.snapshot_date,
            lines_added: s.lines_added,
            lines_removed: s.lines_removed,
          });
        }
      }
    }
    changes.sort((a, b) => (a.snapshot_date < b.snapshot_date ? 1 : -1));
    res.json(changes.slice(0, limit));
  });

  router.post('/switches/demo/seed', requireAdmin, (_req, res) => {
    seedDemoData(state);
    addAppLog(state, 'info', 'collector', 'Ambiente de demonstração recarregado com sucesso.');
    res.json({ ok: true, switches: state.switches.length });
  });

  router.get('/switches', (req, res) => {
    const siteId = req.query.site_id ? Number(req.query.site_id) : null;
    const list = state.switches
      .filter((s) => !siteId || s.site_id === siteId)
      .map(({ ports, vlans, mac_entries, stp_instances, ...rest }) => rest);
    res.json(list);
  });

  router.post('/switches', requireAdmin, (req, res) => {
    const body = req.body || {};
    const name = String(body.name || '').trim();
    const ip = String(body.ip_address || '').trim();
    if (!name || !ip) return res.status(400).json({ detail: 'Nome e IP são obrigatórios.' });
    const site = state.sites.find((s) => s.id === Number(body.site_id));
    const sw = {
      id: nextId(state),
      name,
      hostname: name,
      ip_address: ip,
      site_id: site?.id ?? null,
      site_name: site?.name ?? 'Sem localidade',
      vendor: body.vendor || 'cisco_ios',
      model: body.model || 'Switch Gerenciável',
      image_url: body.image_url || '',
      protocol: body.protocol || 'ssh',
      port: Number(body.port || 22),
      username: body.username || 'admin',
      status: 'online',
      base_latency: 3.5,
      base_cpu: body.vendor === 'cisco_ios' ? 24 : null,
      uplink_to: null,
      last_collected_at: utcIso(),
      hardware: {
        firmware_version: 'Firmware padrão',
        serial_number: `SN-${Date.now().toString().slice(-6)}`,
        uptime_seconds: 86400,
        temperature_c: 38,
        temp_status: 'ok',
        fans: [{ name: 'Fan 1', status: 'ok', rpm: 3600 }],
        power_supplies: [{ name: 'PSU 1', status: 'ok', watts: 120 }],
        stack: { enabled: false, members: [] },
        poe: { supported: false, budget_watts: 0, used_watts: 0 },
      },
      port_channels: [],
      ports: Array.from({ length: 24 }, (_, idx) => ({
        id: nextId(state),
        name: `Gi1/0/${idx + 1}`,
        description: idx === 23 ? 'Uplink' : null,
        status: idx < 8 || idx === 23 ? 'up' : 'down',
        port_type: idx === 23 ? 'trunk' : 'access',
        native_vlan: 10,
        allowed_vlans: idx === 23 ? '10,99' : null,
        speed: idx < 8 || idx === 23 ? 'a-1000' : 'auto',
        duplex: idx < 8 || idx === 23 ? 'a-full' : 'auto',
        is_uplink: idx === 23,
        uplink_remote_device: null,
        uplink_remote_port: null,
        connected_device_type: idx < 8 ? 'host' : null,
        connected_device_name: idx < 8 ? `EST-${idx + 1}` : null,
        connected_device_ip: idx < 8 ? `10.10.9.${10 + idx}` : null,
        poe: null,
        sfp: null,
        counters: { in_packets: 12000, out_packets: 9800, in_bytes: 9800000, out_bytes: 7200000, crc_errors: 0, input_errors: 0, output_drops: 0, collisions: 0, rate_in_bps: 1200000, rate_out_bps: 800000 },
      })),
      vlans: [{ id: nextId(state), vlan_id: 10, name: 'CORP_DATA', status: 'active' }],
      mac_entries: [],
      stp_instances: [],
    };
    state.switches.push(sw);
    state.configSnapshots.set(sw.id, [
      {
        id: nextId(state),
        switch_id: sw.id,
        switch_name: sw.name,
        snapshot_date: utcDate(),
        raw_config: `! Running config for ${sw.name}\nhostname ${sw.name}\n!\nend`,
        changed_from_previous: false,
        lines_added: 4,
        lines_removed: 0,
        created_at: utcIso(),
        prev_config: null,
        prev_date: null,
      },
    ]);
    addAppLog(state, 'info', 'collector', `Switch ${sw.name} cadastrado.`, sw.name);
    res.status(201).json(sw);
  });

  router.get('/switches/:id', (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    if (!sw) return res.status(404).json({ detail: 'Switch não encontrado.' });
    res.json(sw);
  });

  router.patch('/switches/:id', requireAdmin, (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    if (!sw) return res.status(404).json({ detail: 'Switch não encontrado.' });
    const body = req.body || {};
    for (const key of ['name', 'ip_address', 'vendor', 'model', 'image_url', 'protocol', 'username']) {
      if (body[key] !== undefined) sw[key] = body[key];
    }
    if (body.port !== undefined) sw.port = Number(body.port);
    if (body.site_id !== undefined) {
      const site = state.sites.find((s) => s.id === Number(body.site_id));
      sw.site_id = site?.id ?? null;
      sw.site_name = site?.name ?? 'Sem localidade';
    }
    res.json(sw);
  });

  router.delete('/switches/:id', requireAdmin, (req, res) => {
    const idx = state.switches.findIndex((s) => s.id === Number(req.params.id));
    if (idx < 0) return res.status(404).json({ detail: 'Switch não encontrado.' });
    const [removed] = state.switches.splice(idx, 1);
    state.configSnapshots.delete(removed.id);
    addAppLog(state, 'info', 'collector', `Switch ${removed.name} removido.`, removed.name);
    res.status(204).end();
  });

  router.post('/switches/:id/clone', requireAdmin, (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    if (!sw) return res.status(404).json({ detail: 'Switch não encontrado.' });
    const clone = {
      ...structuredClone(sw),
      id: nextId(state),
      name: String(req.body?.name || `${sw.name}-CLONE`),
      ip_address: String(req.body?.ip_address || sw.ip_address),
      last_collected_at: utcIso(),
    };
    state.switches.push(clone);
    state.configSnapshots.set(clone.id, []);
    res.status(201).json(clone);
  });

  router.post('/switches/:id/collect', requireAdmin, (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    if (!sw) return res.status(404).json({ detail: 'Switch não encontrado.' });
    sw.status = 'online';
    sw.last_collected_at = utcIso();
    addAppLog(state, 'info', 'collector', `Coleta simulada concluída para ${sw.name}.`, sw.name);
    res.json({ ok: true, switch_id: sw.id, collected_at: sw.last_collected_at });
  });

  router.get('/switches/:id/ports/:portId/live-detail', (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    const port = sw?.ports.find((p) => p.id === Number(req.params.portId));
    if (!sw || !port) return res.status(404).json({ detail: 'Porta não encontrada.' });
    const c = samplePortCounters(sw, port);
    const lines = [
      `${port.name} is ${port.status}, line protocol is ${port.status === 'up' ? 'up (connected)' : port.status === 'err-disabled' ? 'down (err-disabled)' : 'down (notconnect)'}`,
      `  Description: ${port.description || '(sem descrição)'}`,
      `  MTU 1500 bytes, BW ${port.speed === 'a-10000' ? '10000000' : port.speed === 'a-100' ? '100000' : '1000000'} Kbit/sec, DLY 10 usec,`,
      `  ${port.duplex === 'a-half' ? 'Half-duplex' : 'Full-duplex'}, ${port.speed}, media type is ${port.sfp?.present ? port.sfp.model : '10/100/1000BaseTX'}`,
      `  5 minute input rate ${c.rate_in_bps} bits/sec`,
      `  5 minute output rate ${c.rate_out_bps} bits/sec`,
      `     ${c.in_packets} packets input, ${c.in_bytes} bytes, 0 no buffer`,
      `     ${c.input_errors} input errors, ${c.crc_errors} CRC, 0 frame, 0 overrun, 0 ignored`,
      `     ${c.out_packets} packets output, ${c.out_bytes} bytes, ${c.output_drops} output drops, ${c.collisions} collisions`,
    ];
    if (port.poe?.supported) {
      lines.push(`  Inline Power: ${port.poe.status} (${port.poe.watts}W / max ${port.poe.max_watts}W, ${port.poe.pd_class})`);
    }
    if (port.sfp?.present) {
      lines.push(`  Optical DDM: TX ${port.sfp.tx_dbm} dBm, RX ${port.sfp.rx_dbm} dBm, Temp ${port.sfp.temp_c} C, ${port.sfp.wavelength_nm} nm`);
    }
    res.json({ raw_output: lines.join('\n'), counters: c });
  });

  router.get('/switches/:id/ports/:portId/counters', (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    const port = sw?.ports.find((p) => p.id === Number(req.params.portId));
    if (!sw || !port) return res.status(404).json({ detail: 'Porta não encontrada.' });
    res.json(samplePortCounters(sw, port));
  });

  router.post('/switches/:id/ports/:portId/tdr', (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    const port = sw?.ports.find((p) => p.id === Number(req.params.portId));
    if (!sw || !port) return res.status(404).json({ detail: 'Porta não encontrada.' });
    const result = runCableTdr(sw, port);
    addAppLog(state, 'info', 'diagnostics', `Teste de cabo (TDR) executado por ${req.user.username} em ${sw.name} ${port.name}: ${result.verdict}.`, sw.name);
    res.json(result);
  });

  router.get('/switches/:id/ports/:portId/remediation', (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    const port = sw?.ports.find((p) => p.id === Number(req.params.portId));
    if (!sw || !port) return res.status(404).json({ detail: 'Porta não encontrada.' });
    res.json(buildVendorCli(sw.vendor, port, sw.name));
  });

  router.post('/switches/:id/ports/:portId/actions', requireAdmin, (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    const port = sw?.ports.find((p) => p.id === Number(req.params.portId));
    if (!sw || !port) return res.status(404).json({ detail: 'Porta não encontrada.' });
    const action = String(req.body?.action || '').trim();
    const reason = String(req.body?.reason || '').trim();
    if (!reason || reason.length < 3) {
      return res.status(400).json({ detail: 'Informe o motivo da intervenção (mín. 3 caracteres) para registro de auditoria.' });
    }

    let message = '';
    if (action === 'recover_errdisable') {
      port.status = 'up';
      port.err_disable_reason = null;
      port.speed = 'a-1000';
      port.duplex = 'a-full';
      if (port.poe?.supported) {
        port.poe.status = 'delivering';
        port.poe.watts = 6.8;
        port.poe.pd_class = 'Class 3 (PoE)';
      }
      message = `Porta ${port.name} recuperada de err-disabled (shut / no shut executado).`;
    } else if (action === 'bounce_port') {
      if (port.status === 'err-disabled') {
        port.status = 'up';
        port.err_disable_reason = null;
      }
      if (port.duplex === 'a-half') {
        port.duplex = 'a-full';
        port.speed = 'a-1000';
      }
      message = `Interface ${port.name} reiniciada (shutdown / no shutdown) com renegociação concluída.`;
    } else if (action === 'poe_cycle') {
      if (!port.poe?.supported) return res.status(400).json({ detail: 'Esta porta não possui suporte a PoE.' });
      message = `Ciclo de alimentação PoE concluído em ${port.name} (${port.poe.watts}W restabelecidos).`;
    } else if (action === 'clear_counters') {
      if (port.counters) {
        port.counters.crc_errors = 0;
        port.counters.input_errors = 0;
        port.counters.output_drops = 0;
        port.counters.collisions = 0;
      }
      message = `Contadores de erros e descartes da porta ${port.name} zerados.`;
    } else {
      return res.status(400).json({ detail: 'Ação não reconhecida.' });
    }

    addAppLog(
      state,
      'warning',
      'port_action',
      `[${req.user.username}] ${action} em ${sw.name} ${port.name} — Motivo: ${reason}`,
      sw.name
    );

    res.json({ ok: true, action, message, port, executed_at: utcIso(), executed_by: req.user.username });
  });

  router.get('/switches/:id/config/history', (req, res) => {
    const snaps = state.configSnapshots.get(Number(req.params.id)) || [];
    res.json(
      snaps.map(({ raw_config, prev_config, ...meta }) => meta)
    );
  });

  router.get('/switches/:id/config/diff/:snapId', (req, res) => {
    const snaps = state.configSnapshots.get(Number(req.params.id)) || [];
    const snap = snaps.find((s) => s.id === Number(req.params.snapId));
    if (!snap) return res.status(404).json({ detail: 'Snapshot não encontrado.' });
    const prev = snap.prev_config ?? snap.raw_config;
    const rawCurrent = req.user.role === 'admin' ? snap.raw_config : maskSecrets(snap.raw_config);
    const rawPrev = req.user.role === 'admin' ? prev : maskSecrets(prev);
    res.json({
      from_date: snap.prev_date || snap.snapshot_date,
      to_date: snap.snapshot_date,
      lines: computeSimpleDiff(rawPrev, rawCurrent),
    });
  });

  router.get('/switches/:id/config/snapshots/:snapId', (req, res) => {
    const snaps = state.configSnapshots.get(Number(req.params.id)) || [];
    const snap = snaps.find((s) => s.id === Number(req.params.snapId));
    if (!snap) return res.status(404).json({ detail: 'Snapshot não encontrado.' });
    res.json({
      raw_config: req.user.role === 'admin' ? snap.raw_config : maskSecrets(snap.raw_config),
    });
  });

  router.post('/switches/:id/config/capture', requireAdmin, (req, res) => {
    const sw = state.switches.find((s) => s.id === Number(req.params.id));
    if (!sw) return res.status(404).json({ detail: 'Switch não encontrado.' });
    const snaps = state.configSnapshots.get(sw.id) || [];
    const latest = snaps[0];
    const snap = {
      id: nextId(state),
      switch_id: sw.id,
      switch_name: sw.name,
      snapshot_date: utcDate(),
      raw_config: latest ? latest.raw_config : `! Running configuration for ${sw.name}\nhostname ${sw.name}\nend`,
      changed_from_previous: false,
      lines_added: 0,
      lines_removed: 0,
      created_at: utcIso(),
      prev_config: latest?.raw_config || null,
      prev_date: latest?.snapshot_date || null,
    };
    snaps.unshift(snap);
    state.configSnapshots.set(sw.id, snaps);
    addAppLog(state, 'info', 'config_capture', `Snapshot manual salvo para ${sw.name}.`, sw.name);
    res.json({ ok: true, id: snap.id });
  });

  // ---------- Overview ----------
  router.get('/insights/overview', (req, res) => {
    const hours = Number(req.query.hours) || 24;
    res.json(buildOverview(state, hours));
  });

  // ---------- Diagnostics ----------
  router.get('/diagnostics/checks', (_req, res) => {
    const findings = buildFindings(state);
    const byCat = (cat) => findings.filter((f) => f.category === cat);
    const checks = [
      {
        id: 'stp-stability',
        group: 'Loops e Spanning-Tree',
        title: 'Estabilidade da árvore STP e BPDU Guard',
        status: byCat('stp').length ? 'critical' : 'ok',
        coverage: '6 de 8 switches com leitura de STP (ExtremeXOS não reporta STP nesta versão)',
        why: 'Mudanças constantes de topologia ou portas de acesso sem BPDU Guard permitem que um cabo em loop derrube toda a VLAN.',
        findings: byCat('stp'),
      },
      {
        id: 'port-flapping',
        group: 'Portas e Cabeamento',
        title: 'Oscilação de link (flapping) e negociação half-duplex',
        status: byCat('ports').length ? 'warning' : 'ok',
        coverage: `${state.switches.length} switches monitorados`,
        why: 'Portas caindo e subindo repetidamente ou negociando em half-duplex degradam a rede e sobrecarregam o switch.',
        findings: byCat('ports'),
      },
      {
        id: 'ping-health',
        group: 'Conectividade e Latência',
        title: 'Perda de pacotes e latência nos destinos monitorados',
        status: byCat('ping').length ? 'critical' : 'ok',
        coverage: `${state.pingTargets.length} destinos externos + ${state.switches.length} switches`,
        why: 'Perda acima de 1% derruba chamadas VoIP e trava sistemas em nuvem ou filiais.',
        findings: byCat('ping'),
      },
      {
        id: 'mac-density',
        group: 'Portas e Cabeamento',
        title: 'Concentração anormal de MACs em porta de acesso',
        status: byCat('macs').length ? 'warning' : 'ok',
        coverage: `${state.switches.length} switches com tabela MAC coletada`,
        why: 'Vários MACs numa porta de acesso indicam um mini-switch não gerenciado oculto na mesa.',
        findings: byCat('macs'),
      },
      {
        id: 'vlan-consistency',
        group: 'Configuração e Coleta',
        title: 'Consistência de VLAN nativa nos uplinks',
        status: byCat('vlan').length ? 'info' : 'ok',
        coverage: 'Comparação entre portas trunk pareadas',
        why: 'VLAN nativa divergente entre switches gera tráfego cruzado entre segmentos e avisos CDP.',
        findings: byCat('vlan'),
      },
      {
        id: 'collection-freshness',
        group: 'Configuração e Coleta',
        title: 'Atualização das coletas dos switches',
        status: byCat('collection').length ? 'info' : 'ok',
        coverage: `${state.switches.length} switches cadastrados`,
        why: 'Inventário antigo faz mapas e buscas de MAC mostrarem informações desatualizadas.',
        findings: byCat('collection'),
      },
      {
        id: 'hardware-optics-lag',
        group: 'Hardware, Óptica e Agregação',
        title: 'Transceivers SFP/DDM, PoE, fontes e Port-Channel (LACP)',
        status: byCat('hardware').length ? 'warning' : 'ok',
        coverage: `${state.switches.length} switches com telemetria de chassi, SFP e LACP`,
        why: 'Atenuação óptica em fibra ou membro LACP suspenso reduz redundância e antecipa quedas de uplink.',
        findings: byCat('hardware'),
      },
      {
        id: 'port-errors',
        group: 'Portas e Cabeamento',
        title: 'Erros CRC e descartes nos contadores sFlow',
        status: 'ok',
        coverage: `${state.sflowInterfaces.length} interfaces com contadores ativos`,
        why: 'Erros físicos indicam cabo danificado, conector oxidado ou transceiver defeituoso.',
        findings: [],
      },
    ];
    res.json(checks);
  });

  router.get('/diagnostics/stp', (_req, res) => {
    const byVlan = new Map();
    const unread = [];
    for (const sw of state.switches) {
      if (!sw.stp_instances.length) {
        unread.push(sw.name);
        continue;
      }
      for (const inst of sw.stp_instances) {
        if (!byVlan.has(inst.vlan_id)) byVlan.set(inst.vlan_id, { vlan_id: inst.vlan_id, roots: new Set(), switches: [] });
        const tree = byVlan.get(inst.vlan_id);
        if (inst.is_root_bridge) tree.roots.add(sw.name);
        const blocked = inst.ports
          .filter((p) => p.state !== 'forwarding')
          .map((p) => ({ name: p.interface, state: p.state, role: p.role }));
        tree.switches.push({
          id: sw.id,
          name: sw.name,
          address: inst.bridge_address,
          priority: inst.bridge_priority,
          default_priority: inst.bridge_priority === 32768 + inst.vlan_id,
          is_root: inst.is_root_bridge,
          root: inst.is_root_bridge ? sw.name : 'SW-HOSP-CORE-01',
          root_port: inst.root_port,
          ports: inst.ports.length,
          blocked,
          changes_per_hour: inst.changes_per_hour,
          last_change_at: inst.last_change_at,
          mode: inst.mode,
        });
      }
    }
    const trees = [...byVlan.values()].map((t) => ({ ...t, roots: [...t.roots] }));
    const protection = state.switches
      .filter((s) => s.vendor !== 'extreme_exos')
      .map((sw) => {
        const unstable = sw.name === 'SW-HOSP-ACC-02';
        return {
          id: sw.id,
          name: sw.name,
          date: utcDate(),
          stp_off: false,
          access_ports: 20,
          no_guard: unstable ? Array.from({ length: 18 }, (_, i) => `Gi1/0/${i + 3}`) : [],
          no_edge: unstable ? ['Gi1/0/19', 'Gi1/0/20'] : [],
          filter: [],
          storm_control: !unstable,
          dhcp_snooping: sw.name.includes('CORE') || sw.name.includes('DIST'),
        };
      });
    const events = state.syslogs
      .filter((l) => /SPANTREE|BPDU|MACFLAP|ERR_DISABLE/i.test(`${l.mnemonic} ${l.message}`))
      .slice(0, 20);
    res.json({
      trees,
      unread,
      protection,
      root_changes: [
        {
          switch_name: 'SW-HOSP-ACC-02',
          vlan_id: 10,
          seen_at: utcIso(hoursAgo(10.5)),
          old_root: '0011.aaaa.0004 (SW-HOSP-ACC-02)',
          new_root: '0011.aaaa.0001 (SW-HOSP-CORE-01)',
        },
      ],
      events,
    });
  });

  router.get('/diagnostics/ping', (req, res) => {
    const hours = Number(req.query.hours) || 24;
    res.json(buildPingData(state, hours));
  });

  router.post('/diagnostics/targets', requireAdmin, (req, res) => {
    const name = String(req.body?.name || '').trim();
    const address = String(req.body?.address || '').trim();
    if (!name || !address) return res.status(400).json({ detail: 'Nome e endereço são obrigatórios.' });
    const target = {
      id: nextId(state),
      name,
      address,
      latency_limit_ms: req.body?.latency_limit_ms ? Number(req.body.latency_limit_ms) : null,
      enabled: req.body?.enabled ?? true,
      base_lat: 8.5,
      jitter: 1.1,
      loss: 0,
    };
    state.pingTargets.push(target);
    res.status(201).json(target);
  });

  router.put('/diagnostics/targets/:id', requireAdmin, (req, res) => {
    const target = state.pingTargets.find((t) => t.id === Number(req.params.id));
    if (!target) return res.status(404).json({ detail: 'Destino não encontrado.' });
    if (req.body?.name !== undefined) target.name = String(req.body.name).trim();
    if (req.body?.address !== undefined) target.address = String(req.body.address).trim();
    if (req.body?.enabled !== undefined) target.enabled = Boolean(req.body.enabled);
    if (req.body?.latency_limit_ms !== undefined) {
      target.latency_limit_ms = req.body.latency_limit_ms == null ? null : Number(req.body.latency_limit_ms);
    }
    res.json(target);
  });

  router.delete('/diagnostics/targets/:id', requireAdmin, (req, res) => {
    const idx = state.pingTargets.findIndex((t) => t.id === Number(req.params.id));
    if (idx < 0) return res.status(404).json({ detail: 'Destino não encontrado.' });
    state.pingTargets.splice(idx, 1);
    res.json({ ok: true });
  });

  router.get('/diagnostics/settings', (_req, res) => res.json(state.diagnosticsSettings));

  router.put('/diagnostics/settings', requireAdmin, (req, res) => {
    Object.assign(state.diagnosticsSettings, req.body || {});
    res.json(state.diagnosticsSettings);
  });

  // ---------- Flows ----------
  router.get('/flows/links', (_req, res) => {
    res.json(
      state.sflowInterfaces.map((i) => ({
        id: i.id,
        name: i.name,
        switch_id: i.switch_id,
        switch_name: i.switch_name,
        uplink: i.role === 'internal' || i.role === 'edge',
      }))
    );
  });

  router.get('/flows/overview', (req, res) => {
    const hours = Number(req.query.hours) || 24;
    const compare = req.query.compare || 'day';
    const ipFilter = String(req.query.ip || '').trim();
    const serviceFilter = String(req.query.service || '').trim();
    const interfaceId = req.query.interface_id ? Number(req.query.interface_id) : null;
    const { buckets, bucketSeconds } = makeBuckets(hours);
    const scale = hours / 24;

    const timelineSeries = [
      { key: 'smb', label: 'SMB (445)' },
      { key: 'https', label: 'HTTPS (443)' },
      { key: 'pacs', label: 'PACS (104)' },
      { key: 'sql', label: 'ERP SQL (1433)' },
      { key: 'voip', label: 'SIP / RTP' },
    ];

    const timeline = buckets.map((t, i) => {
      const spike = i >= buckets.length - 3 ? 280 : 0;
      const smb = Number((75 + spike + Math.abs(wave(1, i, 35))).toFixed(1));
      const https = Number((64 + Math.abs(wave(2, i, 28))).toFixed(1));
      const pacs = Number((48 + Math.abs(wave(3, i, 20))).toFixed(1));
      const sql = Number((32 + Math.abs(wave(4, i, 14))).toFixed(1));
      const voip = Number((18 + Math.abs(wave(5, i, 8))).toFixed(1));
      const other = Number((14 + Math.abs(wave(6, i, 6))).toFixed(1));
      const ref = Number(((smb + https + pacs + sql + voip + other) * 0.78).toFixed(1));
      return { t, smb, https, pacs, sql, voip, other, reference: ref };
    });

    const hostCatalog = [
      { ip: '10.0.0.20', name: 'PACS', bytes: Math.round(412e9 * scale), previous: Math.round(290e9 * scale), sent: Math.round(360e9 * scale), received: Math.round(52e9 * scale), peers: 14, location: { switch_name: 'SW-HOSP-CORE-01', port: 'Te1/1/2', description: 'Servidores' }, network: { name: 'PACS', critical: true, host: true } },
      { ip: '10.10.3.12', name: 'PC-HOSP-12', bytes: Math.round(318e9 * scale), previous: Math.round(140e9 * scale), sent: Math.round(38e9 * scale), received: Math.round(280e9 * scale), peers: 9, location: { switch_name: 'SW-HOSP-ACC-01', port: 'Gi1/0/4', description: 'Imagem / Radiologia' }, network: null },
      { ip: '10.0.0.30', name: 'Servidor ERP', bytes: Math.round(186e9 * scale), previous: Math.round(172e9 * scale), sent: Math.round(142e9 * scale), received: Math.round(44e9 * scale), peers: 32, location: { switch_name: 'SW-HOSP-CORE-01', port: 'Te1/1/3', description: 'Servidores' }, network: { name: 'Servidor ERP', critical: true, host: true } },
      { ip: '10.10.4.11', name: 'SRV-APP-02', bytes: Math.round(134e9 * scale), previous: Math.round(118e9 * scale), sent: Math.round(96e9 * scale), received: Math.round(38e9 * scale), peers: 11, location: { switch_name: 'SW-HOSP-ACC-02', port: 'Gi1/0/8', description: 'Aplicações' }, network: { name: 'Servidores', critical: false, host: false } },
      { ip: '52.95.163.20', name: 'AWS sa-east-1', bytes: Math.round(98e9 * scale), previous: Math.round(82e9 * scale), sent: Math.round(22e9 * scale), received: Math.round(76e9 * scale), peers: 5, location: null, network: null },
      { ip: '10.10.6.14', name: 'PC-CLIN-14', bytes: Math.round(64e9 * scale), previous: Math.round(58e9 * scale), sent: Math.round(18e9 * scale), received: Math.round(46e9 * scale), peers: 7, location: { switch_name: 'SW-CLIN-ACC-02', port: 'Gi1/0/5', description: 'Consultório 05' }, network: null },
      { ip: '10.20.1.10', name: 'PC-ADM-10', bytes: Math.round(45e9 * scale), previous: Math.round(42e9 * scale), sent: Math.round(15e9 * scale), received: Math.round(30e9 * scale), peers: 6, location: { switch_name: 'SW-ADM-ACC-01', port: 'Gi1/0/2', description: 'Financeiro' }, network: null },
    ];

    const filteredHosts = ipFilter ? hostCatalog.filter((h) => h.ip.includes(ipFilter) || h.name.toLowerCase().includes(ipFilter.toLowerCase())) : hostCatalog;
    const services = [
      { key: 'tcp:445', label: 'SMB (445)', bytes: Math.round(390e9 * scale), previous: Math.round(215e9 * scale), packets: Math.round(310e6 * scale) },
      { key: 'tcp:443', label: 'HTTPS (443)', bytes: Math.round(245e9 * scale), previous: Math.round(230e9 * scale), packets: Math.round(218e6 * scale) },
      { key: 'tcp:104', label: 'PACS (104)', bytes: Math.round(180e9 * scale), previous: Math.round(165e9 * scale), packets: Math.round(145e6 * scale) },
      { key: 'tcp:1433', label: 'ERP SQL (1433)', bytes: Math.round(112e9 * scale), previous: Math.round(108e9 * scale), packets: Math.round(98e6 * scale) },
      { key: 'udp:5060', label: 'SIP / RTP', bytes: Math.round(54e9 * scale), previous: Math.round(51e9 * scale), packets: Math.round(74e6 * scale) },
    ].filter((s) => !serviceFilter || s.key === serviceFilter);

    const conversations = [
      { a: '10.0.0.20', a_name: 'PACS', b: '10.10.3.12', b_name: 'PC-HOSP-12', service_key: 'tcp:445', service: 'SMB (445)', bytes: Math.round(285e9 * scale), previous: Math.round(110e9 * scale) },
      { a: '10.10.3.12', a_name: 'PC-HOSP-12', b: '10.0.0.20', b_name: 'PACS', service_key: 'tcp:104', service: 'PACS (104)', bytes: Math.round(122e9 * scale), previous: Math.round(114e9 * scale) },
      { a: '10.10.4.11', a_name: 'SRV-APP-02', b: '52.95.163.20', b_name: 'AWS sa-east-1', service_key: 'tcp:443', service: 'HTTPS (443)', bytes: Math.round(98e9 * scale), previous: Math.round(84e9 * scale) },
      { a: '10.0.0.30', a_name: 'Servidor ERP', b: '10.10.6.14', b_name: 'PC-CLIN-14', service_key: 'tcp:1433', service: 'ERP SQL (1433)', bytes: Math.round(52e9 * scale), previous: Math.round(49e9 * scale) },
      { a: '10.0.0.30', a_name: 'Servidor ERP', b: '10.20.1.10', b_name: 'PC-ADM-10', service_key: 'tcp:1433', service: 'ERP SQL (1433)', bytes: Math.round(36e9 * scale), previous: Math.round(35e9 * scale) },
    ].filter((c) => (!ipFilter || c.a.includes(ipFilter) || c.b.includes(ipFilter)) && (!serviceFilter || c.service_key === serviceFilter));

    const totalBytes = services.reduce((s, x) => s + x.bytes, 0) || Math.round(40e9 * scale);
    const totalPrev = services.reduce((s, x) => s + x.previous, 0) || Math.round(34e9 * scale);
    const totalPackets = services.reduce((s, x) => s + x.packets, 0) || Math.round(32e6 * scale);
    const pickedHost = ipFilter ? hostCatalog.find((h) => h.ip === ipFilter) : null;

    res.json({
      totals: {
        bytes: totalBytes,
        previous_bytes: totalPrev,
        packets: totalPackets,
        hosts: 42,
        samples: Math.round(totalPackets / 2048),
      },
      compare: { mode: compare, complete: true },
      aggregated: hours > 168,
      bucket_seconds: bucketSeconds,
      timeline_series: timelineSeries,
      timeline,
      top_sources: filteredHosts.slice(0, 6),
      top_destinations: [...filteredHosts].sort((a, b) => b.received - a.received).slice(0, 6),
      services,
      conversations,
      sites: state.sites.map((s, idx) => ({
        key: String(s.id),
        name: s.name,
        sent: Math.round((320e9 / (idx + 1)) * scale),
        received: Math.round((270e9 / (idx + 1)) * scale),
        previous: Math.round((510e9 / (idx + 1)) * scale),
      })),
      vlans: [
        { vlan: 10, bytes: Math.round(480e9 * scale), previous: Math.round(390e9 * scale) },
        { vlan: 30, bytes: Math.round(390e9 * scale), previous: Math.round(310e9 * scale) },
        { vlan: 20, bytes: Math.round(82e9 * scale), previous: Math.round(78e9 * scale) },
      ],
      hosts: filteredHosts,
      exporters: state.sflowExporters.map((e, idx) => ({
        agent_ip: e.agent_ip,
        switch_id: e.switch_id,
        switch_name: e.switch_name,
        last_seen: e.last_seen,
        sampling_rate: e.sampling_rate,
        bytes: Math.round((320e9 / (idx + 1)) * scale),
      })),
      link: interfaceId ? { measured_bytes: Math.round(totalBytes * 1.04) } : null,
      ip_name: pickedHost?.name || null,
      location: pickedHost?.location || null,
      network: pickedHost?.network || null,
      service_label: services.find((s) => s.key === serviceFilter)?.label || null,
    });
  });

  // ---------- Alerts ----------
  router.get('/alerts', (req, res) => {
    const status = req.query.status || 'open';
    const group = req.query.group || '';
    const filtered = state.alerts.filter((a) => {
      const statusOk = status === 'closed' ? a.ended_at != null : a.ended_at == null;
      const groupOk = !group || (group === 'traffic' ? a.kind === 'traffic' : a.kind !== 'traffic');
      return statusOk && groupOk;
    });
    res.json({
      enabled: state.alertSettings.enabled,
      open_count: state.alerts.filter((a) => a.ended_at == null).length,
      learning: {
        interfaces: state.sflowInterfaces.length,
        learned: state.sflowInterfaces.length,
        learning_days: state.alertSettings.learning_days,
        first_ready_at: null,
      },
      alerts: filtered,
    });
  });

  router.get('/alerts/rules', (_req, res) => res.json(state.securityRules));

  router.put('/alerts/rules/:kind', requireAdmin, (req, res) => {
    const rule = state.securityRules.find((r) => r.kind === req.params.kind);
    if (!rule) return res.status(404).json({ detail: 'Regra não encontrada.' });
    const body = req.body || {};
    if (body.enabled !== undefined) {
      rule.enabled = Boolean(body.enabled);
      rule.status = rule.enabled ? 'active' : 'disabled';
    }
    if (body.severity) rule.severity = body.severity;
    if (body.window_minutes) rule.window_minutes = Number(body.window_minutes);
    if (body.params) {
      for (const f of rule.fields) {
        if (body.params[f.key] !== undefined) f.value = body.params[f.key];
      }
    }
    res.json(rule);
  });

  router.get('/alerts/exceptions', (_req, res) => res.json(state.securityExceptions));

  router.post('/alerts/exceptions', requireAdmin, (req, res) => {
    const item = {
      id: nextId(state),
      cidr: String(req.body?.cidr || '').trim(),
      name: String(req.body?.name || '').trim(),
      rules: Array.isArray(req.body?.rules) ? req.body.rules : [],
    };
    state.securityExceptions.push(item);
    res.status(201).json(item);
  });

  router.delete('/alerts/exceptions/:id', requireAdmin, (req, res) => {
    const idx = state.securityExceptions.findIndex((e) => e.id === Number(req.params.id));
    if (idx >= 0) state.securityExceptions.splice(idx, 1);
    res.status(204).end();
  });

  router.get('/alerts/calendar', (_req, res) => res.json(state.alertCalendar));

  router.post('/alerts/calendar', requireAdmin, (req, res) => {
    const item = {
      id: nextId(state),
      kind: req.body?.kind || 'maintenance',
      name: String(req.body?.name || '').trim(),
      starts_at: utcIso(req.body?.starts_at || new Date()),
      ends_at: utcIso(req.body?.ends_at || new Date(Date.now() + 3600000)),
      switch_id: req.body?.switch_id ? Number(req.body.switch_id) : null,
    };
    state.alertCalendar.push(item);
    res.status(201).json(item);
  });

  router.delete('/alerts/calendar/:id', requireAdmin, (req, res) => {
    const idx = state.alertCalendar.findIndex((c) => c.id === Number(req.params.id));
    if (idx >= 0) state.alertCalendar.splice(idx, 1);
    res.status(204).end();
  });

  router.get('/alerts/settings', (_req, res) => res.json(state.alertSettings));

  router.put('/alerts/settings', requireAdmin, (req, res) => {
    Object.assign(state.alertSettings, req.body || {});
    res.json(state.alertSettings);
  });

  router.patch('/alerts/:id', requireAdmin, (req, res) => {
    const alert = state.alerts.find((a) => a.id === Number(req.params.id));
    if (!alert) return res.status(404).json({ detail: 'Alerta não encontrado.' });
    alert.verdict = req.body?.verdict ?? null;
    res.json(alert);
  });

  router.get('/alerts/:id/firewall', (req, res) => {
    const alert = state.alerts.find((a) => a.id === Number(req.params.id));
    if (!alert) return res.status(404).json({ detail: 'Alerta não encontrado.' });
    if (!state.firewalls.some((f) => f.authorized)) {
      return res.json({ status: 'no-firewall', users: [], rows: [] });
    }
    if (alert.kind === 'port_scan') {
      return res.json({
        status: 'matched',
        matched: 38,
        checked: 40,
        conversations: 118,
        total_rows: 1,
        users: [{ user: 'recepcao03' }],
        rows: [
          {
            user: 'recepcao03',
            action: 'blocked',
            rule: 'Bloqueio implícito (ID 0)',
            firewall: 'FW-HOSP-01',
            src_ip: '10.10.3.15',
            nat_src_ip: null,
            dst_ip: '10.0.0.30',
            nat_dst_ip: null,
            app: 'TCP 445 / 1433 / 3389',
            conversations: 38,
            first_at: alert.started_at,
            last_at: utcIso(minutesAgo(3)),
            confidence: 'high',
            doubts: [],
          },
        ],
      });
    }
    return res.json({
      status: 'matched',
      matched: 14,
      checked: 16,
      conversations: 16,
      total_rows: 1,
      users: [],
      rows: [
        {
          user: 'enfermagem04',
          action: 'allowed',
          rule: 'Rede Interna PACS (ID 7)',
          firewall: 'FW-HOSP-01',
          src_ip: '10.0.0.20',
          nat_src_ip: null,
          dst_ip: '10.10.3.12',
          nat_dst_ip: null,
          app: 'SMB (445)',
          conversations: 14,
          first_at: alert.started_at,
          last_at: utcIso(minutesAgo(2)),
          confidence: 'high',
          doubts: [],
        },
      ],
    });
  });

  // ---------- Capacity ----------
  router.get('/capacity/links', (req, res) => {
    res.json(buildCapacityLinks(state, req.query.days));
  });

  router.patch('/capacity/links/:id', requireAdmin, (req, res) => {
    const iface = state.sflowInterfaces.find((i) => i.id === Number(req.params.id));
    if (!iface) return res.status(404).json({ detail: 'Interface não encontrada.' });
    iface.capacity_bps = req.body?.capacity_mbps ? Number(req.body.capacity_mbps) * 1e6 : null;
    res.json({ ok: true, id: iface.id, capacity_bps: iface.capacity_bps });
  });

  router.get('/capacity/links/:id/trend', (req, res) => {
    const iface = state.sflowInterfaces.find((i) => i.id === Number(req.params.id));
    if (!iface) return res.status(404).json({ detail: 'Interface não encontrada.' });
    const side = req.query.side === 'out' ? 'out' : 'in';
    const cap = iface.capacity_bps || iface.speed_bps || 1e9;
    const limitBps = cap * (state.capacitySettings.limit_pct / 100);
    const base = side === 'in' ? iface.in_bps || 150e6 : iface.out_bps || 90e6;
    const points = [];
    for (let w = 12; w >= 0; w--) {
      const level = Math.round(base * (0.82 + ((12 - w) / 12) * 0.35));
      points.push({
        day: utcDate(daysAgo(w * 7)),
        level,
        expected: null,
        low: null,
        high: null,
      });
    }
    const lastLevel = points[points.length - 1].level;
    const weeklyGrowth = iface.switch_name === 'SW-CLIN-ACC-02' ? 9e6 : 4e6;
    for (let w = 1; w <= 16; w++) {
      const expected = Math.round(lastLevel + w * weeklyGrowth);
      const margin = Math.round(w * 2.2e6);
      points.push({
        day: utcDate(new Date(Date.now() + w * 7 * 86400000)),
        level: null,
        expected,
        low: Math.max(0, expected - margin),
        high: expected + margin,
      });
    }
    const growing = iface.switch_name === 'SW-CLIN-ACC-02';
    res.json({
      status: lastLevel >= limitBps ? 'reached' : growing ? 'growing' : 'beyond',
      limit_bps: limitBps,
      date: utcDate(new Date(Date.now() + 74 * 86400000)),
      earliest: utcDate(new Date(Date.now() + 52 * 86400000)),
      latest: utcDate(new Date(Date.now() + 108 * 86400000)),
      horizon: utcDate(new Date(Date.now() + 365 * 86400000)),
      monthly_growth: weeklyGrowth * 4.3,
      monthly_margin: 8.5e6,
      history_days: 90,
      needed_days: state.capacitySettings.min_history_days,
      used_from: utcDate(daysAgo(90)),
      used_until: utcDate(),
      points,
    });
  });

  router.get('/capacity/traffic', (req, res) => {
    const days = Math.max(1, Number(req.query.days) || 30);
    const factor = days / 30;
    const categories = {
      inside: Math.round(14.2e12 * factor),
      between: Math.round(5.4e12 * factor),
      aws: Math.round(2.8e12 * factor),
      internet: Math.round(3.6e12 * factor),
      unknown: Math.round(0.9e12 * factor),
    };
    const totalBytes = Object.values(categories).reduce((a, b) => a + b, 0);
    const pairs = [
      { src: 'Hospital', dst: 'Hospital', category: 'inside', bytes: categories.inside, pct: (100 * categories.inside) / totalBytes },
      { src: 'Clínica X', dst: 'Hospital', category: 'between', bytes: Math.round(3.3e12 * factor), pct: (100 * 3.3e12 * factor) / totalBytes },
      { src: 'Sede Adm', dst: 'Hospital', category: 'between', bytes: Math.round(2.1e12 * factor), pct: (100 * 2.1e12 * factor) / totalBytes },
      { src: 'AWS sa-east-1', dst: 'Hospital', category: 'aws', bytes: Math.round(1.9e12 * factor), pct: (100 * 1.9e12 * factor) / totalBytes },
      { src: 'Hospital', dst: 'AWS sa-east-1', category: 'aws', bytes: Math.round(0.9e12 * factor), pct: (100 * 0.9e12 * factor) / totalBytes },
      { src: 'Hospital', dst: 'Internet', category: 'internet', bytes: Math.round(2.4e12 * factor), pct: (100 * 2.4e12 * factor) / totalBytes },
      { src: 'Internet', dst: 'Hospital', category: 'internet', bytes: Math.round(1.2e12 * factor), pct: (100 * 1.2e12 * factor) / totalBytes },
    ];
    const costs = state.capacityPrices.map((p) => {
      const gbMonth = 1820;
      const billable = Math.max(0, gbMonth - (p.free_gb || 0));
      return {
        id: p.id,
        name: p.name,
        gb_month: gbMonth,
        cost_month: Number((billable * p.price_per_gb).toFixed(2)),
      };
    });
    res.json({
      covered_days: days,
      total_bytes: totalBytes,
      small_bytes: Math.round(0.32e12 * factor),
      aws_ready: state.capacityCloud.count > 0,
      currency: state.capacitySettings.currency,
      categories,
      costs,
      pairs,
      more_pairs: 4,
    });
  });

  router.get('/capacity/settings', (_req, res) => res.json(state.capacitySettings));
  router.put('/capacity/settings', requireAdmin, (req, res) => {
    Object.assign(state.capacitySettings, req.body || {});
    res.json(state.capacitySettings);
  });

  router.get('/capacity/cloud', (_req, res) => res.json(state.capacityCloud));
  router.put('/capacity/cloud', requireAdmin, (req, res) => {
    if (req.body?.auto_update !== undefined) state.capacityCloud.auto_update = Boolean(req.body.auto_update);
    res.json(state.capacityCloud);
  });
  router.post('/capacity/cloud/download', requireAdmin, (_req, res) => {
    state.capacityCloud.updated_at = utcIso();
    state.capacityCloud.error = null;
    res.json(state.capacityCloud);
  });
  router.post('/capacity/cloud/upload', requireAdmin, async (req, res) => {
    try {
      await readRawBody(req);
      state.capacityCloud.updated_at = utcIso();
      state.capacityCloud.error = null;
      res.json(state.capacityCloud);
    } catch (err) {
      res.status(err.status || 400).json({ detail: err.message });
    }
  });

  router.get('/capacity/prices', (_req, res) => res.json(state.capacityPrices));
  router.post('/capacity/prices', requireAdmin, (req, res) => {
    const b = req.body || {};
    state.capacityPrices.push({
      id: nextId(state),
      name: String(b.name || '').trim(),
      src: b.src || 'any',
      dst: b.dst || 'any',
      src_label: zoneLabel(b.src, state.sites),
      dst_label: zoneLabel(b.dst, state.sites),
      price_per_gb: Number(b.price_per_gb || 0),
      free_gb: Number(b.free_gb || 0),
    });
    res.json(state.capacityPrices);
  });
  router.delete('/capacity/prices/:id', requireAdmin, (req, res) => {
    const idx = state.capacityPrices.findIndex((p) => p.id === Number(req.params.id));
    if (idx >= 0) state.capacityPrices.splice(idx, 1);
    res.json(state.capacityPrices);
  });

  // ---------- Dependencies ----------
  const filterDeps = (rows, only, ip) =>
    rows.filter((r) => {
      if (ip && r.client.ip !== ip && r.server.ip !== ip) return false;
      if (only === 'new') return r.new;
      if (only === 'deny') return r.verdict === 'deny';
      if (only === 'uncovered') return r.verdict === 'uncovered';
      if (only === 'rare') return r.rare;
      if (only === 'attempt') return r.attempt;
      return true;
    });

  router.get('/dependencies/graph', (req, res) => {
    const days = Number(req.query.days) || 7;
    const only = req.query.only || 'all';
    const level = req.query.level || 'site';
    const focus = req.query.focus || '';
    const { rows } = buildDependencyData(state, days);
    const keyOf = (h) => (level === 'asset' ? h.ip : level === 'network' ? h.network || h.ip : h.site || 'Externo');
    const labelOf = (h) => (level === 'asset' ? h.name || h.ip : level === 'network' ? h.network || h.ip : h.site || 'Externo');
    const chosen = filterDeps(rows, only, level === 'asset' && focus && /^\d+\.\d+/.test(focus) ? focus : '');

    const nodeMap = new Map();
    const edgeMap = new Map();
    for (const r of chosen) {
      const sk = keyOf(r.client);
      const dk = keyOf(r.server);
      if (!nodeMap.has(sk)) nodeMap.set(sk, { key: sk, label: labelOf(r.client), bytes: 0, inside: 0, assets: new Set() });
      if (!nodeMap.has(dk)) nodeMap.set(dk, { key: dk, label: labelOf(r.server), bytes: 0, inside: 0, assets: new Set() });
      nodeMap.get(sk).assets.add(r.client.ip);
      nodeMap.get(dk).assets.add(r.server.ip);
      if (sk === dk) {
        nodeMap.get(sk).inside += r.bytes;
        continue;
      }
      nodeMap.get(sk).bytes += r.bytes;
      nodeMap.get(dk).bytes += r.bytes;
      const ek = `${sk}>${dk}`;
      if (!edgeMap.has(ek)) {
        edgeMap.set(ek, { src: sk, dst: dk, bytes: 0, conversations: 0, apps: new Set(), new: 0, deny: 0 });
      }
      const e = edgeMap.get(ek);
      e.bytes += r.bytes;
      e.conversations += 1;
      e.apps.add(r.app);
      if (r.new) e.new += 1;
      if (r.verdict === 'deny') e.deny += 1;
    }

    res.json({
      first_day: utcDate(daysAgo(30)),
      more_nodes: 0,
      nodes: [...nodeMap.values()].map((n) => ({ ...n, assets: n.assets.size })),
      edges: [...edgeMap.values()].map((e) => ({ ...e, apps: [...e.apps] })),
    });
  });

  router.get('/dependencies/conversations', (req, res) => {
    const days = Number(req.query.days) || 7;
    const only = req.query.only || 'all';
    const ip = req.query.ip || '';
    const { since, until, before, rows } = buildDependencyData(state, days);
    const scoped = ip ? rows.filter((r) => r.client.ip === ip || r.server.ip === ip) : rows;
    const shown = filterDeps(rows, only, ip);
    const assetMatch = ip ? rows.find((r) => r.client.ip === ip)?.client || rows.find((r) => r.server.ip === ip)?.server : null;

    res.json({
      since,
      until,
      before,
      comparable: true,
      history_days: 30,
      needed_days: 7,
      has_policy: state.dependencyPolicy.length > 0,
      sampling_rate: 2048,
      sure_packets: 6144,
      asset: assetMatch,
      counts: {
        all: scoped.length,
        new: scoped.filter((r) => r.new).length,
        deny: scoped.filter((r) => r.verdict === 'deny').length,
        uncovered: scoped.filter((r) => r.verdict === 'uncovered').length,
        rare: scoped.filter((r) => r.rare).length,
        attempt: scoped.filter((r) => r.attempt).length,
      },
      total: shown.length,
      rows: shown,
    });
  });

  router.get('/dependencies/conversations.csv', (req, res) => {
    const { rows } = buildDependencyData(state, req.query.days);
    const lines = [
      'cliente_ip;cliente_nome;servidor_ip;servidor_nome;aplicacao;bytes;amostras;veredito',
      ...rows.map((r) => [r.client.ip, r.client.name, r.server.ip, r.server.name, r.app, Math.round(r.bytes), r.samples, r.verdict].join(';')),
    ];
    res.setHeader('Content-Type', 'text/csv; charset=utf-8');
    res.setHeader('Content-Disposition', 'attachment; filename="dependencias-conversas.csv"');
    res.send(`\ufeff${lines.join('\n')}`);
  });

  router.get('/dependencies/assets', (req, res) => {
    const q = String(req.query.q || '').trim().toLowerCase();
    const { rows } = buildDependencyData(state, req.query.days);
    const map = new Map();
    for (const r of rows) {
      for (const [host, role] of [[r.client, 'uses'], [r.server, 'serves']]) {
        if (!map.has(host.ip)) map.set(host.ip, { ip: host.ip, name: host.name, serves: 0, uses: 0, bytes: 0 });
        const entry = map.get(host.ip);
        entry[role] += 1;
        entry.bytes += r.bytes;
      }
    }
    const found = [...map.values()].filter((a) => !q || a.ip.includes(q) || (a.name || '').toLowerCase().includes(q));
    res.json(found);
  });

  router.get('/dependencies/vlans', (req, res) => {
    const siteId = req.query.site_id ? Number(req.query.site_id) : null;
    const siteName = siteId ? state.sites.find((s) => s.id === siteId)?.name : null;
    const { rows } = buildDependencyData(state, req.query.days);
    const scoped = rows.filter((r) => !r.attempt && (!siteName || r.client.site === siteName || r.server.site === siteName));
    const vlanMap = new Map();
    const cellMap = new Map();
    for (const r of scoped) {
      const ck = r.client.vlan ? `vlan:${r.client.vlan}` : 'ext';
      const sk = r.server.vlan ? `vlan:${r.server.vlan}` : 'ext';
      vlanMap.set(ck, r.client.vlan ? `VLAN ${r.client.vlan}` : 'Externo / Nuvem');
      vlanMap.set(sk, r.server.vlan ? `VLAN ${r.server.vlan}` : 'Externo / Nuvem');
      const key = `${ck}>${sk}`;
      if (!cellMap.has(key)) cellMap.set(key, { client: ck, server: sk, bytes: 0, conversations: 0, apps: new Set(), new: 0, deny: 0 });
      const cell = cellMap.get(key);
      cell.bytes += r.bytes;
      cell.conversations += 1;
      cell.apps.add(r.app);
      if (r.new) cell.new += 1;
      if (r.verdict === 'deny') cell.deny += 1;
    }
    res.json({
      sampling_rate: 2048,
      sure_packets: 6144,
      vlans: [...vlanMap.entries()].map(([key, label]) => ({ key, label })),
      cells: [...cellMap.values()].map((c) => ({ ...c, apps: [...c.apps] })),
    });
  });

  router.get('/dependencies/vlans.csv', (req, res) => {
    const { rows } = buildDependencyData(state, req.query.days);
    const lines = [
      'vlan_origem;vlan_destino;aplicacao;bytes',
      ...rows.map((r) => [r.client.vlan ?? 'externo', r.server.vlan ?? 'externo', r.app, Math.round(r.bytes)].join(';')),
    ];
    res.setHeader('Content-Type', 'text/csv; charset=utf-8');
    res.setHeader('Content-Disposition', 'attachment; filename="dependencias-vlans.csv"');
    res.send(`\ufeff${lines.join('\n')}`);
  });

  router.get('/dependencies/policy', (req, res) => {
    const { rows } = buildDependencyData(state, req.query.days);
    const rules = state.dependencyPolicy.map((r) => {
      const matched = rows.filter((c) => c.rule === r.name);
      return {
        ...r,
        conversations: matched.length,
        bytes: matched.reduce((s, x) => s + x.bytes, 0),
      };
    });
    res.json({
      rules,
      counts: {
        deny: rows.filter((r) => r.verdict === 'deny').length,
        uncovered: rows.filter((r) => r.verdict === 'uncovered').length,
      },
    });
  });

  router.post('/dependencies/policy', requireAdmin, (req, res) => {
    const b = req.body || {};
    const rule = {
      id: nextId(state),
      name: String(b.name || '').trim(),
      action: b.action === 'deny' ? 'deny' : 'allow',
      src: b.src || 'any',
      dst: b.dst || 'any',
      src_label: zoneLabel(b.src, state.sites),
      dst_label: zoneLabel(b.dst, state.sites),
      protocol: b.protocol ? Number(b.protocol) : null,
      port_from: b.port_from ? Number(b.port_from) : null,
      port_to: b.port_to ? Number(b.port_to) : b.port_from ? Number(b.port_from) : null,
    };
    state.dependencyPolicy.push(rule);
    res.status(201).json(rule);
  });

  router.put('/dependencies/policy/:id', requireAdmin, (req, res) => {
    const rule = state.dependencyPolicy.find((r) => r.id === Number(req.params.id));
    if (!rule) return res.status(404).json({ detail: 'Regra não encontrada.' });
    const b = req.body || {};
    rule.name = String(b.name || rule.name).trim();
    rule.action = b.action === 'deny' ? 'deny' : 'allow';
    rule.src = b.src || 'any';
    rule.dst = b.dst || 'any';
    rule.src_label = zoneLabel(rule.src, state.sites);
    rule.dst_label = zoneLabel(rule.dst, state.sites);
    rule.protocol = b.protocol ? Number(b.protocol) : null;
    rule.port_from = b.port_from ? Number(b.port_from) : null;
    rule.port_to = b.port_to ? Number(b.port_to) : rule.port_from;
    res.json(rule);
  });

  router.delete('/dependencies/policy/:id', requireAdmin, (req, res) => {
    const idx = state.dependencyPolicy.findIndex((r) => r.id === Number(req.params.id));
    if (idx >= 0) state.dependencyPolicy.splice(idx, 1);
    res.status(204).end();
  });

  router.post('/dependencies/policy/:id/up', requireAdmin, (req, res) => {
    const idx = state.dependencyPolicy.findIndex((r) => r.id === Number(req.params.id));
    if (idx > 0) {
      const [item] = state.dependencyPolicy.splice(idx, 1);
      state.dependencyPolicy.splice(idx - 1, 0, item);
    }
    res.json({ ok: true });
  });

  router.get('/dependencies/settings', (_req, res) => res.json(state.dependencySettings));
  router.put('/dependencies/settings', requireAdmin, (req, res) => {
    Object.assign(state.dependencySettings, req.body || {});
    res.json(state.dependencySettings);
  });

  // ---------- Reports ----------
  router.get('/reports/summary', (req, res) => {
    const days = Number(req.query.days) || 30;
    const cap = buildCapacityLinks(state, days);
    const critLinks = cap.links.filter((l) => ['saturated', 'peaks'].includes(l.state) || l.projection.status === 'growing');
    const openCount = state.alerts.filter((a) => !a.ended_at).length;
    const critCount = state.alerts.filter((a) => a.severity === 'critical').length;

    res.json({
      client_name: state.notificationSettings.client_name,
      availability_pct: 99.62,
      availability_goal: state.notificationSettings.availability_goal,
      start: utcIso(daysAgo(days)),
      measured_since: utcIso(daysAgo(days)),
      links_measured: cap.links.length > 0,
      links: cap.links,
      critical_links: critLinks,
      incidents: {
        total: state.alerts.length,
        critical: critCount,
        open: openCount,
      },
      story: [
        `Nos últimos ${days} dias, a rede manteve disponibilidade média de 99,62%, acima da meta de ${state.notificationSettings.availability_goal}%.`,
        `Há ${openCount} alertas abertos neste momento: saturação do uplink em SW-HOSP-ACC-01 (tráfego PACS/SMB) e uma varredura de portas originada em 10.10.3.15.`,
        'O switch SW-HOSP-ACC-02 registrou instabilidade de Spanning-Tree e uma porta derrubada por BPDU Guard, exigindo revisão local.',
      ],
      recommendations: [
        { priority: 'high', title: 'Revisar loop e ativar BPDU Guard no SW-HOSP-ACC-02', why: 'Evita que portas de acesso derrubem a árvore Spanning-Tree do hospital.', tab: 'diagnostics' },
        { priority: 'high', title: 'Investigar varredura de portas a partir de 10.10.3.15', why: 'O firewall bloqueou 38 tentativas de acesso em portas administrativas do ERP.', tab: 'alerts' },
        { priority: 'medium', title: 'Planejar upgrade do uplink da Clínica X', why: 'No ritmo atual de crescimento, o link chega ao limite de 70% em cerca de 74 dias.', tab: 'capacity' },
        { priority: 'low', title: 'Documentar mini-switch na porta Gi1/0/7 do SW-CLIN-ACC-02', why: 'Foram vistos 9 MACs na mesma porta de acesso.', tab: 'switches' },
      ],
      incident_list: state.alerts.map((a) => ({
        id: a.id,
        severity: a.severity,
        title: a.kind === 'traffic' ? `Uso elevado em ${a.links[0].name} de ${a.links[0].switch_name}` : `${a.title}: ${a.subject}`,
        started_at: a.started_at,
        ended_at: a.ended_at,
        minutes: Math.max(5, Math.round(((a.ended_at ? Date.parse(`${a.ended_at}Z`) : Date.now()) - Date.parse(`${a.started_at}Z`)) / 60000)),
      })),
    });
  });

  router.get('/reports/incidents/:alertId', (req, res) => {
    const alert = state.alerts.find((a) => a.id === Number(req.params.alertId));
    if (!alert) return res.status(404).json({ detail: 'Incidente não encontrado.' });
    const startMs = Date.parse(`${alert.started_at}Z`);
    const steps = [
      { kind: 'start', at: alert.started_at, title: 'Anomalia detectada', text: alert.hypothesis },
      { kind: 'peak', at: utcIso(new Date(startMs + 12 * 60000)), title: 'Pico registrado', text: alert.kind === 'traffic' ? 'Tráfego atingiu 938 Mbit/s na entrada do uplink.' : '118 portas TCP distintas testadas no destino.' },
      { kind: 'log', at: utcIso(new Date(startMs + 15 * 60000)), title: 'Correlação com firewall', text: 'Registros encontrados no FW-HOSP-01 para o mesmo período.' },
      { kind: 'notice', at: utcIso(new Date(startMs + 16 * 60000)), title: 'Notificação enviada', text: 'Equipe de redes (NOC) avisada por e-mail.' },
    ];
    if (alert.ended_at) {
      steps.push({ kind: 'end', at: alert.ended_at, title: 'Retorno ao normal', text: 'Métrica voltou para dentro da faixa esperada.' });
    }
    const involved =
      alert.kind === 'traffic'
        ? [
            { ip: '10.0.0.20', name: 'PACS', role: 'Origem principal', text: '84% das amostras' },
            { ip: '10.10.3.12', name: 'PC-HOSP-12', role: 'Destino principal', text: 'SW-HOSP-ACC-01 Gi1/0/4' },
          ]
        : [
            { ip: '10.10.3.15', name: 'PC-HOSP-15', role: 'Origem da varredura', text: 'Usuário recepcao03' },
            { ip: '10.0.0.30', name: 'Servidor ERP', role: 'Alvo', text: '118 portas tentadas' },
          ];
    res.json({ ended_at: alert.ended_at, steps, involved });
  });

  router.get('/reports/month.pdf', (req, res) => {
    const month = String(req.query.month || utcDate().slice(0, 7));
    const details = req.query.details !== 'false';
    const pdf = buildMinimalPdf([
      `DCTools - Overview - Relatorio Mensal (${month})`,
      `Cliente: ${state.notificationSettings.client_name}`,
      `Disponibilidade media: 99.62% (Meta: ${state.notificationSettings.availability_goal}%)`,
      `Switches monitorados: ${state.switches.length} (${state.switches.filter((s) => s.status === 'online').length} online)`,
      `Alertas no periodo: ${state.alerts.length} (${state.alerts.filter((a) => !a.ended_at).length} em aberto)`,
      details ? 'Principais pontos: SW-HOSP-ACC-02 (STP / BPDU Guard), SW-HOSP-ACC-01 (uplink PACS).' : 'Anexo tecnico resumido (sem IPs e nomes).',
      `Gerado em UTC: ${utcIso()}`,
    ]);
    res.setHeader('Content-Type', 'application/pdf');
    res.setHeader('Content-Disposition', `attachment; filename="relatorio-${month}.pdf"`);
    res.send(pdf);
  });

  // ---------- Syslogs ----------
  router.get('/syslogs', (req, res) => {
    const search = String(req.query.search || '').trim().toLowerCase();
    const severity = req.query.severity !== undefined && req.query.severity !== '' ? Number(req.query.severity) : null;
    const rows = state.syslogs.filter((l) => {
      if (severity != null && l.severity > severity) return false;
      if (search && !`${l.switch_name} ${l.source_ip} ${l.mnemonic} ${l.message}`.toLowerCase().includes(search)) return false;
      return true;
    });
    res.json(rows.slice(0, 200));
  });

  router.get('/syslogs/stats', (_req, res) => {
    const bySeverity = {};
    for (const l of state.syslogs) {
      bySeverity[l.severity_label] = (bySeverity[l.severity_label] || 0) + 1;
    }
    res.json({ total: state.syslogs.length, by_severity: bySeverity });
  });

  router.post('/syslogs/upload', requireAdmin, async (req, res) => {
    try {
      const raw = await readRawBody(req);
      const { data } = parseMultipartFile(raw, req.headers['content-type']);
      const lines = data.toString('utf8').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      let inserted = 0;
      for (const line of lines.slice(0, 500)) {
        state.syslogs.unshift({
          id: nextId(state),
          switch_id: null,
          switch_name: 'Importado',
          source_ip: '0.0.0.0',
          facility: 23,
          severity: 6,
          severity_label: 'INFO',
          mnemonic: 'IMPORT',
          message: line.slice(0, 400),
          raw_message: line,
          timestamp: utcIso(),
          received_at: utcIso(),
        });
        inserted += 1;
      }
      res.json({ inserted });
    } catch (err) {
      res.status(err.status || 400).json({ detail: err.message });
    }
  });

  // ---------- Tools ----------
  router.get('/tools/settings', (_req, res) => res.json(state.toolsSettings));
  router.put('/tools/settings', requireAdmin, (req, res) => {
    if (req.body?.external_lookups !== undefined) state.toolsSettings.external_lookups = Boolean(req.body.external_lookups);
    if (req.body?.analysts_can_test !== undefined) state.toolsSettings.analysts_can_test = Boolean(req.body.analysts_can_test);
    res.json(state.toolsSettings);
  });

  router.post('/tools/connect', async (req, res) => {
    if (req.user.role !== 'admin' && !state.toolsSettings.analysts_can_test) {
      return res.status(403).json({ detail: 'Testes desabilitados para analistas.' });
    }
    const hostsRaw = String(req.body?.hosts || '').trim();
    const mode = req.body?.mode || 'tcp';
    const portsRaw = String(req.body?.ports || '80, 443');
    const timeoutMs = Math.min(5000, Math.max(400, Number(req.body?.timeout || 1.5) * 1000));
    const hostList = hostsRaw.split(/[\n,;]+/).map((h) => h.trim()).filter(Boolean).slice(0, 20);
    if (!hostList.length) return res.status(400).json({ detail: 'Informe ao menos um destino.' });

    const parsePorts = (txt) => {
      const set = new Set();
      for (const token of txt.split(/[\s,;]+/).filter(Boolean)) {
        const range = /^(\d+)-(\d+)$/.exec(token);
        if (range) {
          for (let p = Number(range[1]); p <= Math.min(Number(range[2]), Number(range[1]) + 25); p++) {
            if (p >= 1 && p <= 65535) set.add(p);
          }
        } else {
          const p = Number(token);
          if (p >= 1 && p <= 65535) set.add(p);
        }
      }
      return [...set].slice(0, 25);
    };

    const defaultPorts = parsePorts(portsRaw);
    const jobs = [];
    for (const entry of hostList) {
      const cleaned = entry.replace(/^https?:\/\//i, '').split('/')[0];
      const hostPort = /^([^:]+):(\d+)$/.exec(cleaned);
      const host = hostPort ? hostPort[1] : cleaned;
      if (mode === 'ping' || mode === 'both') jobs.push({ host, port: null });
      if (mode === 'tcp' || mode === 'both') {
        const list = hostPort ? [Number(hostPort[2])] : defaultPorts;
        for (const p of list) jobs.push({ host, port: p });
      }
    }

    res.setHeader('Content-Type', 'application/x-ndjson; charset=utf-8');
    res.write(`${JSON.stringify({ type: 'start', total: jobs.length })}\n`);
    addAppLog(state, 'info', 'tools', `Teste ${mode} executado por ${req.user.username} em ${hostList.join(', ')}.`);

    const probeTcp = (host, port) =>
      new Promise((resolve) => {
        if (host.startsWith('192.0.2.') || host.startsWith('10.')) {
          const open = [22, 80, 104, 443, 445, 1433, 3389, 8080, 8443].includes(port);
          return setTimeout(() => {
            resolve({
              host,
              ip: host,
              port,
              status: open ? 'open' : 'refused',
              latency_ms: open ? Number((1.4 + (port % 7) * 0.6).toFixed(1)) : null,
              banner: open && port === 22 ? 'SSH-2.0-Cisco-1.25' : null,
              tls: open && (port === 443 || port === 8443) && req.body?.tls
                ? { ok: true, version: 'TLSv1.3', name: host, days_left: 142, expires_at: utcDate(new Date(Date.now() + 142 * 86400000)) }
                : null,
            });
          }, 40);
        }
        const started = Date.now();
        const socket = net.createConnection({ host, port, timeout: timeoutMs });
        const finish = (status, error = null) => {
          socket.destroy();
          resolve({
            host,
            ip: socket.remoteAddress || host,
            port,
            status,
            latency_ms: status === 'open' ? Number((Date.now() - started).toFixed(1)) : null,
            error,
          });
        };
        socket.once('connect', () => finish('open'));
        socket.once('timeout', () => finish('timeout'));
        socket.once('error', (err) => {
          if (err.code === 'ECONNREFUSED') finish('refused');
          else if (err.code === 'ENETUNREACH' || err.code === 'EHOSTUNREACH') finish('unreachable');
          else finish('error', err.message);
        });
      });

    for (const job of jobs) {
      let result;
      if (job.port == null) {
        result = {
          host: job.host,
          ip: job.host,
          port: null,
          status: 'open',
          latency_ms: Number((2.1 + Math.random() * 6).toFixed(1)),
          loss_pct: 0,
          jitter_ms: Number((0.4 + Math.random() * 0.8).toFixed(1)),
        };
      } else {
        result = await probeTcp(job.host, job.port);
      }
      res.write(`${JSON.stringify({ type: 'result', ...result })}\n`);
    }
    res.write(`${JSON.stringify({ type: 'done' })}\n`);
    res.end();
  });

  router.get('/tools/dns', async (req, res) => {
    const q = String(req.query.q || '').trim();
    const type = String(req.query.type || 'A').toUpperCase();
    const server = String(req.query.server || 'system');
    if (!q) return res.status(400).json({ detail: 'Informe um nome ou IP.' });
    const started = Date.now();
    try {
      const isIp = net.isIP(q) !== 0;
      const answers = [];
      if (isIp) {
        const names = await dns.reverse(q).catch(() => []);
        for (const n of names) answers.push({ name: q, type: 'PTR', data: n, ttl: 300 });
      } else {
        const typesToQuery = type === 'ALL' ? ['A', 'AAAA', 'MX', 'NS', 'TXT'] : [type];
        for (const t of typesToQuery) {
          const recs = await dns.resolve(q, t).catch(() => []);
          for (const rec of recs) {
            const val = typeof rec === 'string' ? rec : Array.isArray(rec) ? rec.join(' ') : JSON.stringify(rec);
            answers.push({ name: q, type: t, data: val, ttl: 300 });
          }
        }
      }
      res.json({
        query: q,
        types: isIp ? ['PTR'] : [type],
        server: server === 'system' ? 'DNS local' : server,
        status: answers.length ? 'NOERROR' : 'NXDOMAIN',
        authoritative: false,
        ms: Math.max(1, Date.now() - started),
        answers,
      });
    } catch (err) {
      res.json({
        query: q,
        types: [type],
        server,
        status: 'SERVFAIL',
        authoritative: false,
        ms: Math.max(1, Date.now() - started),
        answers: [],
      });
    }
  });

  router.get('/tools/whois', async (req, res) => {
    const q = String(req.query.q || '').trim();
    if (!q) return res.status(400).json({ detail: 'Informe um IP ou domínio.' });
    let ip = q;
    let resolved = [];
    if (!net.isIP(q)) {
      resolved = await dns.resolve4(q).catch(() => []);
      ip = resolved[0] || q;
    } else {
      resolved = [ip];
    }
    const isPrivate = /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|127\.)/.test(ip);
    const isSpecial = /^192\.0\.2\./.test(ip);
    const knownNet = state.knownNetworks.find((n) => n.cidr.startsWith(ip) || (n.cidr.endsWith('/24') && ip.startsWith(n.cidr.split('.').slice(0, 3).join('.') + '.')));
    const knownSw = state.switches.find((s) => s.ip_address === ip);
    res.json({
      query: q,
      ip,
      resolved,
      scope: isPrivate ? 'private' : isSpecial ? 'special' : 'public',
      known_name: knownSw?.name || (knownNet?.cidr.endsWith('/32') ? knownNet.name : null),
      known_network: knownNet ? `${knownNet.name} (${knownNet.cidr})` : null,
      reverse_dns: knownSw ? `${knownSw.name.toLowerCase()}.hospital.local` : null,
      asn: isPrivate || isSpecial ? null : 16509,
      asn_org: isPrivate || isSpecial ? null : 'Amazon.com, Inc.',
      country: isPrivate || isSpecial ? null : 'BR',
      prefix: isPrivate || isSpecial ? null : `${ip.split('.').slice(0, 3).join('.')}.0/24`,
      announced: isPrivate || isSpecial ? null : true,
      rdap: isPrivate || isSpecial
        ? null
        : {
            organization: 'Registro Público (RDAP)',
            name: 'NET-PUBLIC-DEMO',
            cidr: [`${ip.split('.').slice(0, 3).join('.')}.0/24`],
            range: `${ip.split('.').slice(0, 3).join('.')}.0 - ${ip.split('.').slice(0, 3).join('.')}.255`,
            registered_at: '2020-05-12',
            changed_at: '2025-11-01',
            source: 'LACNIC / ARIN',
            contacts: [{ role: 'abuse', name: 'Abuse Desk', email: 'abuse@example.net' }],
          },
      errors: [],
      raw: null,
      raw_server: null,
    });
  });

  router.post('/tools/traceroute', (req, res) => {
    if (req.user.role !== 'admin' && !state.toolsSettings.analysts_can_test) {
      return res.status(403).json({ detail: 'Testes desabilitados para analistas.' });
    }
    const host = String(req.body?.host || '').trim();
    if (!host) return res.status(400).json({ detail: 'Informe um IP ou hostname de destino.' });
    const result = runTraceroute(state, host, {
      maxHops: req.body?.max_hops,
      count: req.body?.count,
      mode: req.body?.mode,
    });
    addAppLog(state, 'info', 'tools', `${result.mode.toUpperCase()} executado por ${req.user.username} para ${host} (${result.hops.length} saltos).`);
    res.json(result);
  });

  // ---------- Manual Topology ----------
  router.get('/manual-topology', (_req, res) => {
    res.json(
      state.manualTopologies.map(({ background_data, background_mime, nodes, edges, ...meta }) => meta)
    );
  });

  router.post('/manual-topology', requireAdmin, (req, res) => {
    const name = String(req.body?.name || '').trim();
    if (!name) return res.status(400).json({ detail: 'Informe um nome.' });
    const diag = {
      id: nextId(state),
      name,
      background_image_url: null,
      background_data: null,
      background_mime: null,
      updated_at: utcIso(),
      nodes: [],
      edges: [],
    };
    state.manualTopologies.push(diag);
    res.status(201).json({ id: diag.id, name: diag.name, background_image_url: null, updated_at: diag.updated_at });
  });

  router.get('/manual-topology/:id', (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    const { background_data, background_mime, ...out } = diag;
    res.json(out);
  });

  router.delete('/manual-topology/:id', requireAdmin, (req, res) => {
    const idx = state.manualTopologies.findIndex((d) => d.id === Number(req.params.id));
    if (idx < 0) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    state.manualTopologies.splice(idx, 1);
    res.status(204).end();
  });

  router.get('/manual-topology/:id/background', (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag || !diag.background_data) return res.status(404).json({ detail: 'Sem imagem de fundo.' });
    res.setHeader('Content-Type', diag.background_mime || 'image/png');
    res.send(diag.background_data);
  });

  router.post('/manual-topology/:id/background', requireAdmin, async (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    try {
      const raw = await readRawBody(req, 8 * 1024 * 1024);
      const { data, mime } = parseMultipartFile(raw, req.headers['content-type']);
      diag.background_data = data;
      diag.background_mime = mime;
      diag.background_image_url = `/api/manual-topology/${diag.id}/background?v=${Date.now()}`;
      diag.updated_at = utcIso();
      res.json({ background_image_url: diag.background_image_url });
    } catch (err) {
      res.status(err.status || 400).json({ detail: err.message });
    }
  });

  router.post('/manual-topology/:id/nodes', requireAdmin, (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    const b = req.body || {};
    const node = {
      id: nextId(state),
      switch_id: b.switch_id ?? null,
      label: String(b.label || 'Elemento'),
      icon: b.icon || 'generic',
      color: b.color || '#10b981',
      x: Number(b.x ?? 50),
      y: Number(b.y ?? 50),
    };
    diag.nodes.push(node);
    diag.updated_at = utcIso();
    res.status(201).json(node);
  });

  router.patch('/manual-topology/:id/nodes/:nodeId', requireAdmin, (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    const node = diag?.nodes.find((n) => n.id === Number(req.params.nodeId));
    if (!node) return res.status(404).json({ detail: 'Elemento não encontrado.' });
    if (req.body?.x !== undefined) node.x = Number(req.body.x);
    if (req.body?.y !== undefined) node.y = Number(req.body.y);
    diag.updated_at = utcIso();
    res.json(node);
  });

  router.delete('/manual-topology/:id/nodes/:nodeId', requireAdmin, (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    const nid = Number(req.params.nodeId);
    diag.nodes = diag.nodes.filter((n) => n.id !== nid);
    diag.edges = diag.edges.filter((e) => e.from_node_id !== nid && e.to_node_id !== nid);
    diag.updated_at = utcIso();
    res.status(204).end();
  });

  router.post('/manual-topology/:id/edges', requireAdmin, (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    const edge = {
      id: nextId(state),
      from_node_id: Number(req.body?.from_node_id),
      to_node_id: Number(req.body?.to_node_id),
    };
    diag.edges.push(edge);
    diag.updated_at = utcIso();
    res.status(201).json(edge);
  });

  router.delete('/manual-topology/:id/edges/:edgeId', requireAdmin, (req, res) => {
    const diag = state.manualTopologies.find((d) => d.id === Number(req.params.id));
    if (!diag) return res.status(404).json({ detail: 'Topologia não encontrada.' });
    diag.edges = diag.edges.filter((e) => e.id !== Number(req.params.edgeId));
    diag.updated_at = utcIso();
    res.status(204).end();
  });

  // ---------- sFlow ----------
  router.get('/sflow/health', (_req, res) => {
    res.json({
      silent_minutes: state.automation.sflow_silent_minutes,
      samples_per_second: 148.6,
      exporters: state.sflowExporters,
      interfaces: state.sflowInterfaces,
    });
  });

  router.patch('/sflow/exporters/:id', requireAdmin, (req, res) => {
    const exp = state.sflowExporters.find((e) => e.id === Number(req.params.id));
    if (!exp) return res.status(404).json({ detail: 'Exportador não encontrado.' });
    if (req.body?.authorized !== undefined) {
      exp.accepted = Boolean(req.body.authorized);
      exp.status = exp.accepted ? 'ok' : 'blocked';
    }
    res.json(exp);
  });

  router.patch('/sflow/interfaces/:id', requireAdmin, (req, res) => {
    const iface = state.sflowInterfaces.find((i) => i.id === Number(req.params.id));
    if (!iface) return res.status(404).json({ detail: 'Interface não encontrada.' });
    if (req.body?.name !== undefined) {
      iface.name = String(req.body.name || '').trim() || `ifIndex ${iface.if_index}`;
      iface.name_source = req.body.name ? 'manual' : 'mac';
    }
    if (req.body?.role !== undefined) {
      iface.role_manual = req.body.role || null;
      iface.role = iface.role_manual || iface.role_auto;
    }
    res.json(iface);
  });

  router.get('/sflow/interfaces/:id/series', (req, res) => {
    const iface = state.sflowInterfaces.find((i) => i.id === Number(req.params.id));
    if (!iface) return res.status(404).json({ detail: 'Interface não encontrada.' });
    const hours = Number(req.query.hours) || 24;
    const { buckets, bucketSeconds } = makeBuckets(hours);
    const inBase = (iface.in_bps || 120e6) / 1e6;
    const outBase = (iface.out_bps || 68e6) / 1e6;
    const isSpiking = iface.switch_name === 'SW-HOSP-ACC-01' && iface.role === 'internal';
    const series = buckets.map((t, i) => {
      const inExp = Number(Math.max(5, inBase * 0.55 + wave(iface.id, i, inBase * 0.12)).toFixed(1));
      const inLim = Number((inExp * 1.65).toFixed(1));
      const spike = isSpiking && i >= buckets.length - 3 ? 480 : 0;
      const outExp = Number(Math.max(3, outBase * 0.65 + wave(iface.id + 4, i, outBase * 0.1)).toFixed(1));
      const outLim = Number((outExp * 1.65).toFixed(1));
      return {
        t,
        in_mbps: Number(Math.max(1, inExp + spike + wave(iface.id + 2, i, inBase * 0.18)).toFixed(1)),
        out_mbps: Number(Math.max(1, outExp + wave(iface.id + 6, i, outBase * 0.15)).toFixed(1)),
        in_expected: inExp,
        in_limit: inLim,
        out_expected: outExp,
        out_limit: outLim,
      };
    });
    res.json({
      bucket_seconds: bucketSeconds,
      learned: true,
      learning_days: state.alertSettings.learning_days,
      data_since: utcIso(daysAgo(30)),
      series,
    });
  });

  router.get('/sflow/networks', (_req, res) => res.json(state.knownNetworks));
  router.post('/sflow/networks', requireAdmin, (req, res) => {
    const b = req.body || {};
    const item = {
      id: nextId(state),
      cidr: String(b.cidr || '').trim(),
      name: String(b.name || '').trim(),
      site_id: b.site_id ? Number(b.site_id) : null,
      vlan: b.vlan ? Number(b.vlan) : null,
      critical: Boolean(b.critical),
    };
    state.knownNetworks.push(item);
    res.status(201).json(item);
  });
  router.put('/sflow/networks/:id', requireAdmin, (req, res) => {
    const item = state.knownNetworks.find((n) => n.id === Number(req.params.id));
    if (!item) return res.status(404).json({ detail: 'Rede não encontrada.' });
    Object.assign(item, {
      cidr: String(req.body?.cidr || item.cidr).trim(),
      name: String(req.body?.name || item.name).trim(),
      site_id: req.body?.site_id ? Number(req.body.site_id) : null,
      vlan: req.body?.vlan ? Number(req.body.vlan) : null,
      critical: Boolean(req.body?.critical),
    });
    res.json(item);
  });
  router.delete('/sflow/networks/:id', requireAdmin, (req, res) => {
    const idx = state.knownNetworks.findIndex((n) => n.id === Number(req.params.id));
    if (idx >= 0) state.knownNetworks.splice(idx, 1);
    res.status(204).end();
  });

  router.get('/sflow/apps', (_req, res) => res.json(state.appRules));
  router.post('/sflow/apps', requireAdmin, (req, res) => {
    const b = req.body || {};
    const item = {
      id: nextId(state),
      name: String(b.name || '').trim(),
      protocol: b.protocol ? Number(b.protocol) : null,
      port_from: Number(b.port_from),
      port_to: Number(b.port_to || b.port_from),
    };
    state.appRules.push(item);
    res.status(201).json(item);
  });
  router.put('/sflow/apps/:id', requireAdmin, (req, res) => {
    const item = state.appRules.find((a) => a.id === Number(req.params.id));
    if (!item) return res.status(404).json({ detail: 'Aplicação não encontrada.' });
    Object.assign(item, {
      name: String(req.body?.name || item.name).trim(),
      protocol: req.body?.protocol ? Number(req.body.protocol) : null,
      port_from: Number(req.body?.port_from ?? item.port_from),
      port_to: Number(req.body?.port_to ?? req.body?.port_from ?? item.port_to),
    });
    res.json(item);
  });
  router.delete('/sflow/apps/:id', requireAdmin, (req, res) => {
    const idx = state.appRules.findIndex((a) => a.id === Number(req.params.id));
    if (idx >= 0) state.appRules.splice(idx, 1);
    res.status(204).end();
  });

  router.get('/sflow/dns', (_req, res) => res.json(state.sflowDns));
  router.put('/sflow/dns', requireAdmin, (req, res) => {
    const b = req.body || {};
    state.sflowDns = {
      ...state.sflowDns,
      enabled: Boolean(b.enabled),
      servers: String(b.servers || ''),
      cache_hours: Number(b.cache_hours || 24),
      resolve_public: Boolean(b.resolve_public),
    };
    res.json(state.sflowDns);
  });

  // ---------- Firewalls ----------
  const firewallsPayload = () => ({
    server_clock_synced: true,
    firewalls: state.firewalls,
    settings: state.firewallSettings,
  });

  router.get('/firewalls', (_req, res) => res.json(firewallsPayload()));

  router.post('/firewalls', requireAdmin, (req, res) => {
    const b = req.body || {};
    const vendor = b.vendor || 'fortigate';
    state.firewalls.push({
      id: nextId(state),
      name: String(b.name || '').trim(),
      source_ip: String(b.source_ip || '').trim(),
      vendor,
      vendor_label: vendor === 'sonicwall' ? 'SonicWall' : 'FortiGate',
      timezone: b.timezone || 'America/Sao_Paulo',
      authorized: b.authorized ?? true,
      status: 'waiting',
      last_log_at: null,
      clock: 'unknown',
      clock_offset: 0,
    });
    res.status(201).json(firewallsPayload());
  });

  router.put('/firewalls/settings', requireAdmin, (req, res) => {
    Object.assign(state.firewallSettings, req.body || {});
    res.json(firewallsPayload());
  });

  router.put('/firewalls/:id', requireAdmin, (req, res) => {
    const fw = state.firewalls.find((f) => f.id === Number(req.params.id));
    if (!fw) return res.status(404).json({ detail: 'Firewall não encontrado.' });
    if (req.body?.name !== undefined) fw.name = String(req.body.name).trim();
    if (req.body?.timezone !== undefined) fw.timezone = String(req.body.timezone).trim();
    if (req.body?.authorized !== undefined) {
      fw.authorized = Boolean(req.body.authorized);
      fw.status = fw.authorized ? (fw.last_log_at ? 'ok' : 'waiting') : 'blocked';
    }
    res.json(firewallsPayload());
  });

  router.delete('/firewalls/:id', requireAdmin, (req, res) => {
    const idx = state.firewalls.findIndex((f) => f.id === Number(req.params.id));
    if (idx >= 0) state.firewalls.splice(idx, 1);
    res.json(firewallsPayload());
  });

  router.get('/firewalls/logs', (req, res) => {
    const ip = String(req.query.ip || '').trim();
    const action = String(req.query.action || '').trim();
    const rows = state.firewallLogs.filter((l) => {
      if (action && l.action !== action) return false;
      if (ip && ![l.src_ip, l.dst_ip, l.nat_src_ip, l.nat_dst_ip].some((v) => v && v.includes(ip))) return false;
      return true;
    });
    res.json(rows);
  });

  // ---------- Notifications ----------
  router.get('/notifications/channels', requireAdmin, (_req, res) => res.json(state.notificationChannels));
  router.post('/notifications/channels', requireAdmin, (req, res) => {
    const b = req.body || {};
    const target = b.kind === 'email' ? (Array.isArray(b.to) ? b.to.join(', ') : String(b.to || '')) : String(b.url || 'https://webhook.local');
    const ch = {
      id: nextId(state),
      name: String(b.name || '').trim(),
      kind: b.kind || 'email',
      target,
      enabled: b.enabled ?? true,
      group: b.group || 'all',
      min_severity: b.min_severity || 'warning',
      include_details: Boolean(b.include_details),
      send_closed: b.send_closed ?? true,
      send_report: Boolean(b.send_report),
      last_sent_at: null,
      last_error: null,
    };
    state.notificationChannels.push(ch);
    res.status(201).json(ch);
  });
  router.put('/notifications/channels/:id', requireAdmin, (req, res) => {
    const ch = state.notificationChannels.find((c) => c.id === Number(req.params.id));
    if (!ch) return res.status(404).json({ detail: 'Canal não encontrado.' });
    const b = req.body || {};
    ch.name = String(b.name || ch.name).trim();
    ch.kind = b.kind || ch.kind;
    if (b.kind === 'email' && b.to) ch.target = Array.isArray(b.to) ? b.to.join(', ') : String(b.to);
    else if (b.url) ch.target = String(b.url);
    ch.enabled = b.enabled ?? ch.enabled;
    ch.group = b.group || ch.group;
    ch.min_severity = b.min_severity || ch.min_severity;
    ch.include_details = Boolean(b.include_details);
    ch.send_closed = b.send_closed ?? ch.send_closed;
    ch.send_report = Boolean(b.send_report);
    res.json(ch);
  });
  router.delete('/notifications/channels/:id', requireAdmin, (req, res) => {
    const idx = state.notificationChannels.findIndex((c) => c.id === Number(req.params.id));
    if (idx >= 0) state.notificationChannels.splice(idx, 1);
    res.status(204).end();
  });
  router.post('/notifications/channels/:id/test', requireAdmin, (req, res) => {
    const ch = state.notificationChannels.find((c) => c.id === Number(req.params.id));
    if (!ch) return res.status(404).json({ detail: 'Canal não encontrado.' });
    ch.last_sent_at = utcIso();
    ch.last_error = null;
    res.json({ ok: true });
  });

  router.get('/notifications/silences', requireAdmin, (_req, res) => res.json(state.notificationSilences));
  router.post('/notifications/silences', requireAdmin, (req, res) => {
    const b = req.body || {};
    const sw = b.switch_id ? state.switches.find((s) => s.id === Number(b.switch_id)) : null;
    state.notificationSilences.push({
      id: nextId(state),
      reason: String(b.reason || '').trim(),
      kind: b.kind || null,
      subject: b.subject ? String(b.subject).trim() : null,
      switch_id: sw?.id ?? null,
      switch_name: sw?.name ?? null,
      until: utcIso(new Date(Date.now() + Number(b.hours || 4) * 3600000)),
      created_by: req.user.username,
    });
    res.json(state.notificationSilences);
  });
  router.delete('/notifications/silences/:id', requireAdmin, (req, res) => {
    const idx = state.notificationSilences.findIndex((s) => s.id === Number(req.params.id));
    if (idx >= 0) state.notificationSilences.splice(idx, 1);
    res.status(204).end();
  });

  router.get('/notifications/kinds', requireAdmin, (_req, res) => {
    res.json([
      { value: 'traffic', label: 'Tráfego anormal' },
      ...state.securityRules.map((r) => ({ value: r.kind, label: r.title })),
    ]);
  });

  router.get('/notifications/settings', requireAdmin, (_req, res) => res.json(state.notificationSettings));
  router.put('/notifications/settings', requireAdmin, (req, res) => {
    const { smtp_password, ...rest } = req.body || {};
    Object.assign(state.notificationSettings, rest);
    if (smtp_password) state.notificationSettings.has_password = true;
    res.json(state.notificationSettings);
  });

  // ---------- Automation ----------
  router.get('/automation', (_req, res) => res.json(state.automation));
  router.put('/automation', requireAdmin, (req, res) => {
    Object.assign(state.automation, req.body || {});
    state.automation.next_collect_at = state.automation.collect_enabled
      ? utcIso(new Date(Date.now() + state.automation.collect_interval_minutes * 60000))
      : null;
    res.json(state.automation);
  });
  router.post('/automation/collect-now', requireAdmin, (_req, res) => {
    state.automation.last_collect_at = utcIso();
    state.automation.last_collect_ok = state.switches.filter((s) => s.status === 'online').length;
    state.automation.last_collect_failed = 0;
    state.automation.last_collect_skipped = state.switches.filter((s) => s.status !== 'online').length;
    state.automation.collect_pending = false;
    state.automation.progress = null;
    for (const sw of state.switches) {
      if (sw.status === 'online') sw.last_collected_at = utcIso();
    }
    addAppLog(state, 'info', 'scheduled_collection', `Coleta manual de todos os switches concluída (${state.automation.last_collect_ok} atualizados).`);
    res.json(state.automation);
  });

  // ---------- App Logs ----------
  router.get('/logs', (req, res) => {
    const level = String(req.query.level || '').trim();
    const rows = state.appLogs.filter((l) => !level || l.level === level);
    res.json(rows);
  });

  // ---------- Users ----------
  router.get('/users', requireAdmin, (_req, res) => res.json(state.users.map(publicUser)));
  router.post('/users', requireAdmin, (req, res) => {
    const username = String(req.body?.username || '').trim();
    const password = String(req.body?.password || '');
    const role = req.body?.role === 'admin' ? 'admin' : 'analyst';
    if (!username || password.length < 8) {
      return res.status(400).json({ detail: 'Informe um usuário e senha com pelo menos 8 caracteres.' });
    }
    if (state.users.some((u) => u.username.toLowerCase() === username.toLowerCase())) {
      return res.status(400).json({ detail: 'Já existe um usuário com este nome.' });
    }
    const user = {
      id: nextId(state),
      username,
      password_hash: hashPassword(password),
      role,
      created_at: utcIso(),
    };
    state.users.push(user);
    res.status(201).json(publicUser(user));
  });
  router.delete('/users/:id', requireAdmin, (req, res) => {
    const id = Number(req.params.id);
    if (id === req.user.id) return res.status(400).json({ detail: 'Não é possível remover o próprio usuário.' });
    const idx = state.users.findIndex((u) => u.id === id);
    if (idx < 0) return res.status(404).json({ detail: 'Usuário não encontrado.' });
    state.users.splice(idx, 1);
    res.status(204).end();
  });
  router.put('/users/:id/password', requireAdmin, (req, res) => {
    const user = state.users.find((u) => u.id === Number(req.params.id));
    if (!user) return res.status(404).json({ detail: 'Usuário não encontrado.' });
    const password = String(req.body?.password || '');
    if (password.length < 8) return res.status(400).json({ detail: 'A senha precisa ter pelo menos 8 caracteres.' });
    user.password_hash = hashPassword(password);
    res.json({ ok: true });
  });

  // ---------- AI Assistant Settings & Endpoints ----------
  router.get('/ai/status', (req, res) => {
    const activeProvider = state.aiSettings.providers.find((p) => p.kind === state.aiSettings.provider);
    const allowed = req.user.role === 'admin' || state.aiSettings.analysts_can_ask;
    res.json({
      ready: Boolean(state.aiSettings.enabled && activeProvider?.has_key),
      allowed,
      model: activeProvider?.model || null,
      used_today: state.aiQuestions.length,
      daily_limit: state.aiSettings.daily_limit,
    });
  });

  router.get('/ai/questions', (req, res) => {
    res.json(state.aiQuestions.filter((q) => q.user_id === req.user.id));
  });

  router.delete('/ai/questions', (req, res) => {
    state.aiQuestions = state.aiQuestions.filter((q) => q.user_id !== req.user.id);
    res.status(204).end();
  });

  router.post('/ai/preview', (req, res) => {
    let text = String(req.body?.question || '');
    state.switches.forEach((sw, i) => {
      text = text.replaceAll(sw.name, `SWITCH_${i + 1}`).replaceAll(sw.ip_address, `IP_${i + 1}`);
    });
    res.json({ text });
  });

  router.post('/ai/ask', (req, res) => {
    const activeProvider = state.aiSettings.providers.find((p) => p.kind === state.aiSettings.provider);
    if (!state.aiSettings.enabled || !activeProvider?.has_key) {
      return res.status(400).json({ detail: 'Configure uma chave de API e ative as perguntas primeiro.' });
    }
    const question = String(req.body?.question || '').trim();
    const record = {
      id: nextId(state),
      user_id: req.user.id,
      conversation: req.body?.conversation || crypto.randomUUID(),
      question,
      status: 'ok',
      answer:
        'Com base nos dados atuais do ambiente:\n- **SW-HOSP-ACC-02** concentra os principais alertas de Spanning-Tree (18 mudanças/hora) e possui a porta **Gi1/0/20** em estado err-disabled.\n- **SW-HOSP-ACC-01** apresenta saturação de 91% no uplink devido a tráfego SMB/PACS e oscilação na porta **Gi1/0/8**.\n- A rota para **Filial Norte (VPN)** registra perda de 6,8%.',
      queries: ['Saúde geral (24h)', 'Alertas abertos', 'Diagnóstico STP e Ping'],
      provider: activeProvider.label,
      model: activeProvider.model,
      input_tokens: 420,
      output_tokens: 185,
      created_at: utcIso(),
      sent: [{ title: 'Pergunta mascarada', text: question }],
    };
    state.aiQuestions.unshift(record);
    res.json(record);
  });

  router.get('/ai/settings', requireAdmin, (_req, res) => res.json(state.aiSettings));
  router.put('/ai/settings', requireAdmin, (req, res) => {
    const { providers: _ignore, ...rest } = req.body || {};
    Object.assign(state.aiSettings, rest);
    res.json(state.aiSettings);
  });
  router.put('/ai/providers/:kind', requireAdmin, (req, res) => {
    const p = state.aiSettings.providers.find((x) => x.kind === req.params.kind);
    if (!p) return res.status(404).json({ detail: 'Serviço não encontrado.' });
    if (req.body?.model) p.model = String(req.body.model).trim();
    if (req.body?.api_key) p.has_key = true;
    res.json(state.aiSettings);
  });
  router.delete('/ai/providers/:kind', requireAdmin, (req, res) => {
    const p = state.aiSettings.providers.find((x) => x.kind === req.params.kind);
    if (!p) return res.status(404).json({ detail: 'Serviço não encontrado.' });
    p.has_key = false;
    if (state.aiSettings.provider === p.kind) state.aiSettings.enabled = false;
    res.json(state.aiSettings);
  });
  router.post('/ai/providers/:kind/test', requireAdmin, (req, res) => {
    const p = state.aiSettings.providers.find((x) => x.kind === req.params.kind);
    if (!p || !p.has_key) return res.status(400).json({ detail: 'Chave não configurada.' });
    res.json({ ok: true });
  });

  // Catch-all for unknown /api routes
  router.use((_req, res) => {
    res.status(404).json({ detail: 'Recurso não encontrado.' });
  });

  return router;
}
