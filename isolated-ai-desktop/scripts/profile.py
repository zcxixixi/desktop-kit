"""Validate a strictly limited, data-only wg-quick profile. No networking or key generation."""

import base64, configparser, ipaddress, stat, os, sys
from pathlib import Path


def _require(value):
    if not value:
        raise ValueError("unsupported profile")


def _key(data):
    raw = base64.b64decode(data, validate=True)
    _require(len(raw) == 32 and any(raw) and base64.b64encode(raw).decode() == data)
    return data


def _ipv4(ip):
    a = ipaddress.IPv4Address(ip)
    _require(
        not (
            a.is_link_local
            or a.is_loopback
            or a.is_multicast
            or a.is_reserved
            or a.is_unspecified
            or int(a) < 2**24
        )
    )
    return a


def parse(raw):
    try:
        _require(0 < len(raw) <= 8192)
        text = raw.decode("ascii")
        _require(all(32 <= ord(c) < 127 or c in "\n\r\t" for c in text))
        _require(
            all(
                (not line or line.startswith("#") or not line[0].isspace())
                for line in text.splitlines()
            )
        )
        cfg = configparser.ConfigParser(
            interpolation=None, delimiters=("=",), strict=True
        )
        cfg.read_string(text)
        _require(not cfg.defaults() and cfg.sections() == ["Interface", "Peer"])
        a, b = cfg["Interface"], cfg["Peer"]
        _require(set(a) == {"address", "dns", "privatekey"})
        _require(
            set(b)
            <= {
                "publickey",
                "allowedips",
                "endpoint",
                "persistentkeepalive",
                "presharedkey",
            }
        )
        ip = ipaddress.IPv4Interface(a["address"])
        _require(ip.network.prefixlen == 32 and a["address"].endswith("/32"))
        src = str(_ipv4(str(ip.ip)))
        dns = str(_ipv4(a["dns"]))
        host, port = b["endpoint"].split(":")
        host = str(_ipv4(host))
        _require(
            len({host, dns, src}) == 3 and port.isdecimal() and 1 <= int(port) <= 65535
        )
        _require(b["allowedips"] == "0.0.0.0/0")
        period = b.get("persistentkeepalive", "25")
        _require(period.isdecimal() and 0 <= int(period) <= 65535)
        lines = [
            "[Interface]",
            f"Address = {ip}",
            f"DNS = {dns}",
            "FwMark = 51820",
            "PrivateKey = " + _key(a["privatekey"]),
            "",
            "[Peer]",
            "PublicKey = " + _key(b["publickey"]),
        ]
        if "presharedkey" in b:
            lines += ["PresharedKey = " + _key(b["presharedkey"])]
        lines += [
            "AllowedIPs = 0.0.0.0/0",
            f"Endpoint = {host}:{int(port)}",
            f"PersistentKeepalive = {int(period)}",
            "",
        ]
        return host, int(port), src, dns, "\n".join(lines).encode()
    except Exception:
        raise ValueError(
            "Rejected profile. Verify single-peer IPv4 format and keys; no hooks, paths or extra directives."
        ) from None


def load(filename):
    fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(fd)
        _require(
            stat.S_ISREG(s.st_mode)
            and s.st_uid == os.getuid()
            and not s.st_mode & 0o077
            and s.st_nlink == 1
        )
        return parse(f.read(8193))


def usable(values, lan):
    host, port, src, dns, _ = values
    subnet = ipaddress.IPv4Network(lan + "/24", strict=False)
    return ipaddress.IPv4Address(host).is_global and all(
        ipaddress.IPv4Address(x) not in subnet for x in (host, src, dns)
    )


if __name__ == "__main__":
    try:
        vals = load(sys.argv[1])
        _require(ipaddress.IPv4Address(vals[0]).is_global)
    except Exception:
        raise SystemExit(
            "REJECTED. Require private, user-owned, regular 0600 file and supported profile."
        )
    print(
        "Format accepted. Identity, service availability and actual egress still unverified."
    )
