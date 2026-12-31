"""Reads the hardware through the management card (iDRAC, iLO, XClarity and
others) with Redfish. Only GET is sent; a user of the read-only role is enough."""

import base64
import re
from typing import Any, Iterator, Optional

from app.remote import Link, LoginError, RemoteError, integer, mapping, num, parse_json, rows, text
from app.servers.reading import Access, MachineData, Reading, macs, serial

MAX_READS = 250
_HEALTH = {"OK": "ok", "Warning": "warn", "Critical": "fault"}
_POWER = {"On": "on", "PoweringOn": "on", "Off": "off", "PoweringOff": "off"}


class Redfish:
    def __init__(self, access: Access):
        self.link = Link(access.host, access.port, access.fingerprint)
        self.headers = {"Accept": "application/json", "OData-Version": "4.0"}
        if access.username:
            self.headers["Authorization"] = "Basic " + base64.b64encode(f"{access.username}:{access.password}".encode()).decode()
        self.left = MAX_READS

    def get(self, path: Any) -> dict:
        # The next address comes from the answer: it cannot lead elsewhere.
        if not isinstance(path, str) or not re.fullmatch(r"/redfish/v1(/[\w.,:;=@%()'~+#-]*)*", path):
            return {}
        self.left -= 1
        if self.left < 0:
            return {}
        status, content, _ = self.link.send("GET", path.split("#")[0], None, self.headers)
        if status in (401, 403):
            raise LoginError("Usuário ou senha recusados pela placa de gerência.")
        if status != 200:
            raise RemoteError(f"Resposta inesperada da placa de gerência (HTTP {status}).")
        return parse_json(content)

    def maybe(self, parent: dict, key: str) -> dict:
        path = mapping(parent.get(key)).get("@odata.id")
        try:
            return self.get(path) if path else {}
        except LoginError:
            raise
        except RemoteError:
            return {}

    def members(self, parent: dict, key: str) -> Iterator[dict]:
        for m in rows(self.maybe(parent, key).get("Members")):
            if len(m) > 2:  # came whole
                yield m
            elif found := self.maybe({"x": m}, "x"):
                yield found


def identify(host: str, port: int, timeout: float = 5) -> bool:
    """Whether it speaks Redfish. Sends no password."""
    link = Link(host, port, timeout=timeout)
    try:
        status, content, _ = link.send("GET", "/redfish/v1/", None, {"Accept": "application/json"})
        return status == 200 and "RedfishVersion" in parse_json(content)
    except RemoteError:
        return False
    finally:
        link.close()


def _part(group: str, d: dict, value: Optional[str] = None, name: Optional[str] = None) -> Optional[dict[str, Any]]:
    status = mapping(d.get("Status"))
    if status.get("State") == "Absent":
        return None
    label = name or text(d.get("Name")) or text(d.get("FanName")) or text(d.get("MemberId"))
    return {"group": group, "name": label or "?", "state": _HEALTH.get(status.get("Health"), "unknown"), "value": value}


def _unit(value: Any, unit: str) -> Optional[str]:
    n = num(value, -1000, 1e9)
    return None if n is None else f"{n:g} {unit}"


def _chassis(api: Redfish, chassis: dict) -> list[dict[str, Any]]:
    parts = []
    thermal, power = api.maybe(chassis, "Thermal"), api.maybe(chassis, "Power")
    for t in rows(thermal.get("Temperatures")):
        if num(t.get("ReadingCelsius"), -100, 200):
            parts.append(_part("Temperatura", t, _unit(t.get("ReadingCelsius"), "°C")))
    for f in rows(thermal.get("Fans")):
        parts.append(_part("Ventoinha", f, _unit(f.get("Reading"), "%" if f.get("ReadingUnits") == "Percent" else "RPM")))
    for p in rows(power.get("PowerSupplies")):
        parts.append(_part("Fonte", p, _unit(p.get("PowerCapacityWatts"), "W")))
    for c in rows(power.get("PowerControl"))[:1]:
        if watts := _unit(c.get("PowerConsumedWatts"), "W"):
            parts.append({"group": "Energia", "name": "Consumo", "state": "ok", "value": watts})
    if not thermal:  # the newer cards split them
        newer = api.maybe(chassis, "ThermalSubsystem")
        parts += [_part("Ventoinha", f, _unit(mapping(f.get("SpeedPercent")).get("Reading"), "%")) for f in api.members(newer, "Fans")]
        for t in rows(api.maybe(newer, "ThermalMetrics").get("TemperatureReadingsCelsius")):
            if value := _unit(t.get("Reading"), "°C"):
                parts.append({"group": "Temperatura", "name": text(t.get("DeviceName")) or "Sensor", "state": "unknown", "value": value})
    if not power:
        parts += [_part("Fonte", p, _unit(p.get("PowerCapacityWatts"), "W")) for p in api.members(api.maybe(chassis, "PowerSubsystem"), "PowerSupplies")]
    return [p for p in parts if p]


def _system(api: Redfish, s: dict, chassis: list[dict[str, Any]], card: Optional[str]) -> MachineData:
    cpu, memory, status = mapping(s.get("ProcessorSummary")), num(mapping(s.get("MemorySummary")).get("TotalSystemMemoryGiB")), mapping(s.get("Status"))
    maker = text(s.get("Manufacturer"))
    # Dell keeps the service tag in the SKU; SerialNumber is the one of the board.
    number = serial(s.get("SKU")) if maker and "dell" in maker.lower() else None
    out = MachineData(
        key=text(s.get("Id")) or "system", kind="server", name=text(s.get("HostName")) or " ".join(x for x in (text(s.get("Model")), number or serial(s.get("SerialNumber"))) if x) or "Servidor", hostname=text(s.get("HostName")),
        state=_POWER.get(s.get("PowerState"), "unknown"), manufacturer=maker, model=text(s.get("Model")), serial=number or serial(s.get("SerialNumber")), uuid=text(s.get("UUID"), 64), virtual=False,
        cpu_model=text(cpu.get("Model")), cpu_count=integer(cpu.get("LogicalProcessorCount"), 1), mem_total=int(memory * 2**30) if memory else None, health=_HEALTH.get(status.get("HealthRollup") or status.get("Health")),
        macs=macs(e.get("MACAddress") or e.get("PermanentMACAddress") for e in api.members(s, "EthernetInterfaces")), parts=list(chassis),
    )
    for n, v in (("BIOS", s.get("BiosVersion")), ("Placa de gerência", card)):
        if text(v):
            out.parts.append({"group": "Firmware", "name": n, "state": "unknown", "value": text(v)})
    for store in api.members(s, "Storage"):
        for d in rows(store.get("Drives")):
            drive = d if len(d) > 2 else api.maybe({"x": d}, "x")
            size = num(drive.get("CapacityBytes"), 1)
            out.parts.append(_part("Disco", drive, " ".join(x for x in (f"{size / 1e9:.0f} GB" if size else None, text(drive.get("MediaType")), text(drive.get("Model"))) if x) or None) if drive else None)
    out.parts = [p for p in out.parts if p]
    return out


def read(access: Access) -> Reading:
    api = Redfish(access)
    try:
        root = api.get("/redfish/v1/")
        if not root:
            raise RemoteError("O endereço não respondeu como uma placa de gerência com Redfish.")
        # Refuses a wrong password here, once, and not at each table.
        path = mapping(root.get("Systems")).get("@odata.id")
        if not api.get(path):
            raise RemoteError("A placa de gerência não informou nenhum servidor.")
        cards = list(api.members(root, "Managers"))
        card = next((text(c.get("FirmwareVersion"), 32) for c in cards if c.get("FirmwareVersion")), None)
        chassis = [p for c in api.members(root, "Chassis") for p in _chassis(api, c)]
        systems = list(api.members(root, "Systems"))
        # With several servers in one card, a part of the box is not of one of them.
        machines = [_system(api, s, chassis if len(systems) == 1 else [], card) for s in systems]
        if not machines:
            raise RemoteError("A placa de gerência não informou nenhum servidor.")
        cut = ["A placa tem mais itens do que o limite de uma leitura; parte ficou de fora."] if api.left < 0 else []
        return Reading(fingerprint=api.link.fingerprint, version=card, machines=machines, warnings=cut)
    finally:
        api.link.close()
