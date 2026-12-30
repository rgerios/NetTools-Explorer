"""Access to PowerConnect switches, whose SSH only speaks algorithms that
paramiko no longer brings (SHA-1 and, in the oldest, a 1024 bit group).

They are added after the current ones and only in the connections made by this
driver: no other vendor ever offers or accepts them."""

import re
import time
from hashlib import sha1

import paramiko
from cryptography.hazmat.primitives import hashes
from netmiko.dell.dell_powerconnect import DellPowerConnectSSH, DellPowerConnectTelnet
from netmiko.ssh_dispatcher import CLASS_MAPPER
from paramiko.kex_group14 import KexGroup14SHA256
from paramiko.ssh_exception import BadAuthenticationType


class _Group14(KexGroup14SHA256):
    name = "diffie-hellman-group14-sha1"
    hash_algo = sha1


class _Group1(_Group14):
    # RFC 2409, second Oakley group
    P = 0xFFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DDEF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7EDEE386BFB5A899FA5AE9F24117C4B1FE649286651ECE65381FFFFFFFFFFFFFFFF  # noqa: E501
    name = "diffie-hellman-group1-sha1"


class _RsaSha1(paramiko.RSAKey):
    HASHES = {**paramiko.RSAKey.HASHES, "ssh-rsa": hashes.SHA1}


class LegacyTransport(paramiko.Transport):
    _preferred_kex = (*paramiko.Transport._preferred_kex, _Group14.name, _Group1.name)
    _kex_info = {**paramiko.Transport._kex_info, _Group14.name: _Group14, _Group1.name: _Group1}
    _preferred_keys = (*paramiko.Transport._preferred_keys, "ssh-rsa")
    _key_info = {**paramiko.Transport._key_info, "ssh-rsa": _RsaSha1}


class LegacyClient(paramiko.SSHClient):
    def connect(self, *args, **kw):
        kw.setdefault("transport_factory", LegacyTransport)
        return super().connect(*args, **kw)

    def _auth(self, username, password, *args):
        """Some models ask for the user inside the session, others in SSH itself."""
        transport = self.get_transport()
        try:
            transport.auth_none(username)
        except BadAuthenticationType:
            transport.auth_password(username, password or "")


# "--More-- or (q)uit", "More: <space>,  Quit: q, One line: <return>", "<--- More --->"
_PAGER = re.compile(r"[^\n]*(?:-+ ?more ?-+|more: *<space>)[^\n]*$", re.IGNORECASE)


def _as_on_screen(line: str) -> str:
    """What is left of a line after the switch goes back and writes over it,
    which is how it erases the pager."""
    cells: list[str] = []
    at = 0
    for x in line.rstrip("\r"):
        if x == "\r":
            at = 0
        elif x == "\b":
            at = max(at - 1, 0)
        else:
            cells[at:at + 1] = [x]
            at += 1
    return "".join(cells).rstrip()


class _Paged:
    """Some models ignore the commands that turn paging off, so the pages are
    turned here. A long reply is fine while the switch keeps sending."""

    IDLE, TOTAL = 60, 300

    def send_command(self, command_string, *args, **kw):
        if args or kw.get("expect_string"):
            return super().send_command(command_string, *args, **kw)
        command = command_string.strip()
        prompt = re.compile(rf"(?:^|[\r\n]){re.escape(self.base_prompt.rstrip('>#'))}[>#]\s*$")
        self.clear_buffer()
        self.write_channel(self.normalize_cmd(command))
        out, start = "", time.monotonic()
        last = start
        while True:
            time.sleep(0.05)
            if new := self.read_channel():
                out, last = out + new, time.monotonic()
                continue  # looks for the end only when the switch stops
            now = time.monotonic()
            if now - last < 0.25:
                continue
            if m := _PAGER.search(out):
                out, last = out[:m.start()] + "\0", now
                self.write_channel(" ")
            elif prompt.search(out) and (command in out or now - start > 5):
                break
            elif now - last > self.IDLE or now - start > self.TOTAL:
                raise RuntimeError(f"o switch parou de responder a '{command}' depois de {len(out.splitlines())} linhas")
        # Netmiko turns the "\\r" that erases the pager into line breaks.
        out = re.sub(r"\0(?:[ \b\r]*\n)*", "", out)
        lines = [_as_on_screen(x) for x in out.split("\n")]
        if command in lines[0]:
            lines = lines[1:]
        return "\n".join(lines[:-1]).strip("\n")


class PowerConnectTelnet(_Paged, DellPowerConnectTelnet):
    pass


class PowerConnectSSH(_Paged, DellPowerConnectSSH):
    def _get_ssh_client_instance(self):
        return LegacyClient()

    def special_login_handler(self, delay_factor: float = 1.0) -> None:
        """Netmiko's version waits some 15 seconds when nothing is asked."""
        seen, sent_user, sent_password = "", False, False
        end = time.monotonic() + 15
        while time.monotonic() < end:
            time.sleep(0.3)
            seen += self.read_channel()
            if not sent_user and re.search(r"user ?name:\s*$", seen, re.IGNORECASE):
                self.write_channel(self.username + self.RETURN)
                seen, sent_user = "", True
            elif not sent_password and re.search(r"password:\s*$", seen, re.IGNORECASE):
                self.write_channel((self.password or "") + self.RETURN)
                seen, sent_password = "", True
            elif sent_password and re.search(r"user ?name:\s*$|fail|incorrect|denied|bad password", seen, re.IGNORECASE):
                raise RuntimeError("o switch recusou o usuário ou a senha")
            elif re.search(r"[>#]\s*$", seen):
                # The prompt was already read: ask for another one.
                self.write_channel(self.RETURN)
                return


CLASS_MAPPER["dell_powerconnect"] = PowerConnectSSH
CLASS_MAPPER["dell_powerconnect_telnet"] = PowerConnectTelnet
