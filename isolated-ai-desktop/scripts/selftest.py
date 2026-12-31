"""Offline fixtures only. No VMs, sockets, keys on disk, or external services needed."""

import base64, copy, os, uuid
from unittest.mock import patch
import wireguard as profile, machine, preflight


def run():
    count = 0

    def verify(condition):
        nonlocal count
        assert condition
        count += 1

    keys = [base64.b64encode(os.urandom(32)).decode() for _ in range(2)]
    data = (
        "[Interface]\nPrivateKey = "
        + keys[0]
        + "\nAddress = 10.88.0.2/32\nDNS = 10.88.0.1\n"
        "[Peer]\nPublicKey = "
        + keys[1]
        + "\nAllowedIPs = 0.0.0.0/0\nEndpoint = 192.0.2.10:51820\n"
    )
    good = profile.parse(data.encode())
    verify(good[1] == 51820)
    verify(not profile.usable(good, "192.168.99.1"))
    verify(
        not profile.usable(
            ("192.168.99.5", 51820, good[2], good[3], good[4]), "192.168.99.1"
        )
    )
    for x in [
        data + "PostUp = true\n",
        data + "Table = off\n",
        data + "PreDown = false\n",
        data.replace(keys[0], "oops"),
        data.replace("/32", "/24"),
        data.replace("51820", "65536"),
        data.replace("51820", "0"),
        data.replace("192.0.2.10", "example.invalid"),
        data.replace("192.0.2.10", "127.0.0.1"),
        data.replace("0.0.0.0/0", "::/0"),
        data + "[Peer]\n",
        data + "Endpoint = 192.0.2.10:1\n",
        data + "AllowedIPs = 0.0.0.0/0\n",
        data + "PersistentKeepalive = 26; exit\n",
        data + "#" + "a" * 8200,
    ]:
        try:
            profile.parse(x.encode())
        except ValueError as e:
            verify(not any(k in str(e) for k in keys))
        else:
            raise AssertionError("unsafe profile accepted")
    mock = dict(
        Backend="QEMU",
        System=dict(Architecture="aarch64"),
        QEMU=dict(Hypervisor=True, UEFIBoot=True, AdditionalArguments=[]),
        Sharing=dict(DirectoryShareMode="None", ClipboardSharing=False),
        Input=dict(UsbSharing=False, MaximumUsbShare=0),
        Drive=[dict(ImageType="Disk")],
        Network=[
            dict(HostNetUuid=str(uuid.uuid4()), Mode="Host", PortForward=[])
            for _ in range(2)
        ],
    )
    verify(machine.offline_gateway(mock))
    for path, value in [
        ("Sharing.ClipboardSharing", True),
        ("Sharing.DirectoryShareMode", "WebDAV"),
        ("Input.UsbSharing", True),
        ("QEMU.AdditionalArguments", ["-nic"]),
        ("Network.0.Mode", "Shared"),
        ("Network.1.Mode", "Bridged"),
        ("Network.1.HostNetUuid", mock["Network"][0]["HostNetUuid"]),
        ("Network.1.HostNetUuid", ""),
        ("Network.1.PortForward", ["invalid"]),
    ]:
        c = copy.deepcopy(mock)
        p = c
        elems = path.split(".")
        for attr in elems[:-1]:
            p = p[int(attr) if attr.isdigit() else attr]
        p[elems[-1]] = value
        verify(not machine.offline_gateway(c))
    for system, arch in [
        ("Windows", "AMD64"),
        ("Linux", "x86_64"),
        ("Darwin", "x86_64"),
    ]:
        with (
            patch("platform.system", return_value=system),
            patch("platform.machine", return_value=arch),
        ):
            verify(
                preflight.probe().get("adapter") == "QEMU"
                if system != "Darwin"
                else preflight.probe()["result"] == "NO_ADAPTER"
            )
    print(count, "offline checks passed.")


if __name__ == "__main__":
    run()
