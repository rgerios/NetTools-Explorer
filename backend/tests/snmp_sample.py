"""A made-up Cisco switch, as the tables an SNMP agent serves: (oid, type, value)."""

IF, IFX, ENT = "1.3.6.1.2.1.2.2.1.", "1.3.6.1.2.1.31.1.1.1.", "1.3.6.1.2.1.47.1.1.1.1."
CS, ENV, POE, LAG = "1.3.6.1.4.1.9.9.91.1.", "1.3.6.1.4.1.9.9.13.1.", "1.3.6.1.4.1.9.9.402.1.2.1.", "1.2.840.10006.300.43.1."


def rows(errors: int = 5) -> list[tuple[str, str, object]]:
    out = []
    add = lambda o, kind, value: out.append((o, kind, value))  # noqa: E731
    #        index: name, long name, type, oper, Mbit/s
    ports = {
        1: ("Gi1/0/1", "GigabitEthernet1/0/1", 6, 1, 1000), 2: ("Gi1/0/2", "GigabitEthernet1/0/2", 6, 2, 1000),
        3: ("Te1/1/1", "TenGigabitEthernet1/1/1", 6, 1, 10000), 4: ("Te1/1/2", "TenGigabitEthernet1/1/2", 6, 2, 10000),
        50: ("Po1", "Port-channel1", 161, 1, 10000), 60: ("Vl10", "Vlan10", 53, 1, 1000),
    }
    for i, (name, long, kind, oper, speed) in ports.items():
        for column, t, v in ((2, "string", long), (3, "integer", kind), (7, "integer", 1), (8, "integer", oper), (9, "timeticks", 600000), (13, "counter", 0), (14, "counter", errors if i == 3 else 0), (19, "counter", 0), (20, "counter", 0)):
            add(f"{IF}{column}.{i}", t, v)
        for column, t, v in ((1, "string", name), (7, "counter64", errors * 1000), (11, "counter64", 0), (15, "gauge", speed), (18, "string", "Core" if i == 50 else "")):
            add(f"{IFX}{column}.{i}", t, v)
    #          index: description, parent, class, name, software, serial, model
    entities = {
        1: ("C9300", 0, 3, "Switch 1", "17.9.4", "FOC0000TEST", "C9300-24P"), 10: ("Temp", 1, 8, "Inlet Temp Sensor", "", "", ""),
        20: ("GigabitEthernet1/0/1", 1, 10, "Gi1/0/1", "", "", ""), 30: ("SFP-10G-LR", 31, 9, "TenGigabitEthernet1/1/1", "", "SFP00001", "SFP-10G-LR"),
        31: ("Uplink bay", 1, 5, "Bay 1", "", "", ""), 32: ("Rx", 30, 8, "Te1/1/1 Receive Power Sensor", "", "", ""),
        33: ("Tx", 30, 8, "Te1/1/1 Transmit Power Sensor", "", "", ""), 34: ("T", 30, 8, "Te1/1/1 Module Temperature Sensor", "", "", ""),
    }
    for i, (descr, parent, kind, name, software, serial, model) in entities.items():
        for column, t, v in ((2, "string", descr), (4, "integer", parent), (5, "integer", kind), (7, "string", name), (10, "string", software), (11, "string", serial), (13, "string", model)):
            add(f"{ENT}{column}.{i}", t, v)
    add("1.3.6.1.2.1.47.1.3.2.1.2.20.0", "objectid", ".1.3.6.1.2.1.2.2.1.1.1")
    #          index: type, scale, precision, value
    for i, (kind, scale, precision, value) in {10: (8, 9, 0, 34), 32: (14, 9, 1, -271), 33: (14, 9, 1, -22), 34: (8, 9, 1, 415)}.items():
        for column, v in enumerate((kind, scale, precision, value, 1), 1):
            add(f"{CS}1.1.1.{column}.{i}", "integer", v)
    for entity, severity, reached in ((32, 20, 1), (33, 20, 2), (34, 10, 2), (10, 20, 2)):
        add(f"{CS}2.1.1.2.{entity}.1", "integer", severity)
        add(f"{CS}2.1.1.5.{entity}.1", "integer", reached)
    for table, names in ((4, ("Fan 1", 1)), (5, ("PSU A", 1))):
        add(f"{ENV}{table}.1.2.1", "string", names[0])
        add(f"{ENV}{table}.1.3.1", "integer", names[1])
    add(f"{ENV}5.1.2.2", "string", "PSU B")
    add(f"{ENV}5.1.3.2", "integer", 6)
    for port, detection in ((1, 3), (2, 2)):
        for column, v in ((3, 1), (6, detection), (10, 4)):
            add(f"1.3.6.1.2.1.105.1.1.1.{column}.1.{port}", "integer", v)
        add(f"{POE}6.1.{port}", "gauge", 30000)
        add(f"{POE}9.1.{port}", "gauge", 6400 if port == 1 else 0)
        add(f"{POE}11.1.{port}", "integer", 20 if port == 1 else 0)
    for column, v in ((2, 370), (3, 1), (4, 320)):
        add(f"1.3.6.1.2.1.105.1.3.1.1.{column}.1", "gauge" if column != 3 else "integer", v)
    add(f"{LAG}1.1.1.8.50", "octet", "0011223344 55".replace(" ", ""))
    for port, state in ((3, "3D"), (4, "45")):
        add(f"{LAG}2.1.1.13.{port}", "integer", 50)
        add(f"{LAG}2.1.1.21.{port}", "octet", state)
    for ip, mac in (("10.1.10.5", "00AABBCCDD01"), ("10.1.10.6", "00AABBCCDD02")):
        add(f"1.3.6.1.2.1.4.22.1.2.60.{ip}", "octet", mac)
    return sorted(out, key=lambda r: [int(p) for p in r[0].split(".")])


def raw(errors: int = 5, uptime: int = 8_640_000) -> dict:
    """The same, as app.collectors.hardware.read() gives it."""
    from app.collectors.hardware import CISCO, TABLES
    from app.collectors.snmp import oid

    plain = {}
    for o, kind, value in rows(errors):
        plain[oid(o)] = value.encode() if kind == "string" else bytes.fromhex(value) if kind == "octet" else oid(value.strip(".")) if kind == "objectid" else value
    tables = {name: {o[len(b):]: v for o, v in plain.items() if o[: len(b)] == b} for name, base in {**TABLES, **CISCO}.items() if (b := oid(base))}
    return {"system": {"descr": b"Cisco IOS Software, Version 17.9.4, RELEASE", "uptime": uptime, "name": b"SW-1", "engine_time": uptime // 100 + 5}, "failed": [], **tables}
