"""Reads Proxmox VE, one server or a cluster. Only GET is sent, with an API
token (PVEAuditor is enough)."""

import re
from typing import Any, Optional
from urllib.parse import quote

from app.remote import Link, LoginError, RemoteError, integer, mapping, num, parse_json, percent, rows, text
from app.servers.reading import Access, MachineData, Reading, StorageData, addresses, macs, moment

_STATE = {"running": "on", "online": "on", "stopped": "off", "offline": "off", "paused": "suspended", "suspended": "suspended"}
# Roles that only look have nothing but these.
_LOOK = re.compile(r"\.(Audit|GuestAgent\.Audit)$")
_OSTYPE = {
    "l26": "Linux", "l24": "Linux", "wxp": "Windows XP", "w2k3": "Windows Server 2003", "w2k8": "Windows Server 2008", "win7": "Windows 7 ou Server 2008 R2",
    "win8": "Windows 8 ou Server 2012", "win10": "Windows 10, Server 2016 ou 2019", "win11": "Windows 11, Server 2022 ou 2025", "solaris": "Solaris",
}


class _Denied(RemoteError):
    pass


class Proxmox:
    def __init__(self, access: Access):
        self.link = Link(access.host, access.port, access.fingerprint)
        self.token = {"Accept": "application/json", "Authorization": f"PVEAPIToken={access.username}={access.password}"}

    def get(self, path: str) -> Any:
        status, content, _ = self.link.send("GET", "/api2/json" + path, None, self.token)
        if status == 401:
            raise LoginError("O Proxmox recusou o token. Confira o formato usuario@pam!nome e o segredo.")
        if status == 403:
            raise _Denied("O token não tem permissão para esta leitura.")
        body = parse_json(content)
        if status != 200 or "data" not in body:
            raise RemoteError(f"Resposta inesperada do Proxmox (HTTP {status}).")
        return body["data"]

    def maybe(self, path: str) -> Any:
        """For what may be missing: an agent that is off, a node that is down."""
        try:
            return self.get(path)
        except LoginError:
            raise
        except _Denied:
            self.denied = True
        except RemoteError:
            pass
        return None


def nics(config: dict) -> list[str]:
    """net0: "virtio=BC:24:11:00:00:01,bridge=vmbr0,tag=10" or "name=eth0,hwaddr=…"."""
    return macs(m.group() for k, v in config.items() if re.fullmatch(r"net\d+", str(k)) and (m := re.search(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", str(v))))


def _guest(px: Proxmox, r: dict) -> Optional[MachineData]:
    vmid, node, kind = integer(r.get("vmid"), 1), text(r.get("node")), r.get("type")
    if vmid is None or node is None or kind not in ("qemu", "lxc"):
        return None
    base = f"/nodes/{quote(node, safe='')}/{kind}/{vmid}"
    out = MachineData(
        key=f"guest/{vmid}", kind="vm" if kind == "qemu" else "container", name=text(r.get("name")) or f"VM {vmid}", state=_STATE.get(r.get("status"), "unknown"),
        parent_key=f"node/{node}", virtual=True, cpu_count=integer(r.get("maxcpu"), 1), mem_total=integer(r.get("maxmem")), uptime=integer(r.get("uptime")) or None,
    )
    on = out.state == "on"
    if on:
        out.cpu_pct, out.mem_used = percent(num(r.get("cpu")), 1), integer(r.get("mem"))
    config = mapping(px.maybe(f"{base}/config"))
    out.annotation, out.macs = text(config.get("description"), 4000), nics(config)
    kinds = str(config.get("ostype") or "")
    out.os = _OSTYPE.get(kinds) or (kinds.capitalize() if kind == "lxc" and kinds != "unmanaged" else None) or None
    if kind == "lxc":
        if integer(r.get("maxdisk"), 1) and on:
            out.disks = [{"name": "/", "total": integer(r.get("maxdisk")), "used": integer(r.get("disk"))}]
        found = rows(px.maybe(f"{base}/interfaces")) if on else []
        out.ips = addresses(v for i in found if i.get("name") != "lo" for v in (i.get("inet"), i.get("inet6")) if v)
        out.ips = out.ips or addresses(m.group(1) for k, v in config.items() if str(k).startswith("net") and (m := re.search(r"ip=([\d.]+)/", str(v))))
    elif re.search(r"(^|,)(enabled=)?1(,|$)", str(config.get("agent") or "")):
        out.guest_tools = "stopped"
        net = px.maybe(f"{base}/agent/network-get-interfaces") if on else None
        if net is not None:
            out.guest_tools = "running"
            cards = [i for i in rows(mapping(net).get("result")) if not re.match(r"lo$|docker|br-|veth|virbr|cni|flannel|cali", str(i.get("name")))]
            out.ips = addresses(a.get("ip-address") for i in cards for a in rows(i.get("ip-addresses")))
            info = mapping(mapping(px.maybe(f"{base}/agent/get-osinfo")).get("result"))
            out.os = text(info.get("pretty-name")) or out.os
            out.kernel, out.hostname = text(info.get("kernel-release")), text(mapping(mapping(px.maybe(f"{base}/agent/get-host-name")).get("result")).get("host-name"))
            for fs in rows(mapping(px.maybe(f"{base}/agent/get-fsinfo")).get("result")):
                if total := integer(fs.get("total-bytes"), 1):
                    out.disks.append({"name": text(fs.get("mountpoint")) or "?", "total": total, "used": integer(fs.get("used-bytes"))})
    else:
        out.guest_tools = "missing"
    for s in rows(px.maybe(f"{base}/snapshot")):
        if s.get("name") != "current" and (at := integer(s.get("snaptime"), 1)):
            out.snapshots.append({"name": text(s.get("name")), "at": moment(at)})
    return out


def _node(px: Proxmox, r: dict, cluster: Optional[str]) -> Optional[MachineData]:
    name = text(r.get("node"))
    if name is None:
        return None
    out = MachineData(key=f"node/{name}", kind="host", name=name, hostname=name, state=_STATE.get(r.get("status"), "unknown"), cluster=cluster, virtual=None,
                      cpu_count=integer(r.get("maxcpu"), 1), mem_total=integer(r.get("maxmem"), 1))
    if out.state != "on":
        return out
    base = f"/nodes/{quote(name, safe='')}"
    out.cpu_pct, out.mem_used, out.uptime = percent(num(r.get("cpu")), 1), integer(r.get("mem")), integer(r.get("uptime"))
    if total := integer(r.get("maxdisk"), 1):
        out.disks = [{"name": "/", "total": total, "used": integer(r.get("disk"))}]
    status = mapping(px.maybe(f"{base}/status"))
    version = re.search(r"pve-manager/([\d.]+)", str(status.get("pveversion")))
    out.os = f"Proxmox VE {version.group(1)}" if version else "Proxmox VE"
    out.cpu_model = text(mapping(status.get("cpuinfo")).get("model"))
    out.kernel = text(mapping(status.get("current-kernel")).get("release")) or text(status.get("kversion"))
    out.ips = addresses(i.get(k) for i in rows(px.maybe(f"{base}/network")) for k in ("address", "address6") if i.get(k))
    return out


def read(access: Access) -> Reading:
    px = Proxmox(access)
    px.denied = False
    try:
        out = Reading(version=text(mapping(px.get("/version")).get("version"), 32))
        cluster = next((text(c.get("name")) for c in rows(px.maybe("/cluster/status")) if c.get("type") == "cluster"), None)
        resources = rows(px.get("/cluster/resources"))
        if not resources:
            raise RemoteError("O token entrou, mas não enxerga nada. Dê a ele o papel PVEAuditor em / com propagação.")
        for r in resources:
            if r.get("type") == "node":
                out.machines += [m] if (m := _node(px, r, cluster)) else []
            elif r.get("type") in ("qemu", "lxc") and not r.get("template"):
                out.machines += [m] if (m := _guest(px, r)) else []
        shared = set()
        for r in resources:
            name, node = text(r.get("storage")), text(r.get("node"))
            if r.get("type") != "storage" or name is None or (r.get("shared") and name in shared):
                continue
            available = r.get("status") == "available"
            if r.get("shared"):
                if not available and any(o.get("storage") == name and o.get("status") == "available" for o in resources):
                    continue
                shared.add(name)
            out.storages.append(StorageData(
                key=name if r.get("shared") else f"{node}/{name}", name=name if r.get("shared") else f"{name} ({node})", kind=text(r.get("plugintype"), 32),
                total=integer(r.get("maxdisk"), 1), used=integer(r.get("disk")) if r.get("maxdisk") else None, shared=bool(r.get("shared")), available=available,
            ))
        granted = {p for path in mapping(px.maybe("/access/permissions")).values() for p, on in mapping(path).items() if on is not None}
        out.read_only = all(_LOOK.search(p) for p in granted) if granted else None
        if px.denied:
            out.warnings.append("O token não pode ler tudo. Confira se o papel PVEAuditor está em / com propagação e, para o que vem de dentro das VMs, se há permissão de consulta ao agente.")
        out.fingerprint = px.link.fingerprint
        return out
    finally:
        px.link.close()
