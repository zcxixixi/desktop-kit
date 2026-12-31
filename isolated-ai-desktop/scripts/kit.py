"""Desktop Kit native installer and launcher."""

import argparse
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import guest
import native
import network
import runtime
import wireguard as profile
from create import check

HOME = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local/share") / "DesktopKit"
LAN = "192.168.99.1"


def save(state):
    tmp = Path("state.new")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace("state.json")


def overlay(parent, target):
    subprocess.run(
        [
            "qemu-img",
            "create",
            "-q",
            "-f",
            "qcow2",
            "-F",
            "qcow2",
            "-b",
            parent,
            target,
        ],
        check=True,
    )


def install(args):
    check(args.allow_install_network, "Installation requires temporary package access")
    ZoneInfo(args.timezone)
    check(shutil.disk_usage(".").free >= 15 * 1024**3, "Need 15 GiB available")
    native.gateway_install()
    native.desktop_install(args)
    guest.verify("debian.qcow2")
    overlay("debian.qcow2", "desktop.qcow2")
    save(dict(arch=native.ARCH, locale=args.locale, app=args.app, online=False))
    print(
        "Installed. Login: desk. Private password file:",
        Path("desktop.pass").absolute(),
    )


def connect(state, source):
    check(not state["online"], "Already configured")
    check(
        source and source.is_file() and not source.is_symlink(),
        "Provide a local WireGuard file",
    )
    try:
        if os.name == "nt":
            with source.open("rb") as f:
                values = profile.parse(f.read(8193))
        else:
            values = profile.load(source)
    except Exception:
        raise SystemExit(
            "Invalid or inaccessible profile. On Linux use file mode 600."
        ) from None
    check(profile.usable(values, LAN), "Invalid endpoint or overlapping LAN")
    macs = [
        "02:" + ":".join(f"{v:02x}" for v in secrets.token_bytes(5)) for _ in range(3)
    ]
    with open("gateway.img", "rb") as src, open("linked.img", "xb") as dest:
        shutil.copyfileobj(src, dest)
    native.configure_gateway("linked.img", values[:2])
    overlay("desktop.qcow2", "linked.qcow2")
    with guest.offline("linked.qcow2") as agent:
        network.stage(agent, LAN, values, macs[0])
    state.update(online=True, macs=macs)
    save(state)
    print("Configured offline. Run start --online to enable the uplink.")


def start(state, online):
    image = "linked.qcow2" if state["online"] else "desktop.qcow2"
    desktop = (
        native.machine()
        + native.disk(image)
        + [
            "-device",
            "virtio-gpu-pci" if native.ARM else "virtio-vga",
            "-device",
            "qemu-xhci",
            "-device",
            "usb-kbd",
            "-device",
            "usb-tablet",
            "-serial",
            "null",
            "-monitor",
            "none",
        ]
    )
    if not online:
        return subprocess.call(desktop + ["-nic", "none"])
    check(state["online"], "Configure an individual WireGuard profile first")
    macs = state["macs"]
    check(
        len(macs) == 3
        and len(set(macs)) == 3
        and all(re.fullmatch(r"02(:[0-9a-f]{2}){5}", m) for m in macs),
        "Invalid adapters",
    )
    gateway = (
        native.machine(True)
        + native.disk("linked.img", "raw", True)
        + ["-display", "none", "-monitor", "stdio", "-serial", "null"]
    )
    return runtime.launch_pair(
        desktop, gateway, lambda port: runtime.adapters(macs, port)
    )


def main():
    import filelock

    os.umask(0o077)
    if os.name == "nt":
        os.environ["PATH"] += os.pathsep + str(
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "qemu"
        )
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, default=HOME)
    actions = p.add_subparsers(dest="action", required=True)
    i = actions.add_parser("install")
    i.add_argument("--allow-install-network", action="store_true", required=True)
    i.add_argument("--app", choices=["browser", "claude"], default="browser")
    i.add_argument(
        "--locale", choices=["zh_CN.UTF-8", "en_US.UTF-8"], default="zh_CN.UTF-8"
    )
    i.add_argument("--timezone", default="UTC")
    i.add_argument("--mirror", choices=["debian", "ustc"], default="debian")
    actions.add_parser("connect").add_argument("profile", type=Path)
    actions.add_parser("start").add_argument("--online", action="store_true")
    actions.add_parser("verify")
    actions.add_parser("doctor")
    if len(sys.argv) == 1:
        print("Desktop Kit    /    " + str(HOME))
        if not (HOME / "state.json").exists():
            print("安装 Debian 桌面与 OpenWrt 网关。需要临时联网下载镜像和软件包。")
            if input("开始安装？[y/N] ").strip().lower() != "y":
                return 0
            sys.argv.extend(["install", "--allow-install-network"])
        else:
            choice = input(
                "1  离线启动    2  联网启动    3  配置网络    4  离线检查  > "
            ).strip()
            if choice == "3":
                sys.argv.extend(
                    ["connect", input("WireGuard 配置文件路径 > ").strip().strip('"')]
                )
            elif choice in ("1", "2", "4"):
                sys.argv.extend(
                    {"1": ["start"], "2": ["start", "--online"], "4": ["verify"]}[
                        choice
                    ]
                )
            else:
                return 0
    args = p.parse_args()
    if args.action == "doctor":
        print(platform.system(), native.ARCH, native.executable())
        return 0
    native.executable()
    if args.action == "connect":
        args.profile = args.profile.absolute()
    home = args.home.absolute()
    if args.action == "install":
        check(
            not home.exists(),
            "Choose a new --home directory. Existing installations are never overwritten.",
        )
        home.mkdir(mode=0o700, parents=True)
    check(
        home.is_dir() and not home.is_symlink(),
        "Expected private installation directory",
    )
    if os.name != "nt":
        check(
            home.stat().st_uid == os.getuid() and not home.stat().st_mode & 0o077,
            "Private directory required",
        )
    os.chdir(home)
    with filelock.FileLock(".running", timeout=0):
        if args.action == "install":
            return install(args)
        check(
            Path("state.json").is_file(),
            "Incomplete installation. Choose a new --home.",
        )
        state = json.loads(Path("state.json").read_text())
        check(state["arch"] == native.ARCH, "Host architecture mismatch")
        if args.action == "connect":
            return connect(state, args.profile)
        if args.action == "start":
            return start(state, args.online)
        guest.verify("linked.qcow2" if state["online"] else "desktop.qcow2")


if __name__ == "__main__":
    interactive = len(sys.argv) == 1
    try:
        sys.exit(main())
    except (SystemExit, Exception) as err:
        if interactive:
            if str(err) not in ("None", "0"):
                print(err)
            input("按回车退出")
        raise
