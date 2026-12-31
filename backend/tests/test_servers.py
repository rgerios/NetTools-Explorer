"""Servers, virtual machines and scans, against small servers that speak HTTPS and SSH here."""

import base64
import json
import socket
import ssl
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_wifi import certificate

from app.collectors.snmp import oid
from app.remote import CertificateChanged, LoginError, RemoteError
from app.servers import proxmox, redfish, snmp, ssh, vmware
from app.servers.eol import end_of_support
from app.servers.reading import Access, MachineData, Reading, StorageData
from app.servers.view import from_note

GB = 2**30


class Https:
    """`answer(method, path, headers, body)` gives (status, content[, headers])."""

    def __init__(self, folder, answer, name="um"):
        fake, self.seen = self, []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _do(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                fake.seen.append((self.command, self.path, dict(self.headers), body))
                status, content, *more = answer(self.command, self.path, self.headers, body)
                data = content.encode() if isinstance(content, str) else json.dumps(content).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                for k, v in more[0] if more else ():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _do

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate(folder, name))
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def access(self, **kw):
        return Access(**{"host": "127.0.0.1", "port": self.port, "username": "leitura", "password": "certa"} | kw)


# --- Proxmox ---

PVE = {
    "/version": {"version": "8.2.4"},
    "/cluster/status": [{"type": "cluster", "name": "dc1"}, {"type": "node", "name": "pve1"}],
    "/cluster/resources": [
        {"type": "node", "node": "pve1", "status": "online", "cpu": 0.25, "maxcpu": 16, "mem": 32 * GB, "maxmem": 64 * GB, "disk": 10 * GB, "maxdisk": 100 * GB, "uptime": 9000},
        {"type": "node", "node": "pve2", "status": "offline"},
        {"type": "qemu", "vmid": 100, "node": "pve1", "name": "erp", "status": "running", "cpu": 0.5, "maxcpu": 4, "mem": 2 * GB, "maxmem": 8 * GB, "uptime": 500, "template": 0},
        {"type": "qemu", "vmid": 900, "node": "pve1", "name": "modelo", "status": "stopped", "template": 1},
        {"type": "lxc", "vmid": 200, "node": "pve1", "name": "dns", "status": "running", "maxcpu": 1, "maxmem": GB, "mem": GB // 2, "maxdisk": 8 * GB, "disk": GB},
        {"type": "storage", "storage": "local", "node": "pve1", "status": "available", "plugintype": "dir", "disk": 90, "maxdisk": 100, "shared": 0},
        {"type": "storage", "storage": "nfs", "node": "pve1", "status": "available", "plugintype": "nfs", "disk": 1, "maxdisk": 100, "shared": 1},
        {"type": "storage", "storage": "nfs", "node": "pve2", "status": "unknown", "plugintype": "nfs", "shared": 1},
    ],
    "/nodes/pve1/status": {"pveversion": "pve-manager/8.2.4/abc", "cpuinfo": {"model": "Xeon"}, "current-kernel": {"release": "6.8.8-2-pve"}},
    "/nodes/pve1/network": [{"iface": "vmbr0", "address": "10.0.0.11"}],
    "/nodes/pve1/qemu/100/config": {"net0": "virtio=BC:24:11:00:00:01,bridge=vmbr0,tag=10", "agent": "1", "ostype": "l26", "description": "Aplicação: ERP\nResponsável: Ana\nSetores: Financeiro"},
    "/nodes/pve1/qemu/100/agent/network-get-interfaces": {"result": [{"name": "lo", "ip-addresses": [{"ip-address": "127.0.0.1"}]}, {"name": "eth0", "ip-addresses": [{"ip-address": "10.0.10.5"}, {"ip-address": "fe80::1"}]}, {"name": "docker0", "ip-addresses": [{"ip-address": "172.17.0.1"}]}]},
    "/nodes/pve1/qemu/100/agent/get-osinfo": {"result": {"pretty-name": "Debian GNU/Linux 12 (bookworm)", "kernel-release": "6.1.0"}},
    "/nodes/pve1/qemu/100/agent/get-host-name": {"result": {"host-name": "erp.interno"}},
    "/nodes/pve1/qemu/100/agent/get-fsinfo": {"result": [{"mountpoint": "/", "total-bytes": 100, "used-bytes": 40}]},
    "/nodes/pve1/qemu/100/snapshot": [{"name": "antes", "snaptime": 1700000000}, {"name": "current"}],
    "/nodes/pve1/lxc/200/config": {"net0": "name=eth0,hwaddr=BC:24:11:00:00:02,ip=dhcp", "ostype": "debian"},
    "/nodes/pve1/lxc/200/interfaces": [{"name": "lo", "inet": "127.0.0.1/8"}, {"name": "eth0", "inet": "10.0.10.6/24"}],
    "/nodes/pve1/lxc/200/snapshot": [{"name": "current"}],
    "/access/permissions": {"/": {"VM.Audit": 1, "Sys.Audit": 1, "Datastore.Audit": 1}},
}


def pve(tables=PVE, denied=()):
    def answer(method, path, headers, body):
        if headers["Authorization"] != "PVEAPIToken=leitura@pam!dc=certa":
            return 401, "no"
        path = path.removeprefix("/api2/json")
        if path in denied:
            return 403, "no"
        return (200, {"data": tables[path]}) if path in tables else (500, {"data": None})

    return answer


def test_proxmox(tmp_path):
    fake = Https(tmp_path, pve())
    r = proxmox.read(fake.access(username="leitura@pam!dc"))
    assert {s[0] for s in fake.seen} == {"GET"} and r.read_only is True and r.warnings == [] and r.version == "8.2.4"
    by = {m.name: m for m in r.machines}
    assert set(by) == {"pve1", "pve2", "erp", "dns"}
    host, vm, ct = by["pve1"], by["erp"], by["dns"]
    assert (host.os, host.cluster, host.cpu_pct, host.ips, by["pve2"].state) == ("Proxmox VE 8.2.4", "dc1", 25.0, ["10.0.0.11"], "off")
    assert (vm.parent_key, vm.os, vm.hostname, vm.macs, vm.ips, vm.cpu_pct, vm.guest_tools) == (host.key, "Debian GNU/Linux 12 (bookworm)", "erp.interno", ["bc2411000001"], ["10.0.10.5"], 50.0, "running")
    assert vm.disks == [{"name": "/", "total": 100, "used": 40}] and vm.snapshots == [{"name": "antes", "at": "2023-11-14T22:13:20"}]
    assert (ct.kind, ct.ips, ct.os, ct.macs) == ("container", ["10.0.10.6"], "Debian", ["bc2411000002"])
    assert [(s.name, s.used, s.available) for s in r.storages] == [("local (pve1)", 90, True), ("nfs", 1, True)]


def test_proxmox_refusals(tmp_path):
    with pytest.raises(LoginError):
        proxmox.read(Https(tmp_path, pve()).access(username="leitura@pam!dc", password="errada"))
    r = proxmox.read(Https(tmp_path, pve(denied=("/nodes/pve1/qemu/100/agent/network-get-interfaces",))).access(username="leitura@pam!dc"))
    assert r.warnings and next(m for m in r.machines if m.name == "erp").guest_tools == "stopped"
    r = proxmox.read(Https(tmp_path, pve(PVE | {"/access/permissions": {"/": {"VM.PowerMgmt": 1}}})).access(username="leitura@pam!dc"))
    assert r.read_only is False
    with pytest.raises(RemoteError, match="não enxerga nada"):
        proxmox.read(Https(tmp_path, pve(PVE | {"/cluster/resources": []})).access(username="leitura@pam!dc"))


# --- VMware ---


def soap(inner, status=200, headers=()):
    return status, f'<?xml version="1.0"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><soapenv:Body>{inner}</soapenv:Body></soapenv:Envelope>', headers


def props(kind, ref, **values):
    names = lambda k: k.replace("__", ".")  # noqa: E731
    return f'<objects><obj type="{kind}">{ref}</obj>' + "".join(f"<propSet><name>{names(k)}</name><val>{v}</val></propSet>" for k, v in values.items()) + "</objects>"


HOST = props(
    "HostSystem", "host-1", name="esx1.interno", parent="domain-c1", summary__hardware="<vendor>Dell Inc.</vendor><model>PowerEdge R750</model><uuid>4c4c4544-0001</uuid><cpuModel>Xeon Gold</cpuModel><numCpuCores>10</numCpuCores><numCpuThreads>20</numCpuThreads><cpuMhz>2000</cpuMhz><memorySize>137438953472</memorySize>",
    summary__quickStats="<overallCpuUsage>5000</overallCpuUsage><overallMemoryUsage>65536</overallMemoryUsage><uptime>777</uptime>", summary__runtime="<connectionState>connected</connectionState><powerState>poweredOn</powerState><inMaintenanceMode>false</inMaintenanceMode>",
    summary__overallStatus="green", config__product="<fullName>VMware ESXi 7.0.3 build-1</fullName><build>1</build>", hardware__systemInfo="<serialNumber>ABC1234</serialNumber>",
    config__network__vnic="<HostVirtualNic><spec><ip><ipAddress>10.0.0.21</ipAddress></ip><mac>00:50:56:00:00:21</mac></spec></HostVirtualNic>",
)
VM = props(
    "VirtualMachine", "vm-9", name="SRV &amp; Banco", config__template="false", config__annotation="Dono: Beto", config__uuid="42000000-1111-2222-3333-444455556666", runtime__host="host-1", runtime__powerState="poweredOn",
    config__hardware="<numCPU>4</numCPU><memoryMB>8192</memoryMB><device><key>200</key></device><device><key>4000</key><macAddress>00:50:56:aa:bb:01</macAddress></device>",
    summary__quickStats="<overallCpuUsage>800</overallCpuUsage><guestMemoryUsage>4096</guestMemoryUsage><uptimeSeconds>60</uptimeSeconds>", summary__runtime__maxCpuUsage="8000", guest__hostName="banco", guest__guestFullName="Microsoft Windows Server 2012 (64-bit)",
    guest__net="<GuestNicInfo><ipAddress>10.0.10.9</ipAddress><ipAddress>fe80::9</ipAddress><macAddress>00:50:56:aa:bb:01</macAddress></GuestNicInfo>", guest__disk="<GuestDiskInfo><diskPath>C:\\</diskPath><capacity>1000</capacity><freeSpace>100</freeSpace></GuestDiskInfo>",
    guest__toolsRunningStatus="guestToolsRunning", snapshot="<rootSnapshotList><name>a</name><createTime>2024-01-01T10:00:00-03:00</createTime><childSnapshotList><name>b</name><createTime>2024-02-01T10:00:00Z</createTime></childSnapshotList></rootSnapshotList>",
)


def vsphere(password="certa", seen=None):
    def answer(method, path, headers, body):
        if path == "/sdk/vimServiceVersions.xml":
            return 200, '<namespaces version="1.0"><namespace><name>urn:vim25</name><version>8.0.2.0</version></namespace></namespaces>'
        if "<RetrieveServiceContent" in body:
            return soap("<R xmlns='urn:vim25'><returnval><rootFolder type='Folder'>group-d1</rootFolder><propertyCollector>pc</propertyCollector><viewManager>vmgr</viewManager><about><version>8.0.2</version><build>99</build></about><sessionManager>smgr</sessionManager></returnval></R>")
        if "<Login " in body:
            if f"<password>{password}</password>" not in body:
                return soap("<soapenv:Fault><faultstring>Cannot complete login</faultstring><detail><InvalidLoginFault xmlns='urn:vim25'/></detail></soapenv:Fault>", 500)
            return soap("<R xmlns='urn:vim25'><returnval><key>k</key></returnval></R>", 200, [("Set-Cookie", 'vmware_soap_session="s1"; Path=/; HttpOnly')])
        if headers["Cookie"] != 'vmware_soap_session="s1"':
            return soap("<soapenv:Fault><faultstring>x</faultstring><detail><NotAuthenticatedFault xmlns='urn:vim25'/></detail></soapenv:Fault>", 500)
        if "<CreateContainerView" in body:
            return soap("<R xmlns='urn:vim25'><returnval type='ContainerView'>view-1</returnval></R>")
        if "<RetrievePropertiesEx" in body:
            return soap(f"<R xmlns='urn:vim25'><returnval><token>mais</token>{props('ClusterComputeResource', 'domain-c1', name='Produção')}{HOST}</returnval></R>")
        if "<ContinueRetrievePropertiesEx" in body and "<token>mais</token>" in body:
            store = props("Datastore", "datastore-1", summary="<name>SSD</name><capacity>1000</capacity><freeSpace>30</freeSpace><accessible>true</accessible><multipleHostAccess>true</multipleHostAccess><type>VMFS</type>")
            return soap(f"<R xmlns='urn:vim25'><returnval>{VM}{props('VirtualMachine', 'vm-10', name='modelo', config__template='true')}{store}</returnval></R>")
        return soap("<R xmlns='urn:vim25'/>")

    return answer


def test_vmware(tmp_path):
    fake = Https(tmp_path, vsphere("a<b"))
    with pytest.raises(LoginError):
        vmware.read(fake.access())
    fake.seen.clear()
    fake = Https(tmp_path, vsphere("a&lt;b"))
    r = vmware.read(fake.access(password="a<b"))
    said = [b for _, _, _, b in fake.seen]
    assert "<Logout" in said[-1] and fake.seen[-1][2]["SOAPAction"] == '"urn:vim25/8.0.2.0"' and r.version == "8.0.2 99"
    host, vm = r.machines
    assert (host.cluster, host.serial, host.cpu_pct, host.mem_used, host.ips, host.state, host.health) == ("Produção", "ABC1234", 25.0, 64 * GB, ["10.0.0.21"], "on", "ok")
    assert (vm.name, vm.parent_key, vm.cpu_pct, vm.mem_used, vm.macs, vm.ips, vm.guest_tools, vm.annotation) == ("SRV & Banco", "host-1", 10.0, 4 * GB, ["005056aabb01"], ["10.0.10.9"], "running", "Dono: Beto")
    assert vm.disks == [{"name": "C:\\", "total": 1000, "used": 900}] and [s["at"] for s in vm.snapshots] == ["2024-01-01T13:00:00", "2024-02-01T10:00:00"]
    assert (r.storages[0].name, r.storages[0].used, r.storages[0].shared) == ("SSD", 970, True)


# --- Redfish ---

RF = {
    "/redfish/v1/": {"RedfishVersion": "1.17", "Systems": {"@odata.id": "/redfish/v1/Systems"}, "Chassis": {"@odata.id": "/redfish/v1/Chassis"}, "Managers": {"@odata.id": "/redfish/v1/Managers"}},
    "/redfish/v1/Systems": {"Members": [{"@odata.id": "/redfish/v1/Systems/1"}]},
    "/redfish/v1/Systems/1": {
        "Id": "1", "Manufacturer": "Dell Inc.", "Model": "PowerEdge R750", "SerialNumber": "CNPLACA1", "SKU": "ABC1234", "BiosVersion": "1.9", "PowerState": "On", "Status": {"HealthRollup": "Warning"}, "MemorySummary": {"TotalSystemMemoryGiB": 128},
        "Storage": {"@odata.id": "/redfish/v1/Systems/1/Storage"}, "EthernetInterfaces": {"@odata.id": "https://outro.exemplo/redfish/v1/x"},
    },
    "/redfish/v1/Systems/1/Storage": {"Members": [{"@odata.id": "/redfish/v1/Systems/1/Storage/R"}]},
    "/redfish/v1/Systems/1/Storage/R": {"Id": "R", "Name": "RAID", "Drives": [{"@odata.id": "/redfish/v1/D/0"}]},
    "/redfish/v1/D/0": {"Name": "Disco 0", "CapacityBytes": 960e9, "MediaType": "SSD", "Status": {"Health": "Critical"}},
    "/redfish/v1/Chassis": {"Members": [{"@odata.id": "/redfish/v1/Chassis/1"}]},
    "/redfish/v1/Chassis/1": {"Id": "1", "Name": "c", "Thermal": {"@odata.id": "/redfish/v1/Chassis/1/Thermal"}, "Power": {"@odata.id": "/redfish/v1/Chassis/1/Power"}},
    "/redfish/v1/Chassis/1/Thermal": {"Temperatures": [{"Name": "Entrada", "ReadingCelsius": 22, "Status": {"Health": "OK"}}], "Fans": [{"Name": "Fan 1", "Reading": 4000, "ReadingUnits": "RPM", "Status": {"Health": "OK"}}]},
    "/redfish/v1/Chassis/1/Power": {"PowerSupplies": [{"Name": "PSU 1", "PowerCapacityWatts": 800, "Status": {"Health": "OK"}}, {"Name": "PSU 2", "Status": {"State": "Absent"}}], "PowerControl": [{"PowerConsumedWatts": 210}]},
    "/redfish/v1/Managers": {"Members": [{"@odata.id": "/redfish/v1/Managers/1"}]}, "/redfish/v1/Managers/1": {"Id": "1", "Name": "iDRAC", "FirmwareVersion": "7.00"},
}


def rf(method, path, headers, body):
    if path != "/redfish/v1/" and headers["Authorization"] != "Basic " + base64.b64encode(b"leitura:certa").decode():
        return 401, {}
    return (200, RF[path]) if path in RF else (404, {})


def test_redfish(tmp_path):
    fake = Https(tmp_path, rf)
    assert redfish.identify("127.0.0.1", fake.port) and "Authorization" not in fake.seen[-1][2]
    r = redfish.read(fake.access())
    (m,) = r.machines
    assert (m.serial, m.health, m.virtual, m.mem_total, m.state) == ("ABC1234", "warn", False, 128 * GB, "on")  # the service tag, not the board
    assert {(p["group"], p["name"], p["state"], p["value"]) for p in m.parts} >= {("Fonte", "PSU 1", "ok", "800 W"), ("Disco", "Disco 0", "fault", "960 GB SSD"), ("Temperatura", "Entrada", "ok", "22 °C"), ("Energia", "Consumo", "ok", "210 W")}
    assert not any(p["name"] == "PSU 2" for p in m.parts) and {s[0] for s in fake.seen} == {"GET"}
    fake.seen.clear()
    with pytest.raises(LoginError):
        redfish.read(fake.access(password="errada"))
    assert len(fake.seen) == 2  # one refused login, not one for each table


# --- SSH ---

LINUX = """@@name
web01
@@os
PRETTY_NAME="Ubuntu 20.04.6 LTS"
@@kernel
Linux 5.4.0
@@uptime
86400.10 1.0
@@cpus
4
model name	: Intel Xeon
@@stat
cpu  100 0 100 800 0 0 0 0 0 0
cpu  150 0 150 900 0 0 0 0 0 0
@@mem
MemTotal:        8000 kB
MemAvailable:    2000 kB
@@disk
Filesystem 1024-blocks Used Available Capacity Mounted on
/dev/sda1 1000 500 400 56% /
/dev/sda1 1000 500 400 56% /outra
/dev/sdb1 100 97 3 97% /dados com espaco
tmpfs 10 0 10 0% /run
@@dmi
sys_vendor=VMware, Inc.
product_name=VMware Virtual Platform
product_serial=
product_uuid=
@@cards
ens192 00:50:56:aa:bb:01
@@ip
2: ens192    inet 10.0.10.9/24 brd 10.0.10.255 scope global ens192
3: docker0    inet 172.17.0.1/16 scope global docker0
@@services
nginx.service loaded active running A web server
ssh.service loaded active running OpenBSD
@@ports
LISTEN 0 511 0.0.0.0:80 0.0.0.0:*
LISTEN 0 511 127.0.0.1:5432 0.0.0.0:*
LISTEN 0 511 [::]:22 [::]:*
@@end
"""


class Ssh:
    def __init__(self, output=LINUX, password="certa", version="SSH-2.0-OpenSSH_9.6"):
        import paramiko

        fake = self
        self.key, self.tries, self.commands = paramiko.RSAKey.generate(2048), [], []

        class Server(paramiko.ServerInterface):
            def get_allowed_auths(self, username):
                return "password"

            def check_auth_password(self, username, given):
                fake.tries.append((username, given))
                return paramiko.AUTH_SUCCESSFUL if given == password else paramiko.AUTH_FAILED

            def check_channel_request(self, kind, chanid):
                return paramiko.OPEN_SUCCEEDED

            def check_channel_exec_request(self, channel, command):
                fake.commands.append(command.decode())

                def reply():
                    channel.sendall(output.encode())
                    channel.send_exit_status(0)
                    channel.close()

                threading.Timer(0.05, reply).start()
                return True

        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]

        def serve():
            while True:
                try:
                    conn, _ = self.sock.accept()
                except OSError:
                    return
                t = paramiko.Transport(conn)
                t.local_version = version
                t.add_server_key(fake.key)
                try:
                    t.start_server(server=Server())
                except (paramiko.SSHException, EOFError, OSError):
                    pass  # a client that hangs up must not stop the server

        threading.Thread(target=serve, daemon=True).start()

    def access(self, **kw):
        return Access(**{"host": "127.0.0.1", "port": self.port, "username": "leitura", "password": "certa"} | kw)


def test_linux_by_ssh():
    fake = Ssh()
    r = ssh.read_linux(fake.access())
    (m,) = r.machines
    assert (m.name, m.os, m.virtual, m.cpu_pct, m.mem_used, m.uptime, m.cpu_model) == ("web01", "Ubuntu 20.04.6 LTS", True, 50.0, 6000 * 1024, 86400, "Intel Xeon")
    assert [(d["name"], d["used"] // 1024, d["total"] // 1024) for d in m.disks] == [("/", 500, 900), ("/dados com espaco", 97, 100)]
    assert (m.ips, m.macs, m.services, m.ports) == (["10.0.10.9"], ["005056aabb01"], ["nginx", "ssh"], [22, 80])
    assert fake.commands == [ssh.LINUX]
    tries = len(fake.tries)
    with pytest.raises(CertificateChanged):
        ssh.read_linux(fake.access(fingerprint="0" * 64))
    assert len(fake.tries) == tries  # the password did not go
    ssh.read_linux(fake.access(fingerprint=r.fingerprint))
    with pytest.raises(LoginError):
        ssh.read_linux(fake.access(password="errada"))
    with pytest.raises(RemoteError, match="como um Linux"):
        ssh.read_linux(Ssh(output="% Invalid input").access())


def test_windows_by_ssh():
    data = {"name": "AD01", "domain": "corp.local", "vendor": "HPE", "model": "ProLiant DL380", "cpus": 8, "os": "Microsoft Windows Server 2019 Standard", "ver": "10.0.17763", "total": 1000, "free": 250, "up": 99, "serial": "BR123", "uuid": None,
            "cpu": {"n": "Xeon", "l": 12}, "disks": [{"n": "C:", "t": 100, "f": 5}], "nics": [{"m": "AA:BB:CC:00:00:01", "i": ["10.0.0.5", "fe80::1"]}], "svc": None, "ports": [53, 389], "apps": ["SQL Server 15.0"]}
    fake = Ssh(output="aviso qualquer\r\n@@" + base64.b64encode(json.dumps(data).encode()).decode() + "@@\r\n")
    r = ssh.read_windows(fake.access())
    (m,) = r.machines
    assert (m.hostname, m.os, m.virtual, m.serial, m.cpu_pct, m.mem_used, m.ips, m.ports, m.programs) == ("AD01.corp.local", "Windows Server 2019 Standard", False, "BR123", 12.0, 750 * 1024, ["10.0.0.5"], [53, 389], ["SQL Server 15.0"])
    assert r.warnings and len(fake.commands[0]) < 8191  # the limit of cmd.exe
    # Nothing that changes the server.
    for word in ("Set-", "Remove-", "New-", "Stop-", "Start-", "Invoke-", "Out-File", "Add-"):
        assert word not in ssh.WINDOWS


# --- SNMP ---


def raw(**kw):
    empty = {k: None for k in (*snmp.COMMON, *snmp.HOST, *snmp.UPS)} | {k: {} for k in (*snmp.TABLES, *snmp.UPS_TABLES)}
    return empty | kw


def test_snmp_server():
    disk, ram = oid("1.3.6.1.2.1.25.2.1.4"), oid("1.3.6.1.2.1.25.2.1.2")
    m = snmp.build(raw(
        descr=b"Hardware: Intel64 - Software: Windows Version 6.3 (Build 17763 Multiprocessor Free)", object=oid("1.3.6.1.4.1.311.1.1.3.1.2"), name=b"FS01", uptime=500, since=8_640_000, cpu={(1,): 10, (2,): 30},
        st_type={(1,): disk, (2,): ram}, st_name={(1,): b"D:\\ Label:Dados  Serial Number 1", (2,): b"Physical Memory"}, st_unit={(1,): 4096, (2,): 1024}, st_size={(1,): -2, (2,): 100}, st_used={(1,): 10, (2,): 50},
        if_type={(1,): 6, (2,): 24}, mac={(1,): bytes.fromhex("aabbcc000001"), (2,): b""}, ip={(1,): "10.0.0.6", (2,): "127.0.0.1"}, running={(1,): b"sqlservr.exe"},
    ), "server")
    assert (m.os, m.kernel, m.uptime, m.cpu_pct, m.macs, m.ips, m.mem_used, m.services) == ("Windows Server 2019", "build 17763", 86400, 20.0, ["aabbcc000001"], ["10.0.0.6"], 50 * 1024, ["sqlservr.exe"])
    assert m.disks == [{"name": "D:\\", "total": (2**32 - 2) * 4096, "used": 40960}]
    assert snmp.system_name("Hardware: x - Software: Windows Version 6.3 (Build 17763 x)", oid("1.3.6.1.4.1.311.1.1.3.1.1")) == ("Windows", "build 17763")
    assert snmp.system_name("Linux web 5.15.0-1 #1 SMP", None) == ("Linux", "5.15.0-1")


def test_snmp_ups():
    m = snmp.build(raw(name=b"NB", descr=b"APC", uptime=100, u_battery=2, u_charge=80, u_minutes=12, u_source=5, u_load={(1,): 40}, a_model=b"SRT", a_serial=b"AS1", a_replace=1), "ups")
    assert m.power == {"source": "battery", "charge_pct": 80, "minutes": 12, "load_pct": 40, "input_volts": None, "temperature": None, "battery_low": False, "replace_battery": False} and (m.health, m.serial) == ("warn", "AS1")
    old = snmp.build(raw(name=b"NB", descr=b"APC", a_battery=2, a_charge=100, a_runtime=360_000, a_source=2, a_replace=2), "ups")
    assert (old.power["source"], old.power["minutes"], old.health) == ("mains", 60, "fault")
    with pytest.raises(RemoteError, match="nobreak"):
        snmp.build(raw(name=b"SW", descr=b"switch"), "ups")


# --- notes and dates ---


def test_notes_and_support():
    assert from_note("Aplicação: ERP\nRESPONSÁVEL: Ana (TI)\nPrincipais usuários: Financeiro, RH\nAmbiente: Produção\nObs: nada\nCriticidade: talvez") == {"application": "ERP", "owner": "Ana (TI)", "sectors": "Financeiro, RH", "environment": "production"}
    assert end_of_support("Microsoft Windows Server 2012 R2 (64-bit)").year == 2023 and end_of_support("VMware ESXi 7.0.3 build-1").year == 2025 and end_of_support("Proxmox VE 8.2.4").year == 2026
    assert end_of_support("Debian GNU/Linux 13 (trixie)") is None and end_of_support("Windows 7 ou Server 2008 R2") is None and end_of_support(None) is None


# --- the application ---


@pytest.fixture
def api(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.auth import get_current_user
    from app.database import get_db
    from app.main import app
    from app.models import User

    user = User(username="admin", role="admin", password_hash="x")

    def me():
        db.info["username"] = "admin"
        return user

    app.dependency_overrides |= {get_db: lambda: db, get_current_user: me}
    client = TestClient(app)
    client.user = user
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def readings(monkeypatch):
    """What each host answers, by address."""
    from app.servers import sync

    out, asked = {}, []

    def read(access):
        asked.append(access)
        found = out[access.host]
        if isinstance(found, Exception):
            raise found
        return found() if callable(found) else found

    monkeypatch.setattr(sync, "KINDS", {k: v._replace(read=read) for k, v in sync.KINDS.items()})
    from app.routers import servers as router
    from app.servers import scan, view

    for module in (router, scan, view):
        monkeypatch.setattr(module, "KINDS", sync.KINDS)
    out["asked"] = asked
    return out


def credential(api, kind, name=None, **kw):
    body = {"name": name or f"cred-{kind}", "kind": kind, "username": "leitura@pam!dc" if kind == "proxmox" else "leitura", "password": "segredo-1"} | kw
    r = api.post("/api/servers/credentials", json=body)
    assert r.status_code == 201, r.text
    return next(c["id"] for c in r.json() if c["name"] == body["name"])


def source(api, kind, host, cred, **kw):
    r = api.post("/api/servers/sources", json={"name": f"{kind} {host}", "kind": kind, "host": host, "port": 22, "credential_id": cred} | kw)
    assert r.status_code == 201, r.text
    return r.json()


def vcenter(**vm):
    return Reading(fingerprint="f" * 64, version="8", storages=[StorageData("d1", "SSD", "VMFS", 100, 97, True, True)], machines=[
        MachineData("host-1", "host", "esx1", "on", os="VMware ESXi 7.0.3", manufacturer="Dell Inc.", model="R750", serial="ABC1234", cpu_pct=95, mem_total=100, mem_used=20, ips=["10.0.0.21"], macs=["005056000021"]),
        MachineData(**{"key": "vm-9", "kind": "vm", "name": "SRV-WEB", "state": "on", "parent_key": "host-1", "os": "Ubuntu Linux (64-bit)", "macs": ["005056aabb01"], "ips": ["10.0.10.9"], "cpu_pct": 5, "mem_total": 1000, "mem_used": 100, "annotation": "Aplicação: Site\nResponsável: Ana"} | vm),
    ])


def test_the_same_server_from_three_sources(db, api, readings):
    from app.inventory.assets import run_inventory
    from app.models import Asset, ChangeLog, IpSighting, Machine
    from app.ipam.sightings import run_sightings
    from app.flows.names import host_names

    db.add(Asset(kind="server", name="Dell da esquerda", serial="abc1234", status="active", u_height=2, face="both"))
    db.commit()
    readings["10.0.10.9"] = Reading(fingerprint="a" * 64, machines=[ssh.parse_linux(LINUX)])
    readings["10.0.0.99"] = Reading(fingerprint="b" * 64, machines=[MachineData("1", "server", "R750 ABC1234", "on", virtual=False, manufacturer="Dell Inc.", model="PowerEdge R750", serial="ABC1234", health="fault", parts=[{"group": "Disco", "name": "0", "state": "fault", "value": None}])])
    readings["10.0.0.2"] = vcenter()
    # The server is read from the inside first, and somebody writes about it.
    data = source(api, "linux", "10.0.10.9", credential(api, "ssh"))
    (web,) = data["machines"]
    assert api.put(f"/api/servers/{web['id']}/info", json={"owner": "Beto", "criticality": "high"}).json()["owner"] == "Beto"
    source(api, "redfish", "10.0.0.99", credential(api, "redfish"), port=443)
    data = source(api, "vcenter", "10.0.0.2", credential(api, "vmware"), port=443)
    by = {m["name"]: m for m in data["machines"]}
    assert set(by) == {"esx1", "SRV-WEB"}
    vm, host = by["SRV-WEB"], by["esx1"]
    # The system, the disks and the memory from the inside; the rest from the hypervisor.
    assert (vm["os"], vm["disk_pct"], vm["mem_total"], vm["parent"], vm["application"], vm["owner"], vm["criticality"], len(vm["sources"])) == ("Ubuntu 20.04.6 LTS", 97.0, 8000 * 1024, "esx1", "Site", "Beto", "high", 2)
    assert (host["health"], host["model"], host["virtual"]) == ("fault", "R750", False) and vm["model"] is None
    assert {(p["kind"], p["name"], p["severity"]) for p in data["problems"]} >= {("disk", "SRV-WEB", "critical"), ("hardware", "esx1", "critical"), ("datastore", "SSD", "critical"), ("support", "SRV-WEB", "info"), ("support", "esx1", "info")}
    detail = api.get(f"/api/servers/{web['id']}").json()  # an old link to the row from the inside
    assert detail["id"] == vm["id"] and detail["services"] == ["nginx", "ssh"] and detail["from_note"] == {"application": "Site", "owner": "Ana"}
    assert [g["name"] for g in api.get(f"/api/servers/{host['id']}").json()["guests"]] == ["SRV-WEB"]
    # Only the physical one becomes equipment, and it is the one already written down.
    run_inventory()
    run_inventory()
    db.expire_all()
    (asset,) = db.query(Asset).all()
    assert (asset.name, asset.machine_id, asset.model) == ("esx1", host["id"], "R750")
    run_sightings()
    assert {"10.0.10.9", "10.0.0.21"} <= {i.ip for i in db.query(IpSighting)} and host_names(db, ["10.0.10.9"]) == {"10.0.10.9": "SRV-WEB"}
    log = [(c.kind, c.label, json.dumps(c.changes, ensure_ascii=False)) for c in db.query(ChangeLog)]
    assert any(k == "server" and label == "web01" and "Beto" in text for k, label, text in log) and not any("segredo-1" in text for _, _, text in log)
    # Without the vCenter, what was written stays with the server.
    gone = next(s["id"] for s in data["sources"] if s["kind"] == "vcenter")
    left = {m["name"]: m for m in api.delete(f"/api/servers/sources/{gone}").json()["machines"]}
    assert left["web01"]["owner"] == "Beto" and db.query(Machine).count() == 2


def test_gone_and_back_and_off(db, api, readings):
    from app.models import Machine, ServerSource
    from app.servers.sync import store

    readings["10.0.0.2"] = vcenter()
    data = source(api, "vcenter", "10.0.0.2", credential(api, "vmware"), port=443)
    vm = next(m for m in data["machines"] if m["name"] == "SRV-WEB")
    api.put(f"/api/servers/{vm['id']}/info", json={"owner": "Beto"})
    sid = data["sources"][0]["id"]
    readings["10.0.0.2"] = vcenter(state="off", ips=[], cpu_pct=None)
    again = next(m for m in api.post(f"/api/servers/sources/{sid}/collect").json()["machines"] if m["id"] == vm["id"])
    assert (again["state"], again["ips"], again["cpu_pct"]) == ("off", ["10.0.10.9"], None)  # the last address it had
    readings["10.0.0.2"] = vcenter(key="vm-77")  # removed and registered again
    after = [m for m in api.post(f"/api/servers/sources/{sid}/collect").json()["machines"] if m["name"] == "SRV-WEB"]
    assert len(after) == 1 and after[0]["id"] != vm["id"] and after[0]["owner"] == "Beto"
    only_host = vcenter()
    only_host.machines.pop()
    src = db.get(ServerSource, sid)
    store(db, src, only_host, datetime.utcnow())
    store(db, src, only_host, datetime.utcnow() + timedelta(days=31))
    db.commit()
    rows = {m.key: m for m in db.query(Machine)}
    assert set(rows) == {"host-1", "vm-77"} and rows["vm-77"].gone_at  # the one with a note stays
    assert api.delete(f"/api/servers/{rows['host-1'].id}").status_code == 409 and api.delete(f"/api/servers/{rows['vm-77'].id}").status_code == 200


def test_refused_password_stops_the_reading(db, api, readings):
    from app.servers import sync

    cred = credential(api, "ssh")
    readings["10.0.0.7"] = LoginError("Usuário ou senha recusados pelo servidor.")
    data = source(api, "linux", "10.0.0.7", cred)
    assert data["sources"][0]["paused"] and "recusados" in data["sources"][0]["last_error"] and sync._due() == []
    same = {"name": "cred-ssh", "kind": "ssh", "username": "leitura"}
    assert api.put(f"/api/servers/credentials/{cred}", json=same | {"password": "nova"}).status_code == 200
    db.expire_all()
    assert sync._due() == [data["sources"][0]["id"]]
    assert api.delete(f"/api/servers/credentials/{cred}").status_code == 409
    api.user.role = "analyst"
    seen = api.get("/api/servers").json()["sources"][0]
    assert "credential_id" not in seen and "fingerprint" not in seen and api.get("/api/servers/credentials").status_code == 403


def test_credentials(db, api):
    from app.crypto import decrypt_secret
    from app.models import ServerCredential

    post = lambda **kw: api.post("/api/servers/credentials", json={"name": "x", "kind": "snmp"} | kw)  # noqa: E731
    assert post(kind="proxmox", username="root@pam", password="x").status_code == 422
    assert post(version="3", username="u", auth_protocol="sha", priv_protocol="aes", auth_password="a1").status_code == 422
    assert post(version="3", username="u", auth_protocol="sha", priv_protocol="aes", auth_password="a1", priv_password=" p2 ").status_code == 201
    row = db.query(ServerCredential).one()
    assert "a1" not in row.secret and json.loads(decrypt_secret(row.secret)) == {"auth_password": "a1", "priv_password": " p2 "}
    assert "a1" not in api.get("/api/servers/credentials").text
    # Another level of security needs its password.
    assert api.put(f"/api/servers/credentials/{row.id}", json={"name": "x", "kind": "snmp", "version": "2c"}).status_code == 422


# --- the scan ---


def wait(api):
    for _ in range(100):
        row = api.get("/api/servers/scans/last").json()
        if row["status"] != "running":
            return row
        time.sleep(0.05)
    raise AssertionError("the scan did not end")


def test_scan_targets():
    from app.servers.scan import parse_targets

    assert parse_targets("10.0.0.0/30, 10.0.1.5-7;10.0.2.8 - 10.0.2.9") == ["10.0.0.1", "10.0.0.2", "10.0.1.5", "10.0.1.6", "10.0.1.7", "10.0.2.8", "10.0.2.9"]
    assert len(parse_targets("10.0.0.0/22")) == 1022
    for bad in ("10.0.0.0/16", "10.0.0.9-3", "servidor", "", "127.0.0.1", "10.0.0.0/22 10.0.4.0/24", "::/0"):
        with pytest.raises(ValueError):
            parse_targets(bad)


def test_scan_finds_and_asks_before_adding(db, api, readings, monkeypatch):
    from app.models import ServerSource, Switch
    from app.servers import scan

    db.add(Switch(name="SW", ip_address="10.0.0.1", vendor="cisco_ios", username="a", password="b"))
    db.commit()
    good, other = credential(api, "ssh", "a-errada", username="corp\\svc"), credential(api, "ssh", "b-certa", username="leitura")
    looked = []

    def doors(host, kinds):
        looked.append(host)
        return [scan.Door(host, "linux", 22)] if host != "10.0.0.6" else []

    monkeypatch.setattr(scan, "doors", doors)
    linux = Reading(fingerprint="a" * 64, machines=[ssh.parse_linux(LINUX)])

    def reply(access=None):
        if readings["asked"][-1].username != "leitura":
            raise LoginError("não")
        return linux

    for n in (2, 3, 4, 5):
        readings[f"10.0.0.{n}"] = reply
    readings["10.0.0.5"] = RemoteError("O servidor não respondeu como um Linux.")
    r = api.post("/api/servers/scans", json={"targets": "10.0.0.1-6", "credential_ids": [good, other], "max_refusals": 2})
    assert r.status_code == 201, r.text
    row = wait(api)
    assert row["status"] == "done" and "10.0.0.1" not in looked  # the switch is not a server
    hits = {h["host"]: h for h in row["hits"]}
    assert [hits[f"10.0.0.{n}"]["status"] for n in (2, 3, 4, 5)] == ["found", "found", "found", "error"]
    assert (hits["10.0.0.2"]["credential"], hits["10.0.0.2"]["name"], hits["10.0.0.2"]["os"]) == ("b-certa", "web01", "Ubuntu 20.04.6 LTS")
    # The account that was refused twice in a row was left alone.
    assert sum(a.username == "corp\\svc" for a in readings["asked"]) == 2
    assert db.query(ServerSource).count() == 0
    out = api.post(f"/api/servers/scans/{row['id']}/add", json={"items": [{"hit_id": hits["10.0.0.2"]["id"], "name": "Web"}, {"hit_id": hits["10.0.0.5"]["id"], "name": "Não"}]}).json()
    assert [(s["name"], s["host"], s["fingerprint"]) for s in out["sources"]] == [("Web", "10.0.0.2", "a" * 64)]
    api.post("/api/servers/scans", json={"targets": "10.0.0.2", "credential_ids": [other]})
    assert wait(api)["hits"][0]["status"] == "known"


def test_scan_gives_up_when_all_accounts_are_refused(db, api, readings, monkeypatch):
    from app.servers import scan

    one, two = credential(api, "ssh", "a", username="CORP\\svc"), credential(api, "ssh", "b", username="svc@corp.local")
    monkeypatch.setattr(scan, "doors", lambda host, kinds: [scan.Door(host, "windows", 22)])
    for n in range(1, 7):
        readings[f"10.0.0.{n}"] = LoginError("não")
    api.post("/api/servers/scans", json={"targets": "10.0.0.1-6", "credential_ids": [one, two], "max_refusals": 3})
    row = wait(api)
    assert len(readings["asked"]) == 3  # the same user in two credentials is one account
    assert [h["status"] for h in row["hits"]] == ["refused"] * 2 + ["untried"] * 4


def test_scan_looks_before_sending_a_password(tmp_path):
    from app.servers import scan

    fake = Ssh(version="SSH-2.0-OpenSSH_for_Windows_9.5")
    real = socket.create_connection
    try:
        socket.create_connection = lambda addr, **kw: real(("127.0.0.1", fake.port), **kw)
        assert scan.doors("10.0.0.1", {"ssh"}) == [scan.Door("10.0.0.1", "windows", 22)]
    finally:
        socket.create_connection = real
    assert fake.tries == []


def test_restart_ends_the_scan(db):
    from app.models import ServerScan
    from app.servers.scan import recover_scans

    db.add(ServerScan(created_by="a", targets="10.0.0.0/24", credential_ids=[1], max_refusals=2))
    db.commit()
    recover_scans()
    db.expire_all()
    assert db.query(ServerScan).one().status == "failed"


def test_a_server_that_hides_its_address_has_the_one_that_answered(db):
    from app.models import Machine, ServerCredential, ServerSource
    from app.servers.sync import store

    credential = ServerCredential(name="c", kind="ssh", username="u", secret="x")
    db.add(credential)
    db.flush()
    for kind, host, expected in (("linux", "10.0.10.9", ["10.0.10.9"]), ("linux", "erp.lan", []), ("redfish", "10.0.10.8", [])):
        src = ServerSource(name=f"{kind} {host}", kind=kind, host=host, port=22, credential_id=credential.id)
        db.add(src)
        db.flush()
        store(db, src, Reading(machines=[MachineData(key="self", kind="server", name="erp")]), datetime.utcnow())
        db.flush()
        assert db.query(Machine).filter_by(source_id=src.id).one().ips == expected
