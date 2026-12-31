"""Shared QEMU devices and lifecycle for native installs and imported disks."""

from pathlib import Path
import socket
import subprocess
import time
from create import check


def firmware(exe):
    if not exe:
        return None
    home = Path(exe).resolve().parent
    for folder in (
        home / "share",
        home / "share/qemu",
        home.parent / "share/qemu",
        Path("/usr/share/AAVMF"),
        Path("/usr/share/edk2/aarch64"),
    ):
        for name in ("edk2-aarch64-code.fd", "AAVMF_CODE.fd", "QEMU_EFI.fd"):
            if (folder / name).is_file():
                return folder / name


def adapters(macs, port):
    def nic(label, mac, backend):
        return [
            "-netdev",
            backend + ",id=" + label,
            "-device",
            f"virtio-net-pci,netdev={label},mac={mac}",
        ]

    endpoint = f"127.0.0.1:{port}"
    return (
        nic("lan", macs[0], "socket,connect=" + endpoint),
        nic("lan", macs[1], "socket,listen=" + endpoint)
        + nic("wan", macs[2], "user,ipv6=off"),
    )


def launch_pair(desktop_cmd, gateway_cmd, nets):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    dnet, gnet = nets(port)
    with subprocess.Popen(
        gateway_cmd + gnet, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL
    ) as gw:
        try:
            time.sleep(2)
            check(gw.poll() is None, "Gateway failed. Desktop remains offline.")
            result = subprocess.run(desktop_cmd + dnet)
            check(gw.poll() is None, "Gateway exited; verify before reconnecting")
            return result.returncode
        finally:
            if gw.poll() is None:
                try:
                    gw.communicate(b"quit\n", timeout=8)
                except subprocess.TimeoutExpired:
                    gw.kill()
