"""Reads VMware through the vSphere Web Services API, the one that vCenter and
a lone ESXi share. A read-only user is enough: besides the login, a list view
in the session and the logout, only properties are read."""

import re
from collections import defaultdict
from typing import Any, Optional
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from app.remote import Link, LoginError, RemoteError, integer, num, percent, text
from app.servers.reading import Access, MachineData, Reading, StorageData, addresses, macs, moment, serial

PAGE = 100
_ENVELOPE = (
    '<?xml version="1.0" encoding="UTF-8"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><soapenv:Body><{0} xmlns="urn:vim25">{1}</{0}></soapenv:Body></soapenv:Envelope>'
)
_POWER = {"poweredOn": "on", "poweredOff": "off", "suspended": "suspended", "standBy": "suspended"}
_COLOR = {"green": "ok", "yellow": "warn", "red": "fault"}
PROPERTIES = {
    "Datacenter": ["name"],
    "ComputeResource": ["name"],
    "HostSystem": ["name", "parent", "summary.hardware", "summary.quickStats", "summary.runtime", "summary.overallStatus", "config.product", "config.network.vnic", "config.network.pnic", "hardware.systemInfo"],
    "VirtualMachine": [
        "name", "config.template", "config.uuid", "config.annotation", "config.guestFullName", "config.hardware", "runtime.host", "runtime.powerState", "summary.quickStats", "summary.runtime.maxCpuUsage",
        "guest.hostName", "guest.ipAddress", "guest.guestFullName", "guest.net", "guest.disk", "guest.toolsRunningStatus", "guest.toolsVersionStatus2", "snapshot",
    ],
    "Datastore": ["summary"],
}


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def plain(el: ElementTree.Element) -> Any:
    """An element as text, or as a dictionary where what repeats is a list."""
    if len(el) == 0:
        return (el.text or "").strip()
    out: dict[str, Any] = {}
    for child in el:
        key, value = _name(child.tag), plain(child)
        if key not in out:
            out[key] = value
        elif isinstance(out[key], list):
            out[key].append(value)
        else:
            out[key] = [out[key], value]
    return out


def many(value: Any) -> list:
    return value if isinstance(value, list) else [] if value in (None, "") else [value]


def inside(value: Any) -> list:
    """The items of an ArrayOf…, whose children have the name of the type."""
    return [i for v in value.values() for i in many(v)] if isinstance(value, dict) else many(value)


def at(value: Any, *path: str) -> Any:
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value


class Vsphere:
    def __init__(self, access: Access):
        self.link = Link(access.host, access.port, access.fingerprint, timeout=60)
        self.cookie: Optional[str] = None
        self.version = "urn:vim25"

    def _newest(self) -> None:
        """Speaks the newest version the server knows, or older fields only."""
        status, content, _ = self.link.send("GET", "/sdk/vimServiceVersions.xml")
        if status != 200:
            return
        try:
            for ns in ElementTree.fromstring(content):
                found = plain(ns)
                if at(found, "name") == "urn:vim25" and re.fullmatch(r"[\w.]+", str(at(found, "version"))):
                    self.version = f"urn:vim25/{found['version']}"
        except ElementTree.ParseError:
            pass

    def call(self, method: str, kind: str, this: str, body: str = "") -> list[Any]:
        headers = {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{self.version}"'}
        if self.cookie:
            headers["Cookie"] = self.cookie
        data = _ENVELOPE.format(method, f'<_this type="{kind}">{escape(this)}</_this>{body}').encode()
        status, content, received = self.link.send("POST", "/sdk", data, headers)
        for name, value in received:
            if name.lower() == "set-cookie" and value.startswith("vmware_soap_session"):
                self.cookie = value.split(";", 1)[0]
        try:
            root = ElementTree.fromstring(content)
        except ElementTree.ParseError as exc:
            raise RemoteError(f"O endereço não respondeu como um vCenter ou ESXi (HTTP {status}).") from exc
        fault = next((e for e in root.iter() if _name(e.tag) == "Fault"), None)
        if fault is not None:
            kinds = " ".join(_name(e.tag) for e in fault.iter())
            if "InvalidLogin" in kinds:
                raise LoginError("Usuário ou senha recusados pelo VMware.")
            if "NoPermission" in kinds:
                raise RemoteError("O usuário não tem permissão de leitura (Read-only) no alto do inventário.")
            raise RemoteError(f"O VMware recusou a leitura: {(text(next((e.text for e in fault.iter() if _name(e.tag) == 'faultstring'), None), 200)) or 'sem explicação'}")
        if status != 200:
            raise RemoteError(f"Resposta inesperada do VMware (HTTP {status}).")
        return [plain(e) for e in root.iter() if _name(e.tag) == "returnval" and e is not None] if method not in ("RetrievePropertiesEx", "ContinueRetrievePropertiesEx") else [root]

    def objects(self, collector: str, view: str) -> dict[str, dict[str, dict[str, Any]]]:
        """type -> id -> property -> value. What the user cannot see is not there."""
        specs = "".join(f"<propSet><type>{kind}</type>{''.join(f'<pathSet>{p}</pathSet>' for p in paths)}</propSet>" for kind, paths in PROPERTIES.items())
        body = (
            f'<specSet>{specs}<objectSet><obj type="ContainerView">{escape(view)}</obj><skip>true</skip>'
            '<selectSet xsi:type="TraversalSpec"><name>all</name><type>ContainerView</type><path>view</path><skip>false</skip></selectSet></objectSet></specSet>'
            f"<options><maxObjects>{PAGE}</maxObjects></options>"
        )
        out: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        method = "RetrievePropertiesEx"
        while True:
            (root,) = self.call(method, "PropertyCollector", collector, body)
            token = next((e.text for e in root.iter() if _name(e.tag) == "token"), None)
            for found in (e for e in root.iter() if _name(e.tag) == "objects"):
                obj, values = None, {}
                for child in found:
                    if _name(child.tag) == "obj":
                        obj = child
                    elif _name(child.tag) == "propSet":
                        pair = {_name(c.tag): c for c in child}
                        if "name" in pair and "val" in pair:
                            values[pair["name"].text] = plain(pair["val"])
                if obj is not None and obj.text:
                    kind = obj.get("type") or ""
                    out["ComputeResource" if kind == "ClusterComputeResource" else kind][obj.text] = values
            if not token:
                return out
            method, body = "ContinueRetrievePropertiesEx", f"<token>{escape(token)}</token>"


def host_of(ref: str, p: dict[str, Any], clusters: dict[str, dict]) -> MachineData:
    hw, stats, run = p.get("summary.hardware"), p.get("summary.quickStats"), p.get("summary.runtime")
    mhz, cores, memory = num(at(hw, "cpuMhz")), integer(at(hw, "numCpuCores"), 1), integer(at(hw, "memorySize"), 1)
    linked, power = at(run, "connectionState") == "connected", _POWER.get(at(run, "powerState"), "unknown")
    tags = {at(i, "identifierType", "key"): at(i, "identifierValue") for i in many(at(hw, "otherIdentifyingInfo"))}
    out = MachineData(
        key=ref, kind="host", name=text(p.get("name")) or ref, hostname=text(p.get("name")), virtual=None,
        state="unknown" if not linked else "maintenance" if at(run, "inMaintenanceMode") == "true" else power,
        cluster=text(at(clusters.get(p.get("parent")), "name")), os=text(at(p.get("config.product"), "fullName")), kernel=text(at(p.get("config.product"), "build")),
        manufacturer=text(at(hw, "vendor")), model=text(at(hw, "model")), uuid=text(at(hw, "uuid"), 64),
        serial=serial(at(p.get("hardware.systemInfo"), "serialNumber")) or serial(tags.get("ServiceTag")),
        cpu_model=text(at(hw, "cpuModel")), cpu_count=integer(at(hw, "numCpuThreads"), 1) or cores, mem_total=memory,
        ips=addresses(at(v, "spec", "ip", "ipAddress") for v in inside(p.get("config.network.vnic"))),
        macs=macs([at(v, "spec", "mac") for v in inside(p.get("config.network.vnic"))] + [at(v, "mac") for v in inside(p.get("config.network.pnic"))]),
        health=_COLOR.get(p.get("summary.overallStatus")),
    )
    if linked:
        used = integer(at(stats, "overallMemoryUsage"))
        out.cpu_pct = percent(num(at(stats, "overallCpuUsage")), mhz * cores if mhz and cores else None)
        out.mem_used, out.uptime = used * 2**20 if used is not None else None, integer(at(stats, "uptime"), 1)
    return out


def _snapshots(tree: Any) -> list[dict[str, Any]]:
    out, pending = [], many(tree)
    while pending:
        s = pending.pop()
        if isinstance(s, dict):
            out.append({"name": text(s.get("name")), "at": moment(s.get("createTime"))})
            pending += many(s.get("childSnapshotList"))
    return sorted((s for s in out if s["at"]), key=lambda s: s["at"])


def vm_of(ref: str, p: dict[str, Any]) -> MachineData:
    stats, hw = p.get("summary.quickStats"), p.get("config.hardware")
    memory = integer(at(hw, "memoryMB"), 1)
    out = MachineData(
        key=ref, kind="vm", name=text(p.get("name")) or ref, hostname=text(p.get("guest.hostName")), state=_POWER.get(p.get("runtime.powerState"), "unknown"), parent_key=text(p.get("runtime.host")), virtual=True,
        os=text(p.get("guest.guestFullName")) or text(p.get("config.guestFullName")), uuid=text(p.get("config.uuid"), 64), cpu_count=integer(at(hw, "numCPU"), 1), mem_total=memory * 2**20 if memory else None,
        annotation=text(p.get("config.annotation"), 4000), macs=macs(at(d, "macAddress") for d in many(at(hw, "device"))),
        ips=addresses([ip for n in inside(p.get("guest.net")) for ip in many(at(n, "ipAddress"))] or [p.get("guest.ipAddress")]),
        snapshots=_snapshots(at(p.get("snapshot"), "rootSnapshotList")),
        guest_tools="missing" if p.get("guest.toolsVersionStatus2") == "guestToolsNotInstalled" else "running" if p.get("guest.toolsRunningStatus") == "guestToolsRunning" else "stopped" if p.get("guest.toolsRunningStatus") else None,
    )
    for d in inside(p.get("guest.disk")):
        total, free = integer(at(d, "capacity"), 1), integer(at(d, "freeSpace"))
        if total:
            out.disks.append({"name": text(at(d, "diskPath")) or "?", "total": total, "used": total - free if free is not None and free <= total else None})
    if out.state == "on":
        used = integer(at(stats, "guestMemoryUsage"))
        out.cpu_pct = percent(num(at(stats, "overallCpuUsage")), num(p.get("summary.runtime.maxCpuUsage"), 1))
        out.mem_used, out.uptime = used * 2**20 if used is not None else None, integer(at(stats, "uptimeSeconds"), 1)
    return out


def store_of(ref: str, p: dict[str, Any]) -> StorageData:
    s = p.get("summary")
    total, free = integer(at(s, "capacity"), 1), integer(at(s, "freeSpace"))
    return StorageData(key=ref, name=text(at(s, "name")) or ref, kind=text(at(s, "type"), 32), total=total, used=total - free if total and free is not None and free <= total else None,
                       shared={"true": True, "false": False}.get(at(s, "multipleHostAccess")), available=at(s, "accessible") == "true")


def read(access: Access) -> Reading:
    vs = Vsphere(access)
    try:
        vs._newest()
        about = next(iter(vs.call("RetrieveServiceContent", "ServiceInstance", "ServiceInstance")), None)
        session, views = text(at(about, "sessionManager")), text(at(about, "viewManager"))
        root, collector = text(at(about, "rootFolder")), text(at(about, "propertyCollector"))
        if not (session and views and root and collector):
            raise RemoteError("O endereço não respondeu como um vCenter ou ESXi.")
        vs.call("Login", "SessionManager", session, f"<userName>{escape(access.username or '')}</userName><password>{escape(access.password or '')}</password>")
        try:
            kinds = "".join(f"<type>{k}</type>" for k in PROPERTIES)
            view = vs.call("CreateContainerView", "ViewManager", views, f'<container type="Folder">{escape(root)}</container>{kinds}<recursive>true</recursive>')[0]
            found = vs.objects(collector, view)
        finally:
            try:
                vs.call("Logout", "SessionManager", session)
            except RemoteError:
                pass
        out = Reading(fingerprint=vs.link.fingerprint, version=text(" ".join(x for x in (at(about, "about", "version"), at(about, "about", "build")) if x), 32))
        out.machines = [host_of(ref, p, found["ComputeResource"]) for ref, p in found["HostSystem"].items()]
        out.machines += [vm_of(ref, p) for ref, p in found["VirtualMachine"].items() if p.get("config.template") != "true"]
        out.storages = [store_of(ref, p) for ref, p in found["Datastore"].items()]
        if not out.machines:
            raise RemoteError("O usuário entrou, mas não enxerga nenhum host. Dê a ele o papel Read-only no alto do inventário, com propagação.")
        return out
    finally:
        vs.link.close()
