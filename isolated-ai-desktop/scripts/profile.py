"""Check a local, private client configuration without displaying its contents."""
import ipaddress
import sys
from wireguard import load, _require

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
