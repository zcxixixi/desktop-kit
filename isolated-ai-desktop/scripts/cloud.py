"""Shared Debian cloud-init definition for all supported hosts."""

import base64
import sys
from pathlib import Path

RES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets"


def config(args, instance, hashed):
    files = []

    def asset(path, val, mode="0644"):
        files.append(
            dict(
                path=path,
                permissions=mode,
                encoding="b64",
                content=base64.b64encode(val.encode()).decode(),
            )
        )

    def source(url, suites):
        return f"Types: deb\nURIs: https://{url}\nSuites: {suites}\nComponents: main\nSigned-By: /usr/share/keyrings/debian-archive-keyring.gpg\n"

    regular = (
        "deb.debian.org/debian"
        if args.mirror == "debian"
        else "mirrors.ustc.edu.cn/debian"
    )
    security = (
        "deb.debian.org/debian-security"
        if args.mirror == "debian"
        else "mirrors.ustc.edu.cn/debian-security"
    )
    asset(
        "/etc/apt/sources.list.d/desktop.sources",
        source(regular, "trixie trixie-updates")
        + "\n"
        + source(security, "trixie-security"),
    )
    asset(
        "/etc/apt/apt.conf.d/80-desktop",
        'Acquire::Retries "4";\nAcquire::Languages "none";\nAcquire::https::Timeout "40";\n',
    )
    for k, value in {
        "instance": instance,
        "locale": args.locale,
        "application": args.app,
    }.items():
        asset("/etc/isolated-desktop/" + k, value + "\n")
    asset(
        "/etc/lightdm/lightdm.conf.d/60-desktop.conf",
        "[Seat:*]\ngreeter-hide-users=false\nallow-guest=false\nuser-session=xfce\n",
    )
    asset(
        "/etc/systemd/resolved.conf.d/80-desktop.conf",
        "[Resolve]\nLLMNR=no\nMulticastDNS=no\nFallbackDNS=\n",
    )
    asset(
        "/etc/xdg/autostart/ibus-desktop.desktop",
        "[Desktop Entry]\nType=Application\nName=IBus\nExec=ibus-daemon -drx\nOnlyShowIn=XFCE;\nNoDisplay=true\n",
    )
    asset(
        "/usr/local/sbin/prepare-desktop",
        (RES / "debian.sh").read_text(encoding="utf-8"),
        "0700",
    )
    # A short bootstrap window for signed packages; no user accounts or provider credentials are transmitted.
    conf = dict(
        hostname="workstation",
        manage_etc_hosts=True,
        timezone=args.timezone,
        disable_root=True,
        ssh_pwauth=False,
        users=[
            dict(
                name="desk",
                gecos="Desktop",
                groups=["sudo", "audio", "video", "plugdev"],
                shell="/bin/bash",
                lock_passwd=False,
                passwd=hashed,
            )
        ],
        bootcmd=[
            [
                "sh",
                "-c",
                "systemctl mask --now ssh.service ssh.socket 2>/dev/null || true",
            ]
        ],
        apt=dict(preserve_sources_list=True),
        write_files=files,
        runcmd=[["/usr/local/sbin/prepare-desktop"]],
    )
    return conf
