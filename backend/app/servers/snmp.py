"""Reads a server, a storage or a UPS over SNMP, with the tables that most of
them share. What an equipment does not answer stays empty."""

import re
from typing import Any, Optional

from app.collectors.snmp import Access as SnmpAccess
from app.collectors.snmp import Session, SnmpError, oid, run
from app.remote import RemoteError, integer, text
from app.servers.reading import Access, MachineData, Reading, addresses, macs, serial

_SYS, _HR, _ENT, _UPS, _APC, _UCD = "1.3.6.1.2.1.1.", "1.3.6.1.2.1.25.", "1.3.6.1.2.1.47.1.1.1.1.", "1.3.6.1.2.1.33.1.", "1.3.6.1.4.1.318.1.1.1.", "1.3.6.1.4.1.2021.4."
COMMON = {"descr": _SYS + "1.0", "object": _SYS + "2.0", "uptime": _SYS + "3.0", "name": _SYS + "5.0"}
HOST = {"since": _HR + "1.1.0", "ucd_total": _UCD + "5.0", "ucd_free": _UCD + "6.0", "ucd_buffer": _UCD + "14.0", "ucd_cached": _UCD + "15.0"}
UPS = {
    "u_maker": _UPS + "1.1.0", "u_model": _UPS + "1.2.0", "u_firmware": _UPS + "1.3.0", "u_battery": _UPS + "2.1.0", "u_seconds": _UPS + "2.2.0", "u_minutes": _UPS + "2.3.0", "u_charge": _UPS + "2.4.0", "u_temp": _UPS + "2.7.0", "u_source": _UPS + "4.1.0",
    "a_model": _APC + "1.1.1.0", "a_firmware": _APC + "1.2.1.0", "a_serial": _APC + "1.2.3.0", "a_battery": _APC + "2.1.1.0", "a_charge": _APC + "2.2.1.0", "a_temp": _APC + "2.2.2.0", "a_runtime": _APC + "2.2.3.0", "a_replace": _APC + "2.2.4.0",
    "a_input": _APC + "3.2.1.0", "a_source": _APC + "4.1.1.0", "a_load": _APC + "4.2.3.0",
}
TABLES = {
    "mac": "1.3.6.1.2.1.2.2.1.6", "if_type": "1.3.6.1.2.1.2.2.1.3", "ip": "1.3.6.1.2.1.4.20.1.1",
    "cpu": _HR + "3.3.1.2", "st_type": _HR + "2.3.1.2", "st_name": _HR + "2.3.1.3", "st_unit": _HR + "2.3.1.4", "st_size": _HR + "2.3.1.5", "st_used": _HR + "2.3.1.6",
    "ent_class": _ENT + "5", "ent_serial": _ENT + "11", "ent_maker": _ENT + "12", "ent_model": _ENT + "13", "running": _HR + "4.2.1.2", "installed": _HR + "6.3.1.2",
}
UPS_TABLES = {"mac": TABLES["mac"], "if_type": TABLES["if_type"], "ip": TABLES["ip"], "u_load": _UPS + "4.4.1.5", "u_volts": _UPS + "3.3.1.3"}

_RAM, _DISK = (1, 3, 6, 1, 2, 1, 25, 2, 1, 2), (1, 3, 6, 1, 2, 1, 25, 2, 1, 4)
_WINDOWS_SERVER = ((1, 3, 6, 1, 4, 1, 311, 1, 1, 3, 1, 2), (1, 3, 6, 1, 4, 1, 311, 1, 1, 3, 1, 3))
_BUILD = {7601: "2008 R2", 9200: "2012", 9600: "2012 R2", 14393: "2016", 17763: "2019", 20348: "2022", 26100: "2025"}
_SOURCE = {2: "none", 3: "mains", 4: "bypass", 5: "battery", 6: "mains", 7: "mains"}
_APC_SOURCE = {2: "mains", 3: "battery", 4: "mains", 6: "bypass", 7: "none", 9: "bypass", 10: "bypass", 12: "mains"}


async def _ask(access: SnmpAccess, ups: bool) -> dict[str, Any]:
    async with Session(access) as s:
        names = {**COMMON, **(UPS if ups else HOST)}
        items, raw = list(names.items()), {}
        raw.update(zip(COMMON, await s.get(*(oid(o) for o in COMMON.values()))))
        for n in range(len(COMMON), len(items), 8):
            some = items[n : n + 8]
            raw.update(zip((k for k, _ in some), await s.get(*(oid(o) for _, o in some))))
        for name, base in (UPS_TABLES if ups else TABLES).items():
            try:
                raw[name] = await s.walk(oid(base))
            except SnmpError:
                raw[name] = {}
        return raw


def access_of(access: Access) -> SnmpAccess:
    s = access.snmp
    return SnmpAccess(
        host=access.host, port=access.port, version=s.get("version") or "2c", community=access.password if s.get("version") != "3" else None, username=access.username,
        auth_protocol=s.get("auth_protocol"), auth_password=s.get("auth_password"), priv_protocol=s.get("priv_protocol"), priv_password=s.get("priv_password"),
    )


def words(value: Any, size: int = 120) -> Optional[str]:
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            value = value.decode("latin-1")
    return text(value, size)


def system_name(descr: str, object_id: Any) -> tuple[Optional[str], Optional[str]]:
    """(system, kernel) from sysDescr."""
    if m := re.search(r"Windows Version [\d.]+ \(Build (\d+)", descr):
        build = int(m.group(1))
        # The same build names a server and a desktop: the identifier tells them apart.
        known = _BUILD.get(build) if object_id in _WINDOWS_SERVER else None
        return (f"Windows Server {known}" if known else "Windows"), f"build {build}"
    if m := re.match(r"Linux \S+ (\S+)", descr):
        return "Linux", m.group(1)
    return text(descr.splitlines()[0] if descr else None), None


def _volumes(raw: dict[str, Any], out: MachineData) -> None:
    for i, kind in raw["st_type"].items():
        unit, size, used = (raw[k].get(i) for k in ("st_unit", "st_size", "st_used"))
        # 32 bits with a sign: large volumes come out negative.
        size, used = (v + 2**32 if isinstance(v, int) and v < 0 else v for v in (size, used))
        if not unit or not size:
            continue
        name = words(raw["st_name"].get(i)) or "?"
        if kind == _RAM and out.mem_total is None:
            out.mem_total, out.mem_used = size * unit, used * unit if used is not None else None
        elif kind == _DISK and not re.match(r"/(dev|run|sys|proc|snap)\b|/var/lib/(docker|containers|kubelet)/", name):
            out.disks.append({"name": re.split(r" +Label:", name)[0], "total": size * unit, "used": used * unit if used is not None else None})


def build(raw: dict[str, Any], kind: str) -> MachineData:
    descr = words(raw["descr"], 1000) or ""
    name = words(raw["name"])
    out = MachineData(key="self", kind=kind, name=name or "equipamento", hostname=name, state="on", uptime=raw["uptime"] // 100 if raw["uptime"] else None)
    physical = [i for i, t in raw["if_type"].items() if t == 6]
    out.macs = macs(v.hex() for i in physical if isinstance(v := raw["mac"].get(i), bytes) and v[:1] != b"\x02")
    out.ips = addresses(v for v in raw["ip"].values() if not str(v).startswith("172.17.0.1"))
    if kind == "ups":
        _ups(raw, out)
        return out
    out.os, out.kernel = system_name(descr, raw["object"])
    out.uptime = raw["since"] // 100 if raw.get("since") else out.uptime  # of the system, not of the SNMP service
    loads = [v for v in raw["cpu"].values() if isinstance(v, int) and 0 <= v <= 100]
    out.cpu_count, out.cpu_pct = len(loads) or None, round(sum(loads) / len(loads), 1) if loads else None
    total, free = raw.get("ucd_total"), raw.get("ucd_free")
    if total and free is not None:
        out.mem_total, out.mem_used = total * 1024, max(0, total - free - (raw.get("ucd_buffer") or 0) - (raw.get("ucd_cached") or 0)) * 1024
    _volumes(raw, out)
    box = next((i for i, c in sorted(raw["ent_class"].items()) if c == 3), None)
    if box is not None:
        out.serial, out.manufacturer, out.model = serial(words(raw["ent_serial"].get(box))), words(raw["ent_maker"].get(box)), words(raw["ent_model"].get(box))
    out.services = sorted({s for v in raw["running"].values() if (s := words(v)) and not s.startswith(("kworker", "[", "ksoftirqd", "migration/", "rcu_", "cpuhp/", "irq/"))})[:300]
    out.programs = sorted({s for v in raw["installed"].values() if (s := words(v, 200))})[:500]
    return out


def _ups(raw: dict[str, Any], out: MachineData) -> None:
    standard = raw.get("u_battery") is not None or raw.get("u_charge") is not None
    if not standard and raw.get("a_battery") is None and raw.get("a_charge") is None:
        raise RemoteError("O equipamento respondeu, mas não informa dados de nobreak por SNMP.")
    out.model, out.manufacturer = words(raw.get("a_model")) or words(raw.get("u_model")), words(raw.get("u_maker")) or ("APC" if raw.get("a_model") else None)
    out.kernel, out.serial = words(raw.get("a_firmware")) or words(raw.get("u_firmware")), serial(words(raw.get("a_serial")))
    loads = [v for v in raw["u_load"].values() if isinstance(v, int) and 0 <= v <= 1000]
    volts = [v for v in raw["u_volts"].values() if isinstance(v, int) and v > 0]
    source = _SOURCE.get(raw.get("u_source")) if standard else _APC_SOURCE.get(raw.get("a_source"))
    low = raw.get("u_battery") in (3, 4) if standard else raw.get("a_battery") == 3
    charge = raw.get("u_charge") if standard and raw.get("u_charge") is not None else raw.get("a_charge")
    minutes = raw.get("u_minutes") if standard and raw.get("u_minutes") is not None else raw["a_runtime"] // 6000 if raw.get("a_runtime") else None
    out.power = {
        "source": source, "charge_pct": integer(charge, 0, 100), "minutes": integer(minutes), "load_pct": max(loads) if loads else integer(raw.get("a_load"), 0, 1000),
        "input_volts": max(volts) if volts else integer(raw.get("a_input"), 1), "temperature": integer(raw.get("u_temp"), 1, 200) or integer(raw.get("a_temp"), 1, 200),
        "battery_low": low, "replace_battery": raw["a_replace"] == 2 if raw.get("a_replace") else None,
    }
    out.health = "fault" if low or out.power["replace_battery"] else "warn" if source in ("battery", "none") else "ok" if source else None


def read(access: Access) -> Reading:
    kind = access.snmp.get("device") or "server"
    try:
        raw = run(_ask(access_of(access), kind == "ups"))
    except SnmpError as exc:
        said = str(exc).replace("o switch", "o equipamento").replace("do switch", "do equipamento")
        raise RemoteError(said[:1].upper() + said[1:] + ".") from exc
    if raw["descr"] is None and raw["name"] is None:
        raise RemoteError("O equipamento respondeu, mas não se identificou por SNMP.")
    return Reading(machines=[build(raw, kind)])
