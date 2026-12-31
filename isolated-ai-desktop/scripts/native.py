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
from runtime import firmware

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
    fetch("gateway.gz")
    if ARM:
        fetch("kernel.bin")
    with gzip.open("gateway.gz", "rb") as src, open("gateway.img", "xb") as dst:
        shutil.copyfileobj(src, dst)
    Path("gateway.gz").unlink()
    configure_gateway("gateway.img")


def configure_gateway(image, peer=None):
    from channel import spawn

    args = (
        machine(True)
        + disk(image, "raw")
        + ["-display", "none", "-serial", "stdio", "-monitor", "none"]
    )
    for i in range(2):
        args += [
            "-netdev",
            f"hubport,id=n{i},hubid={i}",
            "-device",
            f"virtio-net-pci,netdev=n{i}",
        ]
    child = spawn(args)

    def step(cmd):
        child.send("(" + cmd + ") && echo OK$((40+2)) || echo ERR$((40+2))\r")
        check(child.expect(["OK42", "ERR42"]) == 0, "Gateway configuration failed")

    phase = "boot"
    try:
        if peer:
            import pexpect

            phase = "login prompt"
            # The console may be announced before procd starts the login process.
            # Probe only with blank lines. Send the user and password exactly once.
            child.timeout = 30
            for _ in range(30):
                found = child.expect(
                    [
                        r"(?:OpenWrt |[a-zA-Z0-9-]+ )?login: *",
                        r"root@OpenWrt:[^\r\n]*#",
                        pexpect.TIMEOUT,
                    ],
                    timeout=4,
                )
                check(found != 1, "Refusing unprotected gateway")
                if found == 0:
                    break
                child.send("\r")
            else:
                raise SystemExit("Gateway login not available")
            phase = "login challenge"
            child.send("root\r")
            child.expect("Password:")
            phase = "authenticated prompt"
            child.send(Path("gateway.pass").read_text().strip() + "\r")
            check(
                child.expect(["root@OpenWrt:.*#", "Login incorrect", "login:"]) == 0,
                "Gateway login rejected",
            )
            phase = "peer firewall"
            host, port = peer
            for opt in [
                "vpn_peer=rule",
                "vpn_peer.name=VPNPeer",
                "vpn_peer.src=lan",
                "vpn_peer.dest=wan",
                "vpn_peer.family=ipv4",
                "vpn_peer.proto=udp",
                "vpn_peer.dest_ip=" + host,
                "vpn_peer.dest_port=" + str(port),
                "vpn_peer.target=ACCEPT",
            ]:
                step("uci set firewall." + opt)
            step("fw4 check && uci set network.wan.auto=1 && uci commit && sync")
            child.send("poweroff\r")
            check(child.proc.wait(timeout=60) == 0, "Gateway did not power off")
            return
        child.expect("Please press Enter to activate this console")
        phase = "console"
        time.sleep(6)
        child.send("\r")
        child.expect("root@OpenWrt:.*#")
        step(
            "grep -q 25.12.7 /etc/openwrt_release && test $(uci get network.wan.device) = eth1 && test $(uci get network.lan.device) = br-lan"
        )
        phase = "credential setup"
        password = secrets.token_hex(18)
        child.send("passwd root\r")
        for prompt in ["New password:", "Retype .*password:"]:
            child.expect(prompt)
            child.send(password + "\r")
        child.expect(
            "password for root changed|password changed|password updated successfully"
        )
        Path("gateway.pass").write_text(password + "\n")
        phase = "firewall"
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
    except Exception as err:
        if phase == "boot" and not peer:
            print(child.before[-450:])
        raise SystemExit(
            f"OpenWrt provisioning failed during {phase}: {type(err).__name__}"
        ) from None
    finally:
        if child.proc.poll() is None:
            child.proc.kill()
            child.proc.wait()


def iso(path, files):
    import io
    import pycdlib

    image = pycdlib.PyCdlib()
    image.new(vol_ident="CIDATA", rock_ridge="1.09", joliet=3)
    for i, (name, content) in enumerate(files.items()):
        image.add_fp(
            io.BytesIO(content),
            len(content),
            iso_path=f"/FILE{i}.DAT;1",
            rr_name=name,
            joliet_path="/" + name,
        )
    image.write(path)
    image.close()


def desktop_install(args):
    import uuid
    import json
    import base64
    from passlib.handlers.sha2_crypt import sha512_crypt
    from cloud import RES, config

    fetch("debian.qcow2")
    subprocess.run(["qemu-img", "resize", "debian.qcow2", "20G"], check=True)
    password = secrets.token_hex(12)
    Path("desktop.pass").write_text(password + "\n")
    ident = str(uuid.uuid4())
    cfg = config(args, ident, sha512_crypt.using(rounds=100000).hash(password))
    serial = "ttyAMA0" if ARM else "ttyS0"

    def add(path, content, mode="0700"):
        cfg["write_files"].append(
            dict(
                path=path,
                permissions=mode,
                encoding="b64",
                content=base64.b64encode(content.encode()).decode(),
            )
        )

    for src, dest in [
        ("seal.sh", "/usr/local/sbin/seal-desktop"),
        ("locked.nft", "/etc/isolated-desktop/locked.nft"),
        ("finish.sh", "/usr/local/sbin/finish-desktop"),
    ]:
        add(dest, (RES / src).read_text(encoding="utf-8").replace("ttyS0", serial))
    add(
        "/etc/systemd/system/kit-finish.service",
        """[Unit]
After=cloud-final.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/finish-desktop
TimeoutStartSec=300
[Install]
WantedBy=multi-user.target
""",
        "0644",
    )
    cfg["runcmd"] = [
        ["systemctl", "daemon-reload"],
        ["systemctl", "start", "--no-block", "kit-finish.service"],
        ["/usr/local/sbin/prepare-desktop"],
    ]
    iso(
        "seed.iso",
        {
            "user-data": ("#cloud-config\n" + json.dumps(cfg)).encode(),
            "meta-data": ("instance-id: " + ident + "\n").encode(),
        },
    )
    cmd = (
        machine()
        + disk("debian.qcow2")
        + disk("seed.iso", "raw")
        + [
            "-display",
            "none",
            "-device",
            "virtio-gpu-pci" if ARM else "virtio-vga",
            "-serial",
            "file:setup.log",
            "-monitor",
            "none",
            "-nic",
            "user,model=virtio-net-pci,ipv6=off",
            "-device",
            "virtio-serial-pci",
            "-chardev",
            "null,id=agent",
            "-device",
            "virtserialport,chardev=agent,name=org.qemu.guest_agent.0",
        ]
    )
    print("Installing Debian desktop", flush=True)
    try:
        with subprocess.Popen(cmd, stdin=subprocess.DEVNULL) as process:
            try:
                pending = b""
                end = time.monotonic() + 5400
                seen = set()
                while process.poll() is None:
                    check(time.monotonic() < end, "Installation timed out")
                    time.sleep(3)
                    if not Path("setup.log").exists():
                        continue
                    pending = Path("setup.log").read_bytes()
                    for stage in (
                        b"Linux version",
                        b"Cloud-init v.",
                        b"repositories",
                        b"desktop",
                        b"locales",
                        b"signed-packages",
                        b"verify",
                        b"installed",
                        b"KIT_SEALED",
                    ):
                        marker = (
                            stage
                            if stage
                            in (b"Linux version", b"Cloud-init v.", b"KIT_SEALED")
                            else b"KIT_STEP " + stage
                        )
                        if stage not in seen and marker in pending:
                            print("Debian:", stage.decode(), flush=True)
                            seen.add(stage)
                log = (
                    Path("setup.log").read_bytes()
                    if Path("setup.log").exists()
                    else b""
                )
                if process.returncode or b"KIT_SEALED" not in log:
                    for line in log.decode(errors="replace").splitlines():
                        if any(
                            x in line
                            for x in (
                                "KIT_ERROR",
                                "E: ",
                                "Err:",
                                "Failed to fetch",
                                "is not available",
                                "not found",
                                "No space left",
                                "KIT_FAILED",
                                "Could not resolve",
                            )
                        ):
                            print(line[-160:])
                    raise SystemExit(
                        "Desktop provisioning failed. Inspect private setup.log."
                    )
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    finally:
        Path("seed.iso").unlink(missing_ok=True)
    Path("setup.log").unlink(missing_ok=True)
    print("Debian sealed", flush=True)
