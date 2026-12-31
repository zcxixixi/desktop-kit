"""Apply one customer profile to a freshly sealed pair. No SSH or supplier credentials."""

from machine import *
import desktop, router, wireguard as profile, ipaddress, secrets, time


def adapter(seg):
    return {
        "Hardware": "virtio-net-pci",
        "Mode": "Host",
        "HostNetUuid": seg,
        "MacAddress": "02:" + ":".join(f"{v:02X}" for v in secrets.token_bytes(5)),
        "PortForward": [],
        "IsolateFromHost": False,
    }


def validate_pair(d, g):
    check(
        d.name.rsplit(" ", 1)[0] == g.name.rsplit(" ", 1)[0],
        "Mismatched installation names",
    )
    check(
        d.meta["stage"] == "offline" and g.meta["stage"] == "offline",
        "Both offline baselines required",
    )
    check(
        len(d.c["Drive"]) == 1 and not d.c["Network"],
        "Desktop already connected or has extra disks",
    )
    router.private(g)
    for v in (d, g):
        snaps = json.loads(call(CTL, "snapshot", "list", v.id, "--json"))
        check(
            any(
                s["id"] == v.meta.get("snapshot")
                and not s["dataMissing"]
                and not s["includesRunningState"]
                for s in snaps
            ),
            "Cannot verify rollback snapshot",
        )


def provision(d, g, values, nic):
    from network import stage
    d.require("started")
    check(not d.c["Network"], "No live adapter allowed while provisioning")
    d.owner_check()
    d.save(stage="staging")
    stage(d, g.meta["lan"], values, nic["MacAddress"])
    d.save(stage="staged")


def associate(d, g, nic):
    d.require("stopped")
    check(
        d.meta["stage"] == "staged"
        and not d.c["Network"]
        and nic["HostNetUuid"] == g.meta["segments"][0],
        "Check LAN binding",
    )
    c = d.read()
    c["Network"] = [nic]
    d.apply(c)
    d.save(stage="linked")


def handshake(d):
    d.owner_check()
    return (
        d.guest("""test -d /sys/class/net/wg0 || { echo pending;exit 0; }
nft list chain inet desktop output | grep -q 'policy drop'
now=$(date +%s)
wg show wg0 latest-handshakes | awk -v n="$now" '$2>0 && n>=$2 && n-$2<180 {c++} END{print (c==1 && NR==1)?"handshake":"pending"}'""")
        == "handshake"
    )


def main():
    check(
        len(sys.argv) == 4 and sys.argv[3] == "--authorize-live",
        "Usage: activate.py WORK PRIVATE_PROFILE --authorize-live",
    )
    try:
        values = profile.load(sys.argv[2])
    except Exception:
        raise SystemExit(
            "Profile refused. Check permissions and supported WireGuard fields."
        ) from None
    d, g = VM(sys.argv[1], "desktop"), VM(sys.argv[1], "gateway")
    validate_pair(d, g)
    check(
        profile.usable(values, g.meta["lan"]),
        "Check public IPv4 peer and address conflicts",
    )
    d.require("stopped")
    g.require("stopped")
    nic = adapter(g.meta["segments"][0])
    d.start()
    desktop.wait_guest(d)
    desktop.verify(d)
    provision(d, g, values, nic)
    desktop.stop(d)
    g.save(stage="preparing-peer")
    router.console(g, "allow", values[0], values[1])
    g.require("stopped")
    router.private(g)
    c = g.read()
    wan = c["Network"][1]
    wan.pop("HostNetUuid")
    wan.update(Mode="Shared", IsolateFromHost=True)
    g.apply(c)
    g.save(stage="uplink")
    associate(d, g, nic)
    router.boot(g)
    d.start()
    desktop.wait_guest(d)
    for _ in range(20):
        if handshake(d):
            print(
                "WireGuard handshake only. Test actual egress, DNS, restart and failure behavior before accepting."
            )
            return
        time.sleep(2)
    raise SystemExit(
        "No verified handshake. Keep direct egress blocked and return to isolated mode."
    )


if __name__ == "__main__":
    main()
