"""QEMU host adapter. No UTM metadata or host networking changes."""

import gzip
import hashlib
import os
import platform
import secrets
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from create import check
import kernel
from portable import firmware

ARCH = {"amd64": "amd64", "x86_64": "amd64", "arm64": "arm64", "aarch64": "arm64"}.get(
    platform.machine().lower()
)
ARM = ARCH == "arm64"
EXE = "qemu-system-aarch64" if ARM else "qemu-system-x86_64"
DEBIAN = "https://cloud.debian.org/images/cloud/trixie/20261217-2695/"
OPENWRT = "https://downloads.openwrt.org/releases/25.12.7/targets/"
IMAGES = {
    "debian.qcow2": (
        DEBIAN + f"debian-13-generic-{ARCH}-20261217-2695.qcow2",
        "659b0c994ed75fc74aeeb1b199b25c584caac2128726546343165e9b5bf5598f838cd6ed72c0a8114498722b796bb5cb3b39fce2a7c435f7f431b3ba03b10a9d"
        if ARM
        else "9f1a8c1fbca490070086a4c815400a9e6da6815aabe14cc855f295177feb51b4d24eb88beeafcd8979231f7b0571b03cea264aa4a1c4eb8e18fcbcf8fb953c96",
    ),
    "gateway.gz": (
        OPENWRT
        + "armsr/armv8/openwrt-25.12.7-armsr-armv8-generic-ext4-combined-efi.img.gz",
        "bc3e6a2f3393836725d6a1783491a989a6f24dfbb15bc95448117d8b93977b2d",
    )
    if ARM
    else (
        OPENWRT + "x86/64/openwrt-25.12.7-x86-64-generic-ext4-combined.img.gz",
        "968ef1e1c9aaa312048a13f175c9fe98de758b304fffa08cb9e61e182fca4821",
    ),
}
if ARM:
    IMAGES["kernel.bin"] = (
        OPENWRT + "armsr/armv8/openwrt-25.12.7-armsr-armv8-generic-kernel.bin",
        kernel.DIGEST,
    )


def fetch(name):
    url, digest = IMAGES[name]
    dest = Path(name)
    for attempt in range(3):
        h = hashlib.new("sha512" if len(digest) == 128 else "sha256")
        try:
            print("Downloading", name, flush=True)
            with urllib.request.urlopen(url, timeout=120) as r, dest.open("wb") as f:
                check(r.url.startswith("https://"), "HTTPS required")
                while data := r.read(1024**2):
                    h.update(data)
                    f.write(data)
            if h.hexdigest() == digest:
                return
        except OSError:
            if attempt == 2:
                raise
        dest.unlink(missing_ok=True)
        time.sleep(2)
    raise SystemExit("Image verification failed: " + name)


def executable():
    check(
        ARCH and platform.system() in ("Linux", "Windows"),
        "Expected x64 or ARM64 Windows/Linux",
    )
    exe = shutil.which(EXE)
    check(
        exe and shutil.which("qemu-img"),
        "Install QEMU including " + EXE + " and qemu-img",
    )
    return exe


def machine(gateway=False):
    exe = executable()
    accel = "tcg,thread=multi"
    cpu = "max"
    if platform.system() == "Linux" and os.access("/dev/kvm", os.R_OK | os.W_OK):
        accel, cpu = "kvm", "host"
    if platform.system() == "Windows" and not ARM:
        accel = "whpx"
        cpu = "qemu64"
    args = [exe, "-nodefaults", "-machine", "virt" if ARM else "q35", "-accel", accel]
    if accel == "whpx":
        args += ["-accel", "tcg,thread=multi"]
    args += [
        "-cpu",
        cpu,
        "-m",
        "1024" if gateway else "4096",
        "-smp",
        "1" if gateway else "2",
        "-device",
        "virtio-rng-pci",
    ]
    if ARM and gateway:
        check(kernel.verified(Path("kernel.bin")), "Invalid kernel")
        args += ["-kernel", "kernel.bin", "-append", kernel.ARGS[1].strip('"')]
    if ARM and not gateway:
        bios = firmware(exe)
        check(bios, "Install AArch64 UEFI firmware")
        args += ["-bios", str(bios)]
    return args


def disk(name, fmt="qcow2", snapshot=False):
    return [
        "-drive",
        f"file={name},if=virtio,format={fmt}" + (",snapshot=on" if snapshot else ""),
    ]


def gateway_install():
    from pexpect.popen_spawn import PopenSpawn

    fetch("gateway.gz")
    if ARM:
        fetch("kernel.bin")
    with gzip.open("gateway.gz", "rb") as src, open("gateway.img", "xb") as dst:
        shutil.copyfileobj(src, dst)
    Path("gateway.gz").unlink()
    args = (
        machine(True)
        + disk("gateway.img", "raw")
        + ["-display", "none", "-serial", "stdio", "-monitor", "none"]
    )
    for i in range(2):
        args += [
            "-netdev",
            f"hubport,id=n{i},hubid={i}",
            "-device",
            f"virtio-net-pci,netdev=n{i}",
        ]
    child = PopenSpawn(args, encoding="utf-8", codec_errors="replace", timeout=160)

    def step(cmd):
        child.send("(" + cmd + ") && echo OK$((40+2)) || echo ERR$((40+2))\r")
        check(child.expect(["OK42", "ERR42"]) == 0, "Gateway configuration failed")

    try:
        child.expect("Please press Enter to activate this console")
        time.sleep(6)
        child.send("\r")
        child.expect("root@OpenWrt:.*#")
        step(
            "grep -q 25.12.7 /etc/openwrt_release && test $(uci get network.wan.device) = eth1 && test $(uci get network.lan.device) = br-lan"
        )
        password = secrets.token_hex(18)
        child.send("passwd root\r")
        for prompt in ["New password:", "Retype .*password:"]:
            child.expect(prompt)
            child.send(password + "\r")
        child.expect(
            "password for root changed|password changed|password updated successfully"
        )
        Path("gateway.pass").write_text(password + "\n")
        for opt in [
            "system.@system[0].ttylogin=1",
            "network.lan.ipaddr=192.168.99.1/24",
            "network.wan.auto=0",
            "network.wan6.auto=0",
            "network.wan.peerdns=0",
            "dhcp.@dnsmasq[0].noresolv=1",
            "firewall.@forwarding[0].enabled=0",
            "firewall.@zone[0].forward=REJECT",
            "firewall.@zone[0].input=REJECT",
            "firewall.@zone[1].output=REJECT",
            "firewall.uplink_dhcp=rule",
            "firewall.uplink_dhcp.name=UplinkDHCP",
            "firewall.uplink_dhcp.dest=wan",
            "firewall.uplink_dhcp.family=ipv4",
            "firewall.uplink_dhcp.proto=udp",
            "firewall.uplink_dhcp.src_port=68",
            "firewall.uplink_dhcp.dest_port=67",
            "firewall.uplink_dhcp.target=ACCEPT",
        ]:
            step("uci set " + opt)
        step("fw4 check && uci commit && sync")
        child.send("poweroff\r")
        check(child.proc.wait(timeout=60) == 0, "Gateway shutdown failed")
        print("OpenWrt configured", flush=True)
    except Exception:
        raise SystemExit(
            "OpenWrt serial provisioning failed; no network enabled"
        ) from None
    finally:
        if child.proc.poll() is None:
            child.proc.kill()
            child.proc.wait()
