"""Common offline network provisioning for Debian guests."""

import ipaddress
from cloud import RES
from create import check


def guest_file(d, name, data):
    # File names are fixed by this adapter, never supplied by a connection profile.
    d.guest("umask 077; test ! -e " + name + "; cat > " + name, data)


def stage(d, lan, values, nicmac):
    host, port, ip, dns, raw = values
    net = ipaddress.IPv4Network(lan + "/24", strict=False)
    check(
        str(net[1]) == lan
        and all(ipaddress.IPv4Address(a) not in net for a in (host, dns, ip)),
        "LAN conflict",
    )
    d.guest(
        'test -f /etc/isolated-desktop/sealed; test ! -e /etc/wireguard/wg0.conf; test ! -e /etc/systemd/network/10-lab.network; test "$(ls /sys/class/net)" = lo; test ! -e /etc/isolated-desktop/pending.conf'
    )
    network = f"[Match]\nMACAddress={nicmac}\n[Network]\nAddress={net[2]}/24\nGateway={lan}\nIPv6AcceptRA=no\nLinkLocalAddressing=no\nDHCP=no\nLLMNR=no\nMulticastDNS=no\n"
    firewall = (
        (RES / "locked.nft")
        .read_text()
        .replace(
            "# WIREGUARD_PEER",
            f"meta mark 51820 ip daddr {host} udp dport {int(port)} accept",
        )
    )
    guest_file(d, "/etc/isolated-desktop/pending.conf", raw)
    guest_file(d, "/etc/isolated-desktop/peer.nft", firewall.encode())
    guest_file(d, "/etc/isolated-desktop/peer.network", network.encode())
    cmd = """umask 077
cd /etc/isolated-desktop
nft -c -f peer.nft
ip link add wgcheck type wireguard
trap 'ip link del wgcheck' EXIT
wg-quick strip ./pending.conf > /run/client-wg-check
wg setconf wgcheck /run/client-wg-check
rm -f /run/client-wg-check
test -n "$(wg show wgcheck peers)"
install -m 600 peer.nft /etc/nftables.conf
nft -f /etc/nftables.conf
install -d -m 700 /etc/wireguard
mv pending.conf /etc/wireguard/wg0.conf
mv peer.network /etc/systemd/network/10-lab.network
chmod 0644 /etc/systemd/network/10-lab.network
systemctl enable wg-quick@wg0
sync
echo STAGED"""
    check(d.guest(cmd).endswith("STAGED"), "Profile staging not verified")
