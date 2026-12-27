"""Hides passwords, keys and SNMP communities of a configuration.

When in doubt it hides the rest of the line: losing a detail costs less than
showing a password."""

import re

HIDDEN = "<oculto>"

_FREE_TEXT = re.compile(r"^\s*(?:set .*\s)?(?:description|name|remark|hostname)\s", re.IGNORECASE)
_RULES = [re.compile(p, re.IGNORECASE) for p in (
    # The community is loose in this line, and its place changes by vendor.
    r"^(\s*snmp-server\s+(?:v3-)?host\s+\S+\s+)\S.*",
    r"^(.*\bsnmp\S*\s.*?\buser\s+(?:\"[^\"]*\"|\S+)\s+)\S.*",
    r"^(.*\bsnmp\S*\s.*?\bcommunity\S*\s+)\S.*",
    r"^(\s*community\s+)\S.*",
    r"^(.*?\b(?:standby|vrrp|glbp|nhrp)\S*\s.*?\bauthentication\s+)\S.*",
    r"^(.*?\bauthentication-type\s+)\S.*",
    r"^(.*?(?<![a-z0-9])(?:password|passwd|passphrase|secret|encrypted|psk|cak|md5|key-?(?:octet-)?string|key(?!\s+chain\b))\s+)\S.*",
)]
_CRYPT = re.compile(r"\$[0-9a-z]{1,2}\$\S+", re.IGNORECASE)
_URL = re.compile(r"(://[^\s:/@]*:)[^\s/]+@")
_PRIVATE_KEY = re.compile(r"-----(BEGIN|END) [A-Z ]*PRIVATE KEY-----")


def _hide(line: str) -> str:
    if not _FREE_TEXT.match(line):
        for rule in _RULES:
            if m := rule.match(line):
                return m.group(1) + HIDDEN
    return _URL.sub(rf"\1{HIDDEN}@", _CRYPT.sub(HIDDEN, line))


def hide_secrets(lines: list[str]) -> list[str]:
    """One line for each line received, so positions still match."""
    out, inside_key = [], False
    for line in lines:
        mark = _PRIVATE_KEY.search(line)
        if mark:
            inside_key = mark.group(1) == "BEGIN"
            out.append(line[: mark.end()] if inside_key else mark.group(0))
        else:
            out.append(HIDDEN if inside_key else _hide(line))
    return out
