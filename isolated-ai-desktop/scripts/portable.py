"""Run local, powered-off copies of Desktop Kit guests with upstream QEMU."""

import argparse
import json
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import time
import uuid
from pathlib import Path

import kernel
from create import check


def tools():
    return {name: shutil.which(name) for name in ("qemu-system-aarch64", "qemu-img")}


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


def probe():
    paths = tools()
    missing = [k for k, v in paths.items() if not v]
    if not firmware(paths["qemu-system-aarch64"]):
        missing.append("ARM64 UEFI (or pass --bios)")
    return dict(
        platform=platform.system(),
        arch=platform.machine(),
        adapter="QEMU",
        missing=missing,
        changed=False,
        result="NEEDS_REVIEW" if missing else "READY_FOR_PLAN",
    )


def load(bundle, role):
    check(bundle.is_dir() and not bundle.is_symlink(), "Expected a local .utm copy")
    cfg = bundle / "config.plist"
    check(not cfg.is_symlink(), "Linked configuration")
    c = plistlib.loads(cfg.read_bytes())
    check(
        c["Backend"] == "QEMU" and c["System"]["Architecture"] == "aarch64",
        "Expected QEMU ARM64",
    )
    check(c["Information"]["Name"].endswith(" " + role.title()), "Wrong role")
    uuid.UUID(c["Information"]["UUID"])
    check(
        c["Sharing"]["DirectoryShareMode"] == "None" and not c["Input"]["UsbSharing"],
        "Review sharing before migration",
    )
    drives = c["Drive"]
    if role == "desktop":
        check(
            len(drives) == 1
            and not c["QEMU"]["AdditionalArguments"]
            and c["QEMU"]["UEFIBoot"],
            "Expected sealed UEFI desktop",
        )
    else:
        check(
            kernel.direct(c) and kernel.verified(bundle / "Data/openwrt-kernel.bin"),
            "Unexpected gateway kernel",
        )
    name = drives[0]["ImageName"]
    check(
        drives[0]["ImageType"] == "Disk"
        and re.fullmatch(r"[\w. -]+", name)
        and name not in (".", ".."),
        "Invalid disk",
    )
    data = bundle / "Data"
    disk = data / name
    check(
        disk.is_file()
        and not disk.is_symlink()
        and not data.is_symlink()
        and disk.resolve().parent == bundle.resolve() / "Data",
        "Missing or linked disk",
    )
    return c, disk


def disk_format(img, disk):
    info = json.loads(
        subprocess.check_output([img, "info", "--output=json", str(disk)])
    )
    fmt = info["format"]
    check(
        fmt in ("raw", "qcow2")
        and not info.get("backing-filename")
        and not info.get("format-specific", {}).get("data", {}).get("data-file"),
        "Only standalone raw/qcow2 disks supported",
    )
    return fmt


def base(exe, c, disk, fmt, gateway):
    acc = ["-accel", "tcg,thread=multi", "-cpu", "max"]
    if (
        platform.system() == "Linux"
        and platform.machine() == "aarch64"
        and os.access("/dev/kvm", os.R_OK | os.W_OK)
    ):
        acc = ["-accel", "kvm", "-cpu", "host"]
    system = c.get("System", {})
    ram = system.get("MemorySize", 1024 if gateway else 4096)
    cores = system.get("CPUCount") or (1 if gateway else 2)
    check(type(ram) is int and 256 <= ram <= 131072, "Invalid memory size")
    check(type(cores) is int and 1 <= cores <= 128, "Invalid CPU count")
    path = str(disk.resolve()).replace(",", ",,")
    return [
        exe,
        "-nodefaults",
        "-machine",
        "virt",
        *acc,
        "-uuid",
        c["Information"]["UUID"],
        "-m",
        str(ram),
        "-smp",
        str(cores),
        "-drive",
        f"if=none,id=os,file={path},format={fmt}" + (",snapshot=on" if gateway else ""),
        "-device",
        "virtio-blk-pci,drive=os",
        "-device",
        "virtio-rng-pci",
    ]


def display(bios):
    return [
        "-bios",
        str(bios),
        "-device",
        "virtio-gpu-pci",
        "-device",
        "qemu-xhci",
        "-device",
        "usb-kbd",
        "-device",
        "usb-tablet",
        "-monitor",
        "none",
        "-serial",
        "null",
    ]


def network(d, g, port):
    check(
        d["Information"]["Name"].rsplit(" ", 1)[0]
        == g["Information"]["Name"].rsplit(" ", 1)[0],
        "Pair mismatch",
    )
    check(len(d["Network"]) == 1 and len(g["Network"]) == 2, "Expected activated pair")
    desk, lan, wan = d["Network"] + g["Network"]
    check(
        desk["Mode"] == lan["Mode"] == "Host"
        and uuid.UUID(desk["HostNetUuid"]) == uuid.UUID(lan["HostNetUuid"])
        and wan["Mode"] == "Shared"
        and wan["IsolateFromHost"],
        "Invalid topology",
    )
    macs = []
    for n in (desk, lan, wan):
        mac = n["MacAddress"].lower()
        check(
            re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac)
            and mac not in macs
            and not n["PortForward"],
            "Invalid adapter",
        )
        macs.append(mac)

    return adapters(macs, port)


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


def run_pair(desktop, gateway):
    def nets(port):
        return network(desktop[0], gateway[0], port)

    return launch_pair(desktop[1], gateway[1], nets)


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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("desktop", type=Path)
    p.add_argument("--bios", type=Path)
    p.add_argument("--online", metavar="GATEWAY.utm", type=Path)
    p.add_argument("--check", action="store_true", help="validate only, do not boot")
    a = p.parse_args()
    paths = tools()
    exe, img = paths["qemu-system-aarch64"], paths["qemu-img"]
    check(exe and img, "Install QEMU ARM64 and qemu-img on PATH")
    bios = a.bios or firmware(exe)
    check(bios and bios.is_file(), "Provide ARM64 UEFI code via --bios")
    d, disk = load(a.desktop, "desktop")
    cmd = base(exe, d, disk, disk_format(img, disk), False) + display(bios)
    if a.online:
        g, gdisk = load(a.online, "gateway")
        check(not gdisk.samefile(disk), "Disk conflict")
        network(d, g, 12345)
        gw = base(exe, g, gdisk, disk_format(img, gdisk), True)
        gw += [
            "-kernel",
            str(gdisk.parent / "openwrt-kernel.bin"),
            "-append",
            kernel.ARGS[1].strip('"'),
            "-display",
            "none",
            "-monitor",
            "stdio",
            "-serial",
            "null",
        ]
    if a.check:
        print("Validated local disk layout and prerequisites. No VM started.")
        return 0
    if a.online:
        return run_pair((d, cmd), (g, gw))
    return subprocess.run(cmd + ["-nic", "none"]).returncode


if __name__ == "__main__":
    raise SystemExit(main())
