"""Reads Linux and Windows from the inside over SSH, with an ordinary user.
The commands are the ones below and nothing else; none of them writes."""

import base64
import hashlib
import json
import re
import socket
from typing import Any, Optional

import paramiko

from app.remote import CHANGED, CertificateChanged, LoginError, RemoteError, integer, mapping, num, percent, rows, text
from app.servers.reading import VIRTUAL, Access, MachineData, Reading, addresses, macs, serial

TIMEOUT = 15
RUN_SECONDS = 60
MAX_OUTPUT = 4 * 1024 * 1024
# Interfaces that belong to containers and the like, not to the server.
_INNER = re.compile(r"^(lo|docker|br-|veth|virbr|vnet|cni|flannel|cali|tap|fwbr|fwln|fwpr|podman|kube)")

LINUX = r"""LC_ALL=C; export LC_ALL; PATH=$PATH:/usr/sbin:/sbin
s() { echo "@@$1"; }
s name; uname -n
s os; cat /etc/os-release 2>/dev/null
s kernel; uname -sr
s uptime; cat /proc/uptime
s cpus; grep -c '^processor' /proc/cpuinfo; grep -m1 -i 'model name' /proc/cpuinfo
s stat; grep '^cpu ' /proc/stat; sleep 1; grep '^cpu ' /proc/stat
s mem; cat /proc/meminfo
s disk; timeout 10 df -Pkl 2>/dev/null
s dmi; for f in sys_vendor product_name product_serial product_uuid; do echo "$f=$(cat /sys/class/dmi/id/$f 2>/dev/null)"; done
s cards; for i in /sys/class/net/*; do [ -e "$i/device" ] && echo "$(basename "$i") $(cat "$i/address")"; done
s ip; ip -o addr show scope global 2>/dev/null
s services; timeout 10 systemctl list-units --type=service --state=running --no-legend --plain --no-pager 2>/dev/null
s ports; ss -Hltn 2>/dev/null
s end"""

WINDOWS = r"""$ErrorActionPreference='SilentlyContinue';$ProgressPreference='SilentlyContinue'
function c($n){Get-CimInstance $n}
$o=c Win32_OperatingSystem;$s=c Win32_ComputerSystem;$n=[DateTime]::Now
$r=@{name=$s.Name;domain=$s.Domain;vendor=$s.Manufacturer;model=$s.Model;cpus=$s.NumberOfLogicalProcessors;os=$o.Caption;ver=$o.Version;total=$o.TotalVisibleMemorySize;free=$o.FreePhysicalMemory
up=[int64]($n-$o.LastBootUpTime).TotalSeconds;serial=(c Win32_BIOS).SerialNumber;uuid=(c Win32_ComputerSystemProduct).UUID
cpu=@(c Win32_Processor|%{@{n=$_.Name;l=$_.LoadPercentage}})
disks=@(c Win32_LogicalDisk|?{$_.DriveType -eq 3}|%{@{n=$_.DeviceID;t=$_.Size;f=$_.FreeSpace}})
nics=@(c Win32_NetworkAdapterConfiguration|?{$_.IPEnabled}|%{@{m=$_.MACAddress;i=@($_.IPAddress)}})
svc=@(Get-Service|?{$_.Status -eq 'Running'}|%{$_.DisplayName})
ports=@(Get-NetTCPConnection -State Listen|%{$_.LocalPort}|sort -Unique)
apps=@(Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*|?{$_.DisplayName}|%{($_.DisplayName+' '+$_.DisplayVersion).Trim()}|sort -Unique)}
'@@'+[Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($r|ConvertTo-Json -Depth 4 -Compress)))+'@@'"""


def encoded(script: str) -> str:
    return "powershell -NoProfile -NonInteractive -EncodedCommand " + base64.b64encode(script.encode("utf-16-le")).decode()


class _Pin(paramiko.MissingHostKeyPolicy):
    """Runs before the password is sent."""

    def __init__(self, expected: Optional[str]):
        self.expected, self.seen = expected, ""

    def missing_host_key(self, client, hostname, key) -> None:
        self.seen = hashlib.sha256(key.asbytes()).hexdigest()
        if self.expected and self.seen != self.expected:
            raise CertificateChanged(CHANGED.replace("O certificado", "O certificado (chave SSH do servidor)"))


def run(access: Access, command: str) -> tuple[str, str]:
    """(output, fingerprint of the server)"""
    pin, client = _Pin(access.fingerprint), paramiko.SSHClient()
    client.set_missing_host_key_policy(pin)
    try:
        client.connect(access.host, access.port, access.username, access.password, timeout=TIMEOUT, banner_timeout=TIMEOUT, auth_timeout=TIMEOUT, allow_agent=False, look_for_keys=False)
        _, out, _ = client.exec_command(command, timeout=RUN_SECONDS)
        data = out.read(MAX_OUTPUT)
        return data.decode("utf-8", "replace").replace("\x00", ""), pin.seen
    except RemoteError:
        raise
    except paramiko.AuthenticationException as exc:
        raise LoginError("Usuário ou senha recusados pelo servidor.") from exc
    except (paramiko.SSHException, EOFError) as exc:
        raise RemoteError("O servidor não concluiu a conversa por SSH. Confira se a porta é a do SSH.") from exc
    except (socket.timeout, TimeoutError) as exc:
        raise RemoteError("O servidor não respondeu a tempo.") from exc
    except OSError as exc:
        raise RemoteError("Sem conexão com o SSH do servidor. Confira o endereço, a porta e o firewall.") from exc
    finally:
        client.close()


def _busy(lines: list[str]) -> Optional[float]:
    """From two readings of /proc/stat, one second apart."""
    both = [[int(v) for v in line.split()[1:9] if v.isdigit()] for line in lines[:2]]
    if len(both) < 2 or min(map(len, both)) < 5:
        return None
    delta = [b - a for a, b in zip(*both)]
    return percent(max(0, sum(delta) - delta[3] - delta[4]), sum(delta)) if sum(delta) > 0 else None


def parse_linux(output: str) -> MachineData:
    parts: dict[str, list[str]] = {}
    current: list[str] = []
    for line in output.splitlines():
        if re.fullmatch(r"@@[a-z]+", line):
            current = parts.setdefault(line[2:], [])
        else:
            current.append(line)
    if "end" not in parts or not parts.get("uptime"):
        raise RemoteError("O servidor não respondeu como um Linux.")
    first = lambda name: next(iter(parts.get(name, [])), "")  # noqa: E731
    release = {k: v.strip().strip('"') for k, _, v in (line.partition("=") for line in parts.get("os", []))}
    memory = {k: integer(v.split()[0]) for k, _, v in (line.partition(":") for line in parts.get("mem", [])) if v.split()}
    dmi = {k: v for k, _, v in (line.partition("=") for line in parts.get("dmi", []))}
    total, free = memory.get("MemTotal"), memory.get("MemAvailable")
    maker, product = text(dmi.get("sys_vendor")), text(dmi.get("product_name"))
    model = next((line.partition(":")[2] for line in parts.get("cpus", []) if ":" in line), None)
    cards = [line.split() for line in parts.get("cards", [])]
    out = MachineData(
        key="self", kind="server", name=text(first("name")) or "servidor", hostname=text(first("name")), state="on", os=text(release.get("PRETTY_NAME")) or text(release.get("NAME")), kernel=text(first("kernel")),
        manufacturer=maker, model=product, serial=serial(dmi.get("product_serial")), uuid=text(dmi.get("product_uuid"), 64), virtual=bool(VIRTUAL.search(f"{maker} {product}")) if maker or product else None,
        cpu_model=text(model), cpu_count=integer(first("cpus"), 1), cpu_pct=_busy(parts.get("stat", [])), uptime=integer(first("uptime").split(" ")[0]),
        mem_total=total * 1024 if total else None, mem_used=(total - free) * 1024 if total and free is not None else None, macs=macs(c[1] for c in cards if len(c) == 2),
    )
    for line in parts.get("disk", [])[1:]:
        f = line.split(None, 5)
        if len(f) == 6 and f[0].startswith("/dev/") and not f[0].startswith("/dev/loop") and integer(f[1], 1) and not any(d["device"] == f[0] for d in out.disks):
            # Used plus available: what is reserved for root is not free.
            used, left = integer(f[2]) or 0, integer(f[3]) or 0
            out.disks.append({"device": f[0], "name": f[5], "total": (used + left) * 1024, "used": used * 1024})
    out.disks = [{k: d[k] for k in ("name", "total", "used")} for d in out.disks]
    found = [line.split() for line in parts.get("ip", [])]
    out.ips = addresses(f[3] for f in found if len(f) > 3 and f[2] in ("inet", "inet6") and not _INNER.match(f[1]))
    out.services = sorted({f[0].removesuffix(".service") for line in parts.get("services", []) if (f := line.split()) and f[0].endswith(".service")})[:300]
    out.ports = sorted({p for line in parts.get("ports", []) if len(f := line.split()) > 3 and not f[3].startswith(("127.", "[::1]")) and (p := integer(f[3].rsplit(":", 1)[-1], 1, 65535))})
    return out


def _list(value: Any) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def parse_windows(output: str) -> MachineData:
    m = re.search(r"@@([A-Za-z0-9+/=\s]+)@@", output)
    try:
        d = mapping(json.loads(base64.b64decode(m.group(1)))) if m else {}
    except ValueError:
        d = {}
    if not text(d.get("os")):
        raise RemoteError("O servidor não respondeu como um Windows, ou o usuário não pode consultar o sistema.")
    total, free = integer(d.get("total"), 1), integer(d.get("free"))
    maker, product, cpus = text(d.get("vendor")), text(d.get("model")), rows(_list(d.get("cpu")))
    loads = [v for c in cpus if (v := num(c.get("l"), 0, 100)) is not None]
    name, domain = text(d.get("name")), text(d.get("domain"))
    nics = rows(_list(d.get("nics")))
    return MachineData(
        key="self", kind="server", name=name or "servidor", hostname=f"{name}.{domain}" if name and domain and "." in domain else name, state="on", os=(text(d["os"]) or "").replace("Microsoft ", ""), kernel=text(d.get("ver")),
        manufacturer=maker, model=product, serial=serial(d.get("serial")), uuid=text(d.get("uuid"), 64), virtual=bool(VIRTUAL.search(f"{maker} {product}")) if maker or product else None,
        cpu_model=text(cpus[0].get("n")) if cpus else None, cpu_count=integer(d.get("cpus"), 1), cpu_pct=round(sum(loads) / len(loads), 1) if loads else None, uptime=integer(d.get("up")),
        mem_total=total * 1024 if total else None, mem_used=(total - free) * 1024 if total and free is not None else None,
        macs=macs(n.get("m") for n in nics), ips=addresses(i for n in nics for i in _list(n.get("i"))),
        disks=[{"name": text(x.get("n")) or "?", "total": t, "used": t - f if (f := integer(x.get("f"))) is not None and f <= t else None} for x in rows(_list(d.get("disks"))) if (t := integer(x.get("t"), 1))],
        services=[s for v in _list(d.get("svc")) if (s := text(v))][:300], ports=[p for v in _list(d.get("ports")) if (p := integer(v, 1, 65535))], programs=[s for v in _list(d.get("apps")) if (s := text(v, 200))][:500],
    )


def read_linux(access: Access) -> Reading:
    output, seen = run(access, LINUX)
    machine = parse_linux(output)
    return Reading(fingerprint=seen, version=machine.kernel[:32] if machine.kernel else None, machines=[machine])


def read_windows(access: Access) -> Reading:
    output, seen = run(access, encoded(WINDOWS))
    machine = parse_windows(output)
    missing = [] if machine.services else ["O Windows não deixou este usuário listar os serviços. O resto foi lido."]
    return Reading(fingerprint=seen, version=machine.kernel, machines=[machine], warnings=missing)
