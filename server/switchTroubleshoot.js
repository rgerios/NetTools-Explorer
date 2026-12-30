import { lookupOui, utcIso } from './demoData.js';

const VENDOR_LABELS = {
  cisco_ios: 'Cisco IOS / IOS-XE',
  cisco_nxos: 'Cisco NX-OS',
  dell_os6: 'Dell OS6 (N-Series)',
  dell_os10: 'Dell OS10 (PowerSwitch)',
  extreme_exos: 'ExtremeXOS',
  juniper_junos: 'Juniper Junos',
};

export function vendorLabel(vendor) {
  return VENDOR_LABELS[vendor] || vendor || 'Switch CLI';
}

export function buildVendorCli(vendor, port, switchName) {
  const p = port.name;
  const v = vendor || 'cisco_ios';
  const blocks = [];

  const isExtreme = v === 'extreme_exos';
  const isJuniper = v === 'juniper_junos';
  const isDellOs6 = v === 'dell_os6';
  const isDellOs10 = v === 'dell_os10';
  const isNxos = v === 'cisco_nxos';

  const exPort = p.replace(/^[^\d]*/, '').replace(/\//g, ':') || '1:1';

  // 1. Err-disabled recovery (highest priority when port is err-disabled)
  if (port.status === 'err-disabled') {
    let commands;
    if (isExtreme) {
      commands = [
        `show ports ${exPort} information detail`,
        `enable ports ${exPort}`,
        `show log messages | include ${exPort}`,
      ];
    } else if (isJuniper) {
      commands = [
        `show ethernet-switching interfaces ${p} detail`,
        `clear ethernet-switching recovery-timeout interface ${p}`,
      ];
    } else if (isDellOs6) {
      commands = [
        `show interfaces status err-disabled`,
        `configure`,
        `interface ${p}`,
        ` shutdown`,
        ` no shutdown`,
        `end`,
      ];
    } else {
      commands = [
        `show interfaces ${p} status err-disabled`,
        `configure terminal`,
        `interface ${p}`,
        ` shutdown`,
        ` no shutdown`,
        `end`,
      ];
    }
    blocks.push({
      id: 'recover_errdisable',
      title: 'Recuperar porta em err-disabled',
      severity: 'critical',
      why: `A porta ${p} foi bloqueada (${port.err_disable_reason || 'proteção L2'}). Confira se o loop físico foi removido antes de reabilitar.`,
      commands: commands.join('\n'),
    });
  }

  // 2. Half-duplex / cable negotiation fix
  if (port.duplex === 'a-half' || port.duplex === 'half') {
    let commands;
    if (isExtreme) {
      commands = [
        `configure ports ${exPort} auto on`,
        `show ports ${exPort} configuration`,
      ];
    } else if (isJuniper) {
      commands = [
        `configure`,
        `delete interfaces ${p} link-mode`,
        `set interfaces ${p} ether-options auto-negotiation`,
        `commit`,
      ];
    } else {
      commands = [
        `configure terminal`,
        `interface ${p}`,
        ` speed auto`,
        ` duplex auto`,
        `end`,
        `show interfaces ${p} status`,
      ];
    }
    blocks.push({
      id: 'fix_duplex',
      title: 'Corrigir negociação Half-Duplex',
      severity: 'warning',
      why: 'Força auto-negociação Gigabit Full-Duplex após revisar o cabeamento.',
      commands: commands.join('\n'),
    });
  }

  // 3. PortFast + BPDU Guard on access ports
  if (!port.is_uplink) {
    let commands;
    if (isExtreme) {
      commands = [
        `configure stpd s0 ports link-type edge ${exPort}`,
        `configure stpd s0 ports edge-safeguard enable ${exPort} recovery-timeout 300`,
      ];
    } else if (isJuniper) {
      commands = [
        `configure`,
        `set protocols rstp interface ${p} edge`,
        `set protocols layer2-control bpdu-block interface ${p}`,
        `commit`,
      ];
    } else if (isDellOs6) {
      commands = [
        `configure`,
        `interface ${p}`,
        ` spanning-tree portfast`,
        ` spanning-tree bpduguard`,
        `end`,
      ];
    } else if (isDellOs10) {
      commands = [
        `configure terminal`,
        `interface ${p}`,
        ` spanning-tree port type edge`,
        ` spanning-tree bpduguard enable`,
        `end`,
      ];
    } else if (isNxos) {
      commands = [
        `configure terminal`,
        `interface ${p}`,
        ` spanning-tree port type edge`,
        ` spanning-tree bpduguard enable`,
        `end`,
      ];
    } else {
      commands = [
        `configure terminal`,
        `interface ${p}`,
        ` spanning-tree portfast`,
        ` spanning-tree bpduguard enable`,
        ` storm-control broadcast level 5.00`,
        `end`,
      ];
    }
    blocks.push({
      id: 'harden_access',
      title: 'Ativar PortFast + BPDU Guard (proteção contra loop)',
      severity: 'info',
      why: `Boas práticas de borda para ${vendorLabel(v)} em ${switchName}.`,
      commands: commands.join('\n'),
    });
  }

  // 4. PoE Cycle
  if (port.poe?.supported) {
    let commands;
    if (isExtreme) {
      commands = [
        `disable inline-power ports ${exPort}`,
        `! aguarde 5 segundos`,
        `enable inline-power ports ${exPort}`,
        `show inline-power info ports ${exPort}`,
      ];
    } else if (isJuniper) {
      commands = [
        `configure`,
        `set poe interface ${p} disable`,
        `commit`,
        `delete poe interface ${p} disable`,
        `commit`,
      ];
    } else if (isDellOs6) {
      commands = [
        `configure`,
        `interface ${p}`,
        ` power inline never`,
        ` ! aguarde 5 segundos`,
        ` power inline auto`,
        `end`,
      ];
    } else {
      commands = [
        `configure terminal`,
        `interface ${p}`,
        ` power inline never`,
        ` ! aguarde 5 segundos`,
        ` power inline auto`,
        `end`,
        `show power inline ${p}`,
      ];
    }
    blocks.push({
      id: 'poe_cycle',
      title: 'Reiniciar alimentação PoE (ciclo de energia)',
      severity: 'info',
      why: 'Útil para destravar Access Points, câmeras ou telefones IP sem ir ao rack.',
      commands: commands.join('\n'),
    });
  }

  // 5. Bounce port & Clear counters
  let bounceCmds;
  let clearCmds;
  if (isExtreme) {
    bounceCmds = [`disable ports ${exPort}`, `enable ports ${exPort}`];
    clearCmds = [`clear counters ports ${exPort}`];
  } else if (isJuniper) {
    bounceCmds = [`configure`, `set interfaces ${p} disable`, `commit`, `delete interfaces ${p} disable`, `commit`];
    clearCmds = [`clear interfaces statistics ${p}`];
  } else {
    bounceCmds = [`configure terminal`, `interface ${p}`, ` shutdown`, ` no shutdown`, `end`];
    clearCmds = [`clear counters ${p}`];
  }

  blocks.push({
    id: 'bounce_port',
    title: 'Reiniciar interface (shut / no shut)',
    severity: 'info',
    why: 'Força renegociação do link físico e reinicializa a máquina de estado da porta.',
    commands: bounceCmds.join('\n'),
  });

  blocks.push({
    id: 'clear_counters',
    title: 'Zerar contadores da porta',
    severity: 'info',
    why: 'Permite verificar se erros CRC ou descartes continuam incrementando após a intervenção.',
    commands: clearCmds.join('\n'),
  });

  if (port.sfp?.present) {
    const ddmCmd = isExtreme
      ? `show ports ${exPort} transceiver information detail`
      : isJuniper
      ? `show interfaces diagnostics optics ${p}`
      : isDellOs6 || isDellOs10
      ? `show interfaces transceiver properties ${p}`
      : `show interfaces ${p} transceiver detail`;
    blocks.push({
      id: 'check_sfp',
      title: 'Inspecionar diagnóstico óptico (SFP / DDM)',
      severity: port.sfp.status === 'warn' ? 'warning' : 'info',
      why: 'Confere potência TX/RX em dBm, temperatura e tensão do transceiver óptico.',
      commands: ddmCmd,
    });
  }

  return {
    vendor: v,
    vendor_label: vendorLabel(v),
    switch_name: switchName,
    port_name: p,
    blocks,
  };
}

export function buildFindingCli(vendor, findingType, portName = 'Gi1/0/1', extra = {}) {
  const v = vendor || 'cisco_ios';
  const isExtreme = v === 'extreme_exos';
  const isDell = v === 'dell_os6' || v === 'dell_os10';
  const exPort = portName.replace(/^[^\d]*/, '').replace(/\//g, ':') || '1:5';

  if (findingType === 'err_disabled') {
    return {
      vendor_label: vendorLabel(v),
      commands: `show interfaces ${portName} status err-disabled\nconfigure terminal\ninterface ${portName}\n shutdown\n no shutdown\nend`,
    };
  }
  if (findingType === 'stp_guard') {
    return {
      vendor_label: vendorLabel(v),
      commands: `configure terminal\ninterface range Gi1/0/3 - 22\n spanning-tree portfast\n spanning-tree bpduguard enable\n storm-control broadcast level 5.00\nend\nwrite memory`,
    };
  }
  if (findingType === 'half_duplex') {
    return {
      vendor_label: vendorLabel(v),
      commands: isExtreme
        ? `configure ports ${exPort} auto on\nshow ports ${exPort} configuration`
        : `configure terminal\ninterface ${portName}\n speed auto\n duplex auto\nend`,
    };
  }
  if (findingType === 'native_vlan') {
    return {
      vendor_label: vendorLabel(v),
      commands: `configure terminal\ninterface ${portName}\n switchport trunk native vlan ${extra.targetVlan || 99}\nend\nwrite memory`,
    };
  }
  if (findingType === 'sfp_attenuation') {
    return {
      vendor_label: vendorLabel(v),
      commands: isDell
        ? `show interfaces transceiver properties ${portName}\nshow interfaces counters ${portName}`
        : `show interfaces ${portName} transceiver detail\nshow interfaces ${portName} counters errors`,
    };
  }
  if (findingType === 'lacp_degraded') {
    return {
      vendor_label: vendorLabel(v),
      commands: isDell
        ? `show interfaces port-channel ${extra.lag || '2'}\nshow lacp neighbor`
        : `show etherchannel summary\nshow lacp neighbor detail`,
    };
  }
  return null;
}

export function runCableTdr(sw, port) {
  if (port.sfp?.present || port.name.startsWith('Te')) {
    return {
      supported: false,
      tested_at: utcIso(),
      port_name: port.name,
      switch_name: sw.name,
      summary: 'Teste TDR se aplica apenas a interfaces metálicas (RJ-45 / cobre). Esta interface usa transceiver óptico (SFP).',
      verdict: 'unsupported',
      pairs: [],
    };
  }

  const isHalfDuplex = port.duplex === 'a-half' || port.duplex === 'half';
  const isFlapping = sw.name === 'SW-HOSP-ACC-01' && port.name === 'Gi1/0/8';
  const isErrDisabled = port.status === 'err-disabled';
  const isDown = port.status === 'down';

  let pairs;
  let verdict = 'ok';
  let summary = 'Todos os 4 pares estão íntegros e terminados corretamente (Gigabit 1000BASE-T).';

  if (isHalfDuplex) {
    verdict = 'fault';
    summary = 'Par C aberto a ~34 m e impedância fora do padrão no Par D. Explica a queda de negociação para 100M Half-Duplex e erros CRC.';
    pairs = [
      { pair: 'Pair A (1-2)', status: 'Normal', length_m: '38 ± 2 m', detail: 'Terminado' },
      { pair: 'Pair B (3-6)', status: 'Normal', length_m: '38 ± 2 m', detail: 'Terminado' },
      { pair: 'Pair C (4-5)', status: 'Open', length_m: '34 ± 2 m', detail: 'Rompimento / conector mal crimpado' },
      { pair: 'Pair D (7-8)', status: 'Impedance', length_m: '34 ± 2 m', detail: 'Alta atenuação / interferência' },
    ];
  } else if (isFlapping) {
    verdict = 'warn';
    summary = 'Anomalia de impedância intermitente no Par B a ~19 m (provável patch cord danificado ou keystone oxidado).';
    pairs = [
      { pair: 'Pair A (1-2)', status: 'Normal', length_m: '21 ± 2 m', detail: 'Terminado' },
      { pair: 'Pair B (3-6)', status: 'Impedance', length_m: '19 ± 2 m', detail: 'Mau contato próximo à tomada' },
      { pair: 'Pair C (4-5)', status: 'Normal', length_m: '21 ± 2 m', detail: 'Terminado' },
      { pair: 'Pair D (7-8)', status: 'Normal', length_m: '21 ± 2 m', detail: 'Terminado' },
    ];
  } else if (isErrDisabled) {
    verdict = 'warn';
    summary = 'Cabo fisicamente íntegro (~14 m), porém a porta está em err-disabled por BPDU Guard (equipamento em loop na ponta).';
    pairs = [
      { pair: 'Pair A (1-2)', status: 'Normal', length_m: '14 ± 2 m', detail: 'Link bloqueado por L2' },
      { pair: 'Pair B (3-6)', status: 'Normal', length_m: '14 ± 2 m', detail: 'Link bloqueado por L2' },
      { pair: 'Pair C (4-5)', status: 'Normal', length_m: '14 ± 2 m', detail: 'Link bloqueado por L2' },
      { pair: 'Pair D (7-8)', status: 'Normal', length_m: '14 ± 2 m', detail: 'Link bloqueado por L2' },
    ];
  } else if (isDown) {
    verdict = 'open';
    summary = 'Cabo desconectado ou sem terminação ativa na outra ponta (circuito aberto próximo ao patch panel).';
    pairs = [
      { pair: 'Pair A (1-2)', status: 'Open', length_m: '2 ± 2 m', detail: 'Sem terminação' },
      { pair: 'Pair B (3-6)', status: 'Open', length_m: '2 ± 2 m', detail: 'Sem terminação' },
      { pair: 'Pair C (4-5)', status: 'Open', length_m: '2 ± 2 m', detail: 'Sem terminação' },
      { pair: 'Pair D (7-8)', status: 'Open', length_m: '2 ± 2 m', detail: 'Sem terminação' },
    ];
  } else {
    const baseLen = 12 + ((port.id * 7) % 45);
    pairs = [
      { pair: 'Pair A (1-2)', status: 'Normal', length_m: `${baseLen} ± 2 m`, detail: 'Terminado' },
      { pair: 'Pair B (3-6)', status: 'Normal', length_m: `${baseLen} ± 2 m`, detail: 'Terminado' },
      { pair: 'Pair C (4-5)', status: 'Normal', length_m: `${baseLen + 1} ± 2 m`, detail: 'Terminado' },
      { pair: 'Pair D (7-8)', status: 'Normal', length_m: `${baseLen} ± 2 m`, detail: 'Terminado' },
    ];
  }

  return {
    supported: true,
    tested_at: utcIso(),
    port_name: port.name,
    switch_name: sw.name,
    verdict,
    summary,
    pairs,
  };
}

export function samplePortCounters(sw, port) {
  if (!port.counters) {
    port.counters = {
      in_packets: 120000,
      out_packets: 98000,
      in_bytes: 132000000,
      out_bytes: 94000000,
      crc_errors: 0,
      input_errors: 0,
      output_drops: 0,
      collisions: 0,
      rate_in_bps: port.status === 'up' ? 1400000 : 0,
      rate_out_bps: port.status === 'up' ? 890000 : 0,
    };
  }

  // Advance counters realistically each time a live sample is requested
  if (port.status === 'up') {
    const isUplink = port.is_uplink;
    const pktIn = isUplink ? 14500 + Math.floor(Math.random() * 6200) : 420 + Math.floor(Math.random() * 580);
    const pktOut = isUplink ? 11200 + Math.floor(Math.random() * 4800) : 310 + Math.floor(Math.random() * 420);
    port.counters.in_packets += pktIn;
    port.counters.out_packets += pktOut;
    port.counters.in_bytes += pktIn * 820;
    port.counters.out_bytes += pktOut * 740;
    port.counters.rate_in_bps = Math.round(pktIn * 820 * 0.8);
    port.counters.rate_out_bps = Math.round(pktOut * 740 * 0.8);

    const faulty = (sw.name === 'SW-ADM-ACC-01' && port.name === 'Gi1/0/5') || (sw.name === 'SW-HOSP-ACC-01' && port.name === 'Gi1/0/8');
    if (faulty) {
      const crcInc = sw.name === 'SW-ADM-ACC-01' ? 4 + Math.floor(Math.random() * 6) : 2 + Math.floor(Math.random() * 4);
      port.counters.crc_errors += crcInc;
      port.counters.input_errors += crcInc + Math.floor(Math.random() * 3);
      if (sw.name === 'SW-ADM-ACC-01') port.counters.collisions += 3 + Math.floor(Math.random() * 5);
    }
    if (sw.name === 'SW-HOSP-ACC-01' && port.is_uplink) {
      port.counters.output_drops += 12 + Math.floor(Math.random() * 18);
    }
  }

  return {
    sampled_at: new Date().toISOString(),
    port_id: port.id,
    port_name: port.name,
    switch_name: sw.name,
    status: port.status,
    ...port.counters,
  };
}

function parseVlanList(str) {
  const out = new Set();
  for (const part of String(str || '').split(',').map((s) => s.trim()).filter(Boolean)) {
    const range = /^(\d+)-(\d+)$/.exec(part);
    if (range) {
      for (let v = Number(range[1]); v <= Math.min(Number(range[2]), Number(range[1]) + 200); v++) out.add(v);
    } else if (/^\d+$/.test(part)) {
      out.add(Number(part));
    }
  }
  return out;
}

export function buildVlanExplorer(switches) {
  const swByName = new Map(switches.map((s) => [s.name, s]));
  const vlanMap = new Map();

  for (const sw of switches) {
    for (const v of sw.vlans || []) {
      if (!vlanMap.has(v.vlan_id)) {
        vlanMap.set(v.vlan_id, {
          vlan_id: v.vlan_id,
          names: new Set(),
          switches: [],
          access_ports: 0,
          trunk_ports: 0,
          mac_count: 0,
          warnings: [],
        });
      }
      const entry = vlanMap.get(v.vlan_id);
      entry.names.add(v.name);
      const accessPorts = sw.ports.filter((p) => p.port_type === 'access' && p.native_vlan === v.vlan_id);
      const trunkPorts = sw.ports.filter(
        (p) => p.port_type === 'trunk' && (p.native_vlan === v.vlan_id || parseVlanList(p.allowed_vlans).has(v.vlan_id))
      );
      const macs = sw.mac_entries.filter((m) => m.vlan_id === v.vlan_id && !m.is_uplink).length;
      entry.access_ports += accessPorts.length;
      entry.trunk_ports += trunkPorts.length;
      entry.mac_count += macs;
      entry.switches.push({
        switch_id: sw.id,
        switch_name: sw.name,
        site_name: sw.site_name,
        vlan_name: v.name,
        access_ports: accessPorts.length,
        trunk_ports: trunkPorts.length,
        mac_count: macs,
      });
    }
  }

  // Detect name divergence and missing VLAN on intermediate uplink path
  const vlans = [...vlanMap.values()]
    .map((entry) => {
      const names = [...entry.names];
      const warnings = [];
      if (names.length > 1) {
        warnings.push({
          severity: 'info',
          text: `Nomes divergentes entre switches: ${names.join(' vs ')}.`,
        });
      }

      const presentIds = new Set(entry.switches.map((s) => s.switch_id));
      for (const swEntry of entry.switches) {
        const sw = switches.find((s) => s.id === swEntry.switch_id);
        if (!sw?.uplink_to) continue;
        const parent = swByName.get(sw.uplink_to);
        if (!parent) continue;
        const parentHasVlan = presentIds.has(parent.id);
        const parentTrunk = parent.ports.find((p) => p.is_uplink && p.uplink_remote_device === sw.name);
        const allowedOnParent = parentTrunk ? parseVlanList(parentTrunk.allowed_vlans).has(entry.vlan_id) : parentHasVlan;

        if (!parentHasVlan || !allowedOnParent) {
          warnings.push({
            severity: 'critical',
            switch_id: parent.id,
            switch_name: parent.name,
            text: `VLAN ${entry.vlan_id} existe em ${sw.name}, mas está ausente ou bloqueada no trunk do switch upstream ${parent.name}${parentTrunk ? ` (${parentTrunk.name})` : ''}.`,
          });
        }
      }

      return {
        vlan_id: entry.vlan_id,
        primary_name: names[0] || `VLAN ${entry.vlan_id}`,
        names,
        switch_count: entry.switches.length,
        total_switches: switches.length,
        access_ports: entry.access_ports,
        trunk_ports: entry.trunk_ports,
        mac_count: entry.mac_count,
        warnings,
        switches: entry.switches,
      };
    })
    .sort((a, b) => a.vlan_id - b.vlan_id);

  return {
    total_vlans: vlans.length,
    total_switches: switches.length,
    with_warnings: vlans.filter((v) => v.warnings.length > 0).length,
    vlans,
  };
}

function resolveEndpoint(switches, query) {
  const raw = String(query || '').trim();
  const q = raw.toLowerCase();
  const cleanMac = q.replace(/[:.\-]/g, '');
  if (!q) return null;

  // 1. Prefer edge MAC/IP/hostname match
  for (const sw of switches) {
    for (const m of sw.mac_entries) {
      if (m.is_uplink) continue;
      const mClean = m.mac_address.toLowerCase().replace(/[:.\-]/g, '');
      if (
        (m.ip_address && m.ip_address.toLowerCase() === q) ||
        (m.hostname && m.hostname.toLowerCase() === q) ||
        mClean === cleanMac ||
        (q.length >= 4 && ((m.ip_address && m.ip_address.toLowerCase().includes(q)) || (m.hostname && m.hostname.toLowerCase().includes(q)) || mClean.includes(cleanMac)))
      ) {
        const port = sw.ports.find((p) => p.id === m.port_id || p.name === m.port_name);
        return {
          kind: 'host',
          label: m.hostname || m.ip_address || m.mac_address,
          ip: m.ip_address,
          mac: m.mac_address,
          vendor_oui: m.vendor_oui || lookupOui(m.mac_address),
          vlan_id: m.vlan_id,
          switch: sw,
          port,
        };
      }
    }
  }

  // 2. Match switch name or switch IP
  const swMatch = switches.find((s) => s.name.toLowerCase() === q || s.ip_address === raw || s.name.toLowerCase().includes(q));
  if (swMatch) {
    return {
      kind: 'switch',
      label: swMatch.name,
      ip: swMatch.ip_address,
      mac: null,
      vendor_oui: vendorLabel(swMatch.vendor),
      vlan_id: 99,
      switch: swMatch,
      port: null,
    };
  }

  return null;
}

export function computePathTrace(switches, fromQuery, toQuery) {
  const src = resolveEndpoint(switches, fromQuery);
  const dst = resolveEndpoint(switches, toQuery);
  if (!src) return { error: `Origem "${fromQuery}" não encontrada na tabela ARP/MAC ou nos switches.` };
  if (!dst) return { error: `Destino "${toQuery}" não encontrado na tabela ARP/MAC ou nos switches.` };

  // Build adjacency graph between switches
  const byName = new Map(switches.map((s) => [s.name, s]));
  const adj = new Map(switches.map((s) => [s.id, []]));

  for (const sw of switches) {
    for (const p of sw.ports) {
      if (p.is_uplink && p.uplink_remote_device && byName.has(p.uplink_remote_device)) {
        const peer = byName.get(p.uplink_remote_device);
        const peerPort = peer.ports.find((pp) => pp.name === p.uplink_remote_port) || peer.ports.find((pp) => pp.uplink_remote_device === sw.name);
        adj.get(sw.id).push({ peerId: peer.id, localPort: p, remotePort: peerPort });
      }
    }
  }

  // BFS from src.switch.id to dst.switch.id
  const queue = [[src.switch.id]];
  const visited = new Set([src.switch.id]);
  let pathIds = null;

  while (queue.length) {
    const path = queue.shift();
    const cur = path[path.length - 1];
    if (cur === dst.switch.id) {
      pathIds = path;
      break;
    }
    for (const edge of adj.get(cur) || []) {
      if (!visited.has(edge.peerId)) {
        visited.add(edge.peerId);
        queue.push([...path, edge.peerId]);
      }
    }
  }

  if (!pathIds) {
    return { error: `Não há caminho físico conectado entre ${src.switch.name} e ${dst.switch.name} na topologia atual.` };
  }

  const swById = new Map(switches.map((s) => [s.id, s]));
  const hops = [];
  const warnings = [];
  const checkVlan = src.vlan_id;

  for (let i = 0; i < pathIds.length; i++) {
    const sw = swById.get(pathIds[i]);
    const prevId = i > 0 ? pathIds[i - 1] : null;
    const nextId = i < pathIds.length - 1 ? pathIds[i + 1] : null;

    let ingressPort = i === 0 ? src.port : null;
    let egressPort = i === pathIds.length - 1 ? dst.port : null;

    if (prevId != null) {
      const edgeBack = (adj.get(sw.id) || []).find((e) => e.peerId === prevId);
      ingressPort = edgeBack?.localPort || null;
    }
    if (nextId != null) {
      const edgeFwd = (adj.get(sw.id) || []).find((e) => e.peerId === nextId);
      egressPort = edgeFwd?.localPort || null;
    }

    // Check VLAN continuity on intermediate switches / trunks
    let vlanOk = true;
    if (checkVlan && src.vlan_id === dst.vlan_id) {
      const hasVlan = (sw.vlans || []).some((v) => v.vlan_id === checkVlan);
      const egressAllowed = !egressPort || !egressPort.allowed_vlans || parseVlanList(egressPort.allowed_vlans).has(checkVlan);
      if (!hasVlan || !egressAllowed) {
        vlanOk = false;
        warnings.push(`VLAN ${checkVlan} ausente ou não permitida no trunk de ${sw.name}${egressPort ? ` (${egressPort.name})` : ''}.`);
      }
    }

    if (egressPort?.sfp?.status === 'warn') {
      warnings.push(`Atenuação óptica (RX ${egressPort.sfp.rx_dbm} dBm) no enlace de saída ${sw.name} ${egressPort.name}.`);
    }
    if (ingressPort?.status === 'err-disabled' || egressPort?.status === 'err-disabled') {
      warnings.push(`Porta em err-disabled no salto ${sw.name}.`);
    }

    hops.push({
      step: i + 1,
      switch_id: sw.id,
      switch_name: sw.name,
      switch_ip: sw.ip_address,
      site_name: sw.site_name,
      vendor: vendorLabel(sw.vendor),
      ingress_port: ingressPort ? { id: ingressPort.id, name: ingressPort.name, status: ingressPort.status, speed: ingressPort.speed } : null,
      egress_port: egressPort ? { id: egressPort.id, name: egressPort.name, status: egressPort.status, speed: egressPort.speed, sfp_status: egressPort.sfp?.status || null } : null,
      vlan_ok: vlanOk,
    });
  }

  const routed = src.vlan_id && dst.vlan_id && src.vlan_id !== dst.vlan_id;
  return {
    source: {
      label: src.label,
      ip: src.ip,
      mac: src.mac,
      vendor_oui: src.vendor_oui,
      vlan_id: src.vlan_id,
      switch_id: src.switch.id,
      switch_name: src.switch.name,
      port_id: src.port?.id || null,
      port_name: src.port?.name || null,
    },
    destination: {
      label: dst.label,
      ip: dst.ip,
      mac: dst.mac,
      vendor_oui: dst.vendor_oui,
      vlan_id: dst.vlan_id,
      switch_id: dst.switch.id,
      switch_name: dst.switch.name,
      port_id: dst.port?.id || null,
      port_name: dst.port?.name || null,
    },
    routed,
    hops,
    warnings,
  };
}

export function runTraceroute(state, host, { maxHops = 15, count = 5, mode = 'mtr' } = {}) {
  const target = String(host || '').trim();
  const sent = Math.min(20, Math.max(1, Number(count) || 5));
  const mtrMode = mode === 'mtr';

  const makeHop = (hop, ip, name, asn, avg, lossPct = 0, jitter = 0.4) => {
    const best = Number(Math.max(0.2, avg - jitter * 1.1).toFixed(1));
    const worst = Number((avg + jitter * 2.1 + (lossPct > 2 ? 18.4 : 0)).toFixed(1));
    const last = Number(Math.max(best, avg + (Math.random() - 0.45) * jitter).toFixed(1));
    return {
      hop,
      ip,
      name,
      asn,
      sent,
      loss_pct: Number(lossPct.toFixed(1)),
      last_ms: lossPct >= 100 ? null : last,
      avg_ms: lossPct >= 100 ? null : Number(avg.toFixed(1)),
      best_ms: lossPct >= 100 ? null : best,
      worst_ms: lossPct >= 100 ? null : worst,
      jitter_ms: lossPct >= 100 ? null : Number(jitter.toFixed(1)),
    };
  };

  let hops = [];
  let diagnosis = 'Caminho estável sem gargalos críticos de perda ou latência.';

  if (target === '192.0.2.202' || /filial|vpn/i.test(target)) {
    hops = [
      makeHop(1, '10.0.0.1', 'fw-hosp-01.hospital.local', 'Interno (Gateway)', 0.6, 0, 0.2),
      makeHop(2, '192.0.2.1', 'sw-hosp-core-01.hospital.local', 'Interno (Core)', 1.1, 0, 0.2),
      makeHop(3, '172.16.254.1', 'vpn-gw-matriz.hospital.local', 'Túnel IPsec Matriz', 3.4, 0, 0.6),
      makeHop(4, '187.45.120.14', 'edge-sp-04.operadora.net.br', 'AS28573 (Operadora WAN)', 38.6, 6.8, 7.2),
      makeHop(5, '172.16.254.2', 'vpn-gw-filial-norte.local', 'Túnel IPsec Filial Norte', 42.9, 6.4, 6.5),
      makeHop(6, '192.0.2.202', 'filial-norte-gw.local', 'Filial Norte (VPN)', 44.1, 6.8, 6.4),
    ];
    diagnosis = 'A perda de 6,8% e o aumento de jitter começam no Salto 4 (AS28573 — Operadora WAN) e se propagam até o destino. A rede interna e o gateway IPsec local estão limpos.';
  } else if (target === '192.0.2.203' || /erp|10\.0\.0\.30/i.test(target)) {
    hops = [
      makeHop(1, '192.0.2.2', 'sw-hosp-dist-01.hospital.local', 'Interno (Distribuição)', 0.5, 0, 0.1),
      makeHop(2, '192.0.2.1', 'sw-hosp-core-01.hospital.local', 'Interno (Core)', 0.9, 0, 0.2),
      makeHop(3, '192.0.2.203', 'srv-erp-01.hospital.local', 'Interno (VLAN 30)', 1.3, 0, 0.2),
    ];
    diagnosis = 'Rota interna direta em 3 saltos com latência de 1,3 ms e 0% de perda.';
  } else if (state.switches.some((s) => s.ip_address === target || s.name.toLowerCase() === target.toLowerCase())) {
    const sw = state.switches.find((s) => s.ip_address === target || s.name.toLowerCase() === target.toLowerCase());
    hops = [
      makeHop(1, '192.0.2.1', 'sw-hosp-core-01.hospital.local', 'Interno (Core)', 0.8, 0, 0.2),
    ];
    if (sw.uplink_to && sw.uplink_to !== 'SW-HOSP-CORE-01') {
      const mid = state.switches.find((s) => s.name === sw.uplink_to);
      if (mid) hops.push(makeHop(2, mid.ip_address, `${mid.name.toLowerCase()}.hospital.local`, `Interno (${mid.site_name})`, mid.base_latency || 2.1, 0, 0.4));
    }
    if (sw.name !== 'SW-HOSP-CORE-01') {
      hops.push(makeHop(hops.length + 1, sw.ip_address, `${sw.name.toLowerCase()}.hospital.local`, `Interno (${sw.site_name})`, sw.base_latency || 3.4, sw.name === 'SW-CLIN-ACC-02' ? 0.6 : 0, 0.5));
    }
    diagnosis = `Switch ${sw.name} alcançável em ${hops.length} salto(s) internos.`;
  } else {
    hops = [
      makeHop(1, '10.0.0.1', 'fw-hosp-01.hospital.local', 'Interno (Gateway)', 0.7, 0, 0.2),
      makeHop(2, '203.0.113.1', 'gw-wan-fibra.operadora.net.br', 'AS26599 (Link Dedicado)', 4.2, 0, 0.6),
      makeHop(3, '200.160.0.18', 'ix-sp-core-02.ix.br', 'AS22548 (IX.br São Paulo)', 9.8, 0, 1.1),
      makeHop(4, '198.51.100.44', 'border-sa-east-1.transit.net', 'AS16509 (Trânsito)', 13.4, 0, 1.3),
      makeHop(5, target, target, 'Destino', 15.2, 0, 1.4),
    ];
    diagnosis = `Rota externa até ${target} concluída em ${hops.length} saltos com 0% de perda (latência média 15,2 ms).`;
  }

  hops = hops.slice(0, Math.max(1, Math.min(30, Number(maxHops) || 15)));
  const worstHop = [...hops].sort((a, b) => (b.loss_pct * 50 + (b.avg_ms || 0)) - (a.loss_pct * 50 + (a.avg_ms || 0)))[0];

  return {
    target,
    mode: mtrMode ? 'mtr' : 'traceroute',
    sent,
    executed_at: utcIso(),
    diagnosis,
    bottleneck_hop: worstHop?.loss_pct > 1 || (worstHop?.avg_ms || 0) > 35 ? worstHop.hop : null,
    hops,
  };
}
