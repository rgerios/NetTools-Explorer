"""What SSH does not bring: sensors, power, PoE, optics, link aggregation,
error counters and the ARP table, read over SNMP.

read() talks to the switch, build() only interprets. A value the switch did
not tell stays None. Good or bad is the opinion of the switch itself: no
temperature or optical limit is invented here."""

import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session as Db

from app.applog import log_event
from app.collectors.parsers import normalize_port_name
from app.collectors.snmp import Access, Oid, Session, SnmpError, access_of, oid, run
from app.models import ArpEntry, Switch, SwitchHardware

SYSTEM = {"descr": "1.3.6.1.2.1.1.1.0", "uptime": "1.3.6.1.2.1.1.3.0", "name": "1.3.6.1.2.1.1.5.0", "engine_time": "1.3.6.1.6.3.10.2.1.3.0"}

_IF, _IFX, _ENT = "1.3.6.1.2.1.2.2.1.", "1.3.6.1.2.1.31.1.1.1.", "1.3.6.1.2.1.47.1.1.1.1."
_LAG = "1.2.840.10006.300.43.1."
TABLES = {
    # IF-MIB
    "if_descr": _IF + "2", "if_type": _IF + "3", "if_admin": _IF + "7", "if_oper": _IF + "8", "if_changed": _IF + "9",
    "in_discards": _IF + "13", "in_errors": _IF + "14", "out_discards": _IF + "19", "out_errors": _IF + "20",
    "if_name": _IFX + "1", "in_packets": _IFX + "7", "out_packets": _IFX + "11", "if_speed": _IFX + "15", "if_alias": _IFX + "18",
    "if_stack": "1.3.6.1.2.1.31.1.2.1.3",
    # ENTITY-MIB
    "ent_descr": _ENT + "2", "ent_parent": _ENT + "4", "ent_class": _ENT + "5", "ent_name": _ENT + "7", "ent_software": _ENT + "10",
    "ent_serial": _ENT + "11", "ent_model": _ENT + "13", "ent_alias": "1.3.6.1.2.1.47.1.3.2.1.2",
    # ENTITY-SENSOR-MIB
    "sensor_type": "1.3.6.1.2.1.99.1.1.1.1", "sensor_scale": "1.3.6.1.2.1.99.1.1.1.2", "sensor_precision": "1.3.6.1.2.1.99.1.1.1.3",
    "sensor_value": "1.3.6.1.2.1.99.1.1.1.4", "sensor_status": "1.3.6.1.2.1.99.1.1.1.5", "sensor_units": "1.3.6.1.2.1.99.1.1.1.6",
    # POWER-ETHERNET-MIB
    "poe_admin": "1.3.6.1.2.1.105.1.1.1.3", "poe_detection": "1.3.6.1.2.1.105.1.1.1.6", "poe_class": "1.3.6.1.2.1.105.1.1.1.10",
    "pse_power": "1.3.6.1.2.1.105.1.3.1.1.2", "pse_status": "1.3.6.1.2.1.105.1.3.1.1.3", "pse_used": "1.3.6.1.2.1.105.1.3.1.1.4",
    # IEEE8023-LAG-MIB
    "lag_partner": _LAG + "1.1.1.8", "lag_attached": _LAG + "2.1.1.13", "lag_state": _LAG + "2.1.1.21",
    # IP-MIB
    "arp": "1.3.6.1.2.1.4.22.1.2",
    # its own addresses, for the networks it routes
    "ip_index": "1.3.6.1.2.1.4.20.1.2", "ip_mask": "1.3.6.1.2.1.4.20.1.3",
}
_CS, _CT, _ENV = "1.3.6.1.4.1.9.9.91.1.1.1.1.", "1.3.6.1.4.1.9.9.91.1.2.1.1.", "1.3.6.1.4.1.9.9.13.1."
CISCO = {
    "csensor_type": _CS + "1", "csensor_scale": _CS + "2", "csensor_precision": _CS + "3", "csensor_value": _CS + "4", "csensor_status": _CS + "5",
    "climit_severity": _CT + "2", "climit_reached": _CT + "5",
    "ctemp_descr": _ENV + "3.1.2", "ctemp_value": _ENV + "3.1.3", "ctemp_state": _ENV + "3.1.6",
    "cfan_descr": _ENV + "4.1.2", "cfan_state": _ENV + "4.1.3", "cpsu_descr": _ENV + "5.1.2", "cpsu_state": _ENV + "5.1.3",
    "cpoe_max": "1.3.6.1.4.1.9.9.402.1.2.1.6", "cpoe_used": "1.3.6.1.4.1.9.9.402.1.2.1.9", "cpoe_entity": "1.3.6.1.4.1.9.9.402.1.2.1.11",
    "stack_number": "1.3.6.1.4.1.9.9.500.1.2.1.1.1", "stack_role": "1.3.6.1.4.1.9.9.500.1.2.1.1.3",
    "stack_priority": "1.3.6.1.4.1.9.9.500.1.2.1.1.4", "stack_state": "1.3.6.1.4.1.9.9.500.1.2.1.1.6",
}
_DE, _FP = "1.3.6.1.4.1.674.10895.3000.1.2.110.7.", "1.3.6.1.4.1.674.10895.5000.2.6132.1.1.43.1."
DELL_OS6 = {
    "dfan_descr": _DE + "1.1.2", "dfan_state": _DE + "1.1.3", "dfan_speed": _DE + "1.1.4", "dpsu_descr": _DE + "2.1.2", "dpsu_state": _DE + "2.1.3",
    "dtemp_state": _FP + "8.1.3", "dtemp_value": _FP + "8.1.4",
}
_O10 = "1.3.6.1.4.1.674.11000.5000.100.4.1."
DELL_OS10 = {
    "ochassis_tag": _O10 + "1.3.1.7", "ochassis_temp": _O10 + "1.3.1.11", "ocard_descr": _O10 + "1.4.1.3", "ocard_temp": _O10 + "1.4.1.5",
    "opsu_state": _O10 + "2.1.1.4", "ofan_state": _O10 + "2.3.1.7",
}
VENDOR_TABLES = {"cisco_ios": CISCO, "cisco_nxos": CISCO, "dell_os6": DELL_OS6, "dell_os10": DELL_OS10}

CPU = {
    "cisco_ios": "1.3.6.1.4.1.9.9.109.1.1.1.1.8", "cisco_nxos": "1.3.6.1.4.1.9.9.109.1.1.1.1.8",  # last 5 minutes
}
CPU_DEFAULT = "1.3.6.1.2.1.25.3.3.1.2"  # HOST-RESOURCES-MIB, one row per processor

# State words of this application: ok, warn, fault, absent, unknown
_ENVMON = {1: "ok", 2: "warn", 3: "fault", 4: "fault", 5: "absent", 6: "fault"}
_OS10 = {1: "ok", 2: "fault", 6: "absent", 8: "fault"}
_WORST = ["fault", "warn", "ok", "unknown", "absent"]
_STACK_ROLE = {1: "Master", 2: "Membro", 3: "Fora do stack", 4: "Reserva"}
_STACK_STATE = {1: "Aguardando", 2: "Entrando", 3: "Adicionado", 4: "Pronto", 5: "SDM diferente", 6: "Versão diferente", 7: "Recursos diferentes", 9: "Provisionado", 10: "Inválido", 11: "Removido"}


async def _read(access: Access, vendor: str) -> dict[str, Any]:
    async with Session(access) as s:
        raw: dict[str, Any] = {"system": dict(zip(SYSTEM, await s.get(*(oid(o) for o in SYSTEM.values())))), "failed": []}
        silent = 0
        for name, base in {**TABLES, **VENDOR_TABLES.get(vendor, {})}.items():
            try:
                raw[name] = await s.walk(oid(base))
                silent = 0
            except SnmpError as exc:
                # It answered the first question: one table may be slow, but
                # two in a row mean that it stopped answering.
                silent += 1
                if silent == 2:
                    raise SnmpError("o switch parou de responder no meio da leitura") from exc
                raw["failed"].append(name)
        return raw


def read(access: Access, vendor: str) -> dict[str, Any]:
    return run(_read(access, vendor))


def read_cpu(sw: Switch) -> Optional[float]:
    async def ask() -> dict[Oid, Any]:
        async with Session(access_of(sw)) as s:
            return await s.walk(oid(CPU.get(sw.vendor, CPU_DEFAULT)))

    values = [v for v in run(ask()).values() if isinstance(v, int) and 0 <= v <= 100]
    if not values:
        return None
    # Members of a stack: the busiest. Cores of one processor: the average.
    return float(max(values)) if sw.vendor in CPU else round(sum(values) / len(values), 1)


def _text(value: Any) -> Optional[str]:
    if not isinstance(value, bytes):
        return None
    return re.sub(r"[\x00-\x1f\x7f]+", " ", value.decode("utf-8", "replace")).strip() or None


def _worst(states: Iterable[str]) -> str:
    return min(states, key=_WORST.index, default="unknown")


class _Reading:
    def __init__(self, raw: dict[str, Any]):
        self.raw = raw
        self.names = {i[0]: _text(self.row("if_name", i)) or _text(v) for i, v in self.t("if_descr").items()}
        for i, v in self.t("if_name").items():
            self.names.setdefault(i[0], _text(v))
        self.by_name = {}
        for i in self.names:
            for text in (self.names[i], _text(self.row("if_descr", (i,)))):
                if text:
                    self.by_name.setdefault(normalize_port_name(text), i)
        self.aliases = {}
        for key, target in self.t("ent_alias").items():
            if isinstance(target, tuple) and target[:-1] == oid("1.3.6.1.2.1.2.2.1.1"):
                self.aliases.setdefault(key[0], target[-1])

    def t(self, name: str) -> dict[Oid, Any]:
        return self.raw.get(name) or {}

    def row(self, name: str, key: Oid) -> Any:
        return self.t(name).get(key)

    def number(self, name: str, key: Oid) -> Optional[int]:
        value = self.row(name, key)
        return value if isinstance(value, int) else None

    def label(self, entity: int) -> str:
        return _text(self.row("ent_name", (entity,))) or _text(self.row("ent_descr", (entity,))) or f"#{entity}"

    def port_of(self, entity: Optional[int]) -> Optional[int]:
        """The interface where a sensor or transceiver sits."""
        seen: set[int] = set()
        at = entity
        while at and at not in seen:
            seen.add(at)
            if at in self.aliases:
                return self.aliases[at]
            for table in ("ent_name", "ent_descr"):
                text = _text(self.row(table, (at,)))
                if text and (found := self.by_name.get(normalize_port_name(text.split()[0]))) is not None:
                    return found
            at = self.number("ent_parent", (at,))
        return None

    # --- sensors ---

    def sensors(self) -> list[dict[str, Any]]:
        prefix = "csensor_" if self.t("csensor_value") else "sensor_"
        reached: dict[int, list[int]] = defaultdict(list)
        for (entity, limit), yes in ((k, v) for k, v in self.t("climit_reached").items() if len(k) == 2):
            if yes == 1:
                reached[entity].append(self.number("climit_severity", (entity, limit)) or 1)
        known = {k[0] for k in self.t("climit_reached")}
        out = []
        for key, value in self.t(prefix + "value").items():
            if self.number(prefix + "status", key) not in (None, 1) or not isinstance(value, int):
                continue
            entity = key[0]
            kind = self.number(prefix + "type", key)
            units = (_text(self.row("sensor_units", key)) or "").lower() if prefix == "sensor_" else ""
            unit = "c" if kind == 8 else "rpm" if kind == 10 else "dbm" if (prefix == "csensor_" and kind == 14) or units == "dbm" else None
            if unit is None:
                continue
            scale, precision = self.number(prefix + "scale", key) or 9, self.number(prefix + "precision", key) or 0
            state = "unknown"
            if entity in known:
                state = "ok" if not reached[entity] else "fault" if max(reached[entity]) >= 20 else "warn"
            out.append({"entity": entity, "name": self.label(entity), "unit": unit, "value": round(value * 1000.0 ** (scale - 9) / 10.0**precision, 2), "state": state, "port": self.port_of(entity)})
        return out

    def _entities(self, kind: int) -> list[int]:
        return [k[0] for k, v in self.t("ent_class").items() if v == kind]

    def _table(self, descr: str, state: str, words: dict[int, str], label: str) -> list[dict[str, Any]]:
        out = []
        for n, (key, value) in enumerate(self.t(state).items(), 1):
            out.append({"name": _text(self.row(descr, key)) or f"{label} {n}", "status": words.get(value, "unknown")})
        return out

    def fans(self, sensors: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = [{**f, "rpm": None} for f in self._table("cfan_descr", "cfan_state", _ENVMON, "Ventoinha") + self._table("", "ofan_state", _OS10, "Ventoinha")]
        for f, key in zip(self._table("dfan_descr", "dfan_state", _ENVMON, "Ventoinha"), self.t("dfan_state")):
            out.append({**f, "rpm": self.number("dfan_speed", key)})
        if not out:
            speeds = [s for s in sensors if s["unit"] == "rpm"]
            out = [{"name": s["name"], "status": s["state"], "rpm": round(s["value"])} for s in speeds] or [{"name": self.label(e), "status": "unknown", "rpm": None} for e in self._entities(7)]
        return out

    def supplies(self) -> list[dict[str, Any]]:
        out = self._table("cpsu_descr", "cpsu_state", _ENVMON, "Fonte") + self._table("dpsu_descr", "dpsu_state", _ENVMON, "Fonte") + self._table("", "opsu_state", _OS10, "Fonte")
        return out or [{"name": self.label(e), "status": "unknown"} for e in self._entities(6)]

    def temperatures(self, sensors: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = [{"name": s["name"], "celsius": s["value"], "status": s["state"]} for s in sensors if s["unit"] == "c" and s["port"] is None]
        for value, state, words, descr in (("ctemp_value", "ctemp_state", _ENVMON, "ctemp_descr"), ("dtemp_value", "dtemp_state", _ENVMON, ""), ("ochassis_temp", "", {}, ""), ("ocard_temp", "", {}, "ocard_descr")):
            for n, (key, celsius) in enumerate(self.t(value).items(), 1):
                status = words.get(self.number(state, key), "unknown")
                # Zero comes from places without a sensor.
                if isinstance(celsius, int) and celsius > 0 and status != "absent":
                    out.append({"name": _text(self.row(descr, key)) or f"Sensor {n}", "celsius": celsius, "status": status})
        return out

    # --- identity ---

    def identity(self) -> dict[str, Any]:
        system = self.raw["system"]
        descr = _text(system.get("descr"))
        boxes = sorted(self._entities(3)) + sorted(self._entities(9))
        first = lambda table: next((t for e in boxes if (t := _text(self.row(table, (e,))))), None)  # noqa: E731
        version = re.search(r"\bversion:?\s+v?([\w.()\-]+)", descr or "", re.IGNORECASE)
        ticks, engine = system.get("uptime"), system.get("engine_time")
        # sysUpTime goes back to zero after 497 days; the clock of SNMP does not.
        uptime = max([t for t in (ticks // 100 if isinstance(ticks, int) else None, engine if isinstance(engine, int) else None) if t is not None], default=None)
        return {
            "description": descr, "system_name": _text(system.get("name")), "uptime_seconds": uptime,
            "firmware_version": first("ent_software") or (version.group(1).rstrip(".,") if version else None),
            "serial_number": next((t for v in self.t("ochassis_tag").values() if (t := _text(v))), None) or first("ent_serial"), "model": first("ent_model"),
        }

    def stack(self) -> list[dict[str, Any]]:
        out = [
            {"number": n, "role": _STACK_ROLE.get(self.number("stack_role", key), "-"), "priority": self.number("stack_priority", key),
             "status": _STACK_STATE.get(state := self.number("stack_state", key), "Desconhecido"), "ok": state == 4}
            for key, n in self.t("stack_number").items() if self.number("stack_state", key) != 9
        ]
        return sorted(out, key=lambda m: m["number"]) if len(out) > 1 else []

    # --- ports ---

    def _poe_port(self, key: Oid) -> Optional[int]:
        found = self.port_of(self.number("cpoe_entity", key))
        if found is not None or len(key) != 2:
            return found
        # The standard only numbers the ports of each unit. PoE is on the kind
        # of port that the unit has more of, not on its uplinks.
        unit, number = key
        same, kinds = {}, Counter()
        for i, name in self.names.items():
            m = re.fullmatch(r"([a-z\-]+?)(\d+)(?:/\d+)*/(\d+)", normalize_port_name(name or ""))
            if m and int(m[2]) == unit:
                kinds[m[1]] += 1
                if int(m[3]) == number:
                    same[m[1]] = i
        return max(same.items(), key=lambda x: kinds[x[0]])[1] if same else number if number in self.names else None

    def poe(self, ports: dict[int, dict[str, Any]]) -> dict[str, Any]:
        for key, detection in self.t("poe_detection").items():
            port = self._poe_port(key)
            if port is None:
                continue
            on = detection == 3
            status = "disabled" if self.number("poe_admin", key) == 2 or detection == 1 else "delivering" if on else "fault" if detection in (4, 6) else "off"
            used, limit, kind = self.number("cpoe_used", key), self.number("cpoe_max", key), self.number("poe_class", key)
            ports[port]["poe"] = {
                "supported": True, "status": status, "watts": round(used / 1000, 1) if used is not None else None, "max_watts": round(limit / 1000, 1) if limit else None,
                "pd_class": f"Classe {kind - 1}" if on and kind else None,
            }
        groups = [k for k in self.t("pse_power") if self.number("pse_status", k) != 2]
        return {
            "supported": bool(self.t("pse_power")), "budget_watts": sum(self.number("pse_power", k) or 0 for k in groups), "used_watts": sum(self.number("pse_used", k) or 0 for k in groups),
            "fault": any(self.number("pse_status", k) == 3 for k in groups),
        }

    def optics(self, ports: dict[int, dict[str, Any]], sensors: list[dict[str, Any]]) -> None:
        modules = {}
        for kind in (9, 10):
            for e in self._entities(kind):
                model, serial = _text(self.row("ent_model", (e,))), _text(self.row("ent_serial", (e,)))
                if (model or serial) and (port := self.port_of(e)) is not None:
                    modules.setdefault(port, {"model": model or _text(self.row("ent_descr", (e,))), "serial": serial})
        levels: dict[int, dict[str, Any]] = defaultdict(lambda: {"tx_dbm": None, "rx_dbm": None, "temp_c": None, "states": []})
        for s in sensors:
            if s["port"] is None:
                continue
            name = s["name"].lower()
            field = "temp_c" if s["unit"] == "c" else ("tx_dbm" if re.search(r"transmit|\btx", name) else "rx_dbm" if re.search(r"receive|\brx", name) else None) if s["unit"] == "dbm" else None
            if field:
                levels[s["port"]][field] = s["value"]
                levels[s["port"]]["states"].append(s["state"])
        for port in modules.keys() | {p for p, v in levels.items() if v["rx_dbm"] is not None or v["tx_dbm"] is not None}:
            level = levels[port]
            state = _worst(level.pop("states"))
            ports[port]["sfp"] = {"present": True, "model": None, "serial": None, **modules.get(port, {}), **level, "status": "warn" if state in ("warn", "fault") else state}

    def lags(self) -> list[dict[str, Any]]:
        types = {i[0]: v for i, v in self.t("if_type").items()}
        members: dict[int, set[int]] = defaultdict(set)
        for (port, *_), lag in self.t("lag_attached").items():
            if lag and lag != port and lag in self.names:
                members[lag].add(port)
        for key in self.t("if_stack"):
            if len(key) == 2 and types.get(key[0]) == 161 and key[1] and types.get(key[1]) == 6:
                members[key[0]].add(key[1])
        out = []
        for lag in sorted(members):
            partner = self.row("lag_partner", (lag,))
            lacp = isinstance(partner, bytes) and any(partner)
            rows, active = [], False
            for port in sorted(members[lag]):
                bits = self.row("lag_state", (port,))
                state = bits[0] if isinstance(bits, bytes) and bits else 0
                up, admin = self.number("if_oper", (port,)) == 1, self.number("if_admin", (port,)) != 2
                active |= bool(state & 0x80)
                if not lacp:
                    joined, detail = up, "Sem LACP: conta só o link" if up else "Porta sem link"
                else:
                    joined = up and state & 0x1C == 0x1C  # in sync, collecting and distributing
                    detail = "Em sincronia" if joined else "Porta sem link" if not up else "O outro lado não responde LACP" if state & 0x03 else "Fora de sincronia"
                speed = self.number("if_speed", (port,))
                rows.append({"port": self.names.get(port), "speed_mbps": speed, "status": "bundled" if joined else "suspended" if admin else "disabled", "lacp_state": detail if admin else "Desligada na configuração"})
            good = [r for r in rows if r["status"] == "bundled"]
            out.append({
                "name": self.names[lag], "description": _text(self.row("if_alias", (lag,))), "protocol": "LACP" if lacp else "Sem LACP ativo", "mode": ("active" if active else "passive") if lacp else None,
                "status": "down" if not good else "degraded" if any(r["status"] == "suspended" for r in rows) else "ok", "aggregate_mbps": sum(r["speed_mbps"] or 0 for r in good), "members": rows,
            })
        return out

    def arp(self) -> list[dict[str, Any]]:
        out = []
        for key, mac in self.t("arp").items():
            if len(key) != 5 or not isinstance(mac, bytes) or len(mac) != 6 or not any(mac) or mac[0] & 1:
                continue
            name = self.names.get(key[0])
            vlan = re.fullmatch(r"(?:vlan|vl|ve)[\s\-]*(\d{1,4})", (name or "").lower())
            out.append({"ip_address": ".".join(map(str, key[1:])), "mac": mac.hex(), "interface": name, "vlan_id": int(vlan[1]) if vlan else None})
        return out


def _addresses(r: _Reading) -> list[dict[str, Any]]:
    out = []
    for key, mask in r.t("ip_mask").items():
        if len(key) == 4 and isinstance(mask, str):
            out.append({"address": ".".join(map(str, key)), "mask": mask, "interface": r.names.get(r.number("ip_index", key))})
    return out


def _counters(r: _Reading, port: int) -> Optional[dict[str, int]]:
    pairs = {"errors": ("in_errors", "out_errors"), "discards": ("in_discards", "out_discards"), "packets": ("in_packets", "out_packets")}
    values = {k: [v for n in names if (v := r.number(n, (port,))) is not None] for k, names in pairs.items()}
    return {k: sum(v) for k, v in values.items()} if values["errors"] or values["discards"] else None


def build(raw: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(what is stored for the switch, its ARP table)."""
    r = _Reading(raw)
    sensors = r.sensors()
    ports: dict[int, dict[str, Any]] = defaultdict(dict)
    system_uptime = raw["system"].get("uptime")
    for i, name in r.names.items():
        if not name or r.number("if_type", (i,)) not in (6, 117):  # Ethernet only
            continue
        changed = r.number("if_changed", (i,))
        ports[i] = {
            "counters": _counters(r, i),
            "changed_seconds": (system_uptime - changed) // 100 if changed and isinstance(system_uptime, int) and system_uptime >= changed else None,
        }
    poe = r.poe(ports)
    r.optics(ports, sensors)
    temperatures = r.temperatures(sensors)
    known = [t for t in temperatures if t["status"] != "unknown"]
    data = {
        **r.identity(), "temperatures": temperatures, "temperature_c": max((t["celsius"] for t in temperatures), default=None), "temp_status": _worst(t["status"] for t in known) if known else "unknown",
        "fans": r.fans(sensors), "power_supplies": r.supplies(), "poe": poe, "stack": r.stack(), "lags": r.lags(),
        "ports": [{"names": sorted({normalize_port_name(t) for t in (r.names[i], _text(r.row("if_descr", (i,)))) if t}), **v} for i, v in ports.items() if i in r.names],
        # ifIndex -> name, for the interfaces sFlow only numbers.
        "if_names": {str(i): name for i, name in r.names.items() if name},
        "addresses": _addresses(r),
        "failed": raw["failed"],
    }
    return data, r.arp()


def _growth(data: dict[str, Any], old: Optional[SwitchHardware], now: datetime) -> None:
    """Totals may be years old: what matters is how much they grew."""
    if old is None or not old.data or old.read_at is None:
        return
    hours = (now - old.read_at).total_seconds() / 3600
    before = {p["names"][0]: p.get("counters") for p in old.data.get("ports", []) if p["names"]}
    if hours < 0.1:
        # Two collections in a row: keep measuring from the older one.
        kept = {p["names"][0]: p.get("growth") for p in old.data.get("ports", []) if p["names"]}
        for p in data["ports"]:
            p["growth"] = kept.get(p["names"][0]) if p["names"] else None
        return
    for p in data["ports"]:
        a, b = before.get(p["names"][0]) if p["names"] else None, p["counters"]
        if a and b and all(b[k] >= a[k] for k in b):  # a smaller counter means a restart
            p["growth"] = {**{k: b[k] - a[k] for k in b}, "hours": round(hours, 1)}


def collect(sw: Switch, db: Db) -> bool:
    """Never raises: what comes by SSH does not depend on it."""
    now = datetime.utcnow()
    try:
        data, arp = build(read(access_of(sw), sw.vendor))
        old = db.get(SwitchHardware, sw.id)
        _growth(data, old, now)
        row = old or SwitchHardware(switch_id=sw.id)
        row.data, row.read_at, row.error, row.tried_at = data, now, None, now
        db.add(row)
        if "arp" not in data["failed"]:
            db.query(ArpEntry).filter(ArpEntry.switch_id == sw.id).delete()
            db.add_all(ArpEntry(switch_id=sw.id, read_at=now, **{**a, "interface": (a["interface"] or "")[:64] or None}) for a in arp)
        sw.serial_number = (data["serial_number"] or sw.serial_number or "")[:120] or None
        sw.os_version = (data["firmware_version"] or sw.os_version or "")[:120] or None
        sw.model = sw.model or (data["model"] or "")[:120] or None
        db.commit()
        return True
    except Exception as exc:
        db.rollback()
        row = db.get(SwitchHardware, sw.id) or SwitchHardware(switch_id=sw.id)
        # What was read before stays, with its date.
        row.error, row.tried_at = str(exc)[:500], now
        db.add(row)
        db.commit()
        log_event(level="warning", source="snmp", switch_id=sw.id, message=f"Falha na leitura SNMP de {sw.name} ({sw.ip_address}): {exc}")
        return False


def summary(data: dict[str, Any], arp: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What this switch offers, for the test in the registration."""
    ports = data["ports"]
    return [
        {"name": name, "count": count}
        for name, count in (
            ("Portas", len(ports)), ("Sensores de temperatura", len(data["temperatures"])), ("Ventoinhas", len(data["fans"])), ("Fontes", len(data["power_supplies"])),
            ("Portas com PoE", sum("poe" in p for p in ports)), ("Módulos SFP", sum("sfp" in p for p in ports)), ("Agregações (LAG)", len(data["lags"])), ("Tabela ARP", len(arp)),
        )
    ]


def shown(sw: Switch, row: Optional[SwitchHardware]) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """(hardware, link aggregations, what to add to each port by its name) for the screen."""
    if row is None or not row.data:
        return None, [], {}
    d = row.data
    peers = {normalize_port_name(p.name): p.uplink_remote_device for p in sw.ports if p.uplink_remote_device}
    speed = lambda mbps: "-" if not mbps else f"{mbps / 1000:g} Gbit/s" if mbps >= 1000 else f"{mbps} Mbit/s"  # noqa: E731
    lags = [
        {
            **{k: v for k, v in lag.items() if k != "aggregate_mbps"}, "aggregate_speed": speed(lag["aggregate_mbps"]),
            "remote_device": next((peers[n] for m in lag["members"] if (n := normalize_port_name(m["port"] or "")) in peers), None),
            "members": [{**m, "speed": speed(m["speed_mbps"])} for m in lag["members"]],
        }
        for lag in d["lags"]
    ]
    hardware = {k: v for k, v in d.items() if k not in ("ports", "lags", "stack", "if_names")}
    hardware |= {"source": "snmp", "read_at": row.read_at, "stack": {"enabled": bool(d["stack"]), "members": d["stack"]}}
    return hardware, lags, {name: {k: v for k, v in p.items() if k != "names"} for p in d["ports"] for name in p["names"]}
