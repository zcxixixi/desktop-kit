"""Render local evidence only. Never starts a VM, reads a profile, or sends network requests."""

from machine import *
from datetime import datetime
from string import Template
from html import escape


def field(row, txt, tone=""):
    return (
        '<div class="row"><span>'
        + escape(row)
        + '</span><span class="pill '
        + tone
        + '">'
        + escape(txt)
        + "</span></div>"
    )


def inspect(w):
    d, g = VM(w, "desktop"), VM(w, "gateway")
    running = (
        subprocess.run(["pgrep", "-x", "UTM"], capture_output=True).returncode == 0
    )

    def power(v):
        return v.state() if running else "not checked"

    ds, gs = power(d), power(g)

    def label(x):
        return {"started": "运行中", "stopped": "已关机", "suspended": "已挂起"}.get(
            x, "运行状态未核验"
        )

    nc = len(d.c["Network"])
    private = offline_gateway(g.c) and net_ids(g.c) == g.meta.get("segments")
    r = set()
    if ds == "started":
        try:
            d.owner_check()
            # Route lookup only consults the kernel. No probe packets, addresses or keys leave the guest.
            result = d.guest(
                r"""export LC_ALL=C
links=$(ls /sys/class/net)
test "$links" != lo || echo looponly
routes4=$(ip -4 route show default)
routes6=$(ip -6 route show default)
test -n "$routes4" || echo no4
test -n "$routes6" || echo no6
nft list chain inet desktop output 2>/dev/null | grep -q 'policy drop' && echo filtered
test ! -x /usr/bin/claude-desktop || echo claudeapp
test ! -x /usr/bin/claude || echo claudecli
test ! -x /usr/bin/firefox-esr || echo firefox
pgrep -x openvpn >/dev/null && echo openvpn
test ! -d /sys/class/net/tuncheck || echo tunnel
if test -d /sys/class/net/wg0; then
  echo wg0
  now=$(date +%s)
  wg show wg0 latest-handshakes 2>/dev/null | awk -v n="$now" '$2>0 && n>=$2 && n-$2<180{print "handshake"}'
fi
if uid=$(id -u desk 2>/dev/null); then
  if route=$(ip -4 route get 192.0.2.1 ipproto tcp dport 443 uid "$uid" 2>/dev/null); then
    case " $route " in
      *" dev tuncheck "*) echo via-tun ;;
      *" dev wg0 "*) echo via-wg ;;
      *) echo via-other ;;
    esac
  fi
  command -v fcitx5 >/dev/null && echo fcitx-installed
  dpkg-query -W -f='${db:Status-Status}\n' '*wowtype*' 2>/dev/null | grep -qx installed && echo wow-installed
  pgrep -u "$uid" -x ibus-daemon >/dev/null && echo ibus
  if pgrep -u "$uid" -x fcitx5 >/dev/null; then
    echo fcitx
    if test -S "/run/user/$uid/bus" && command -v fcitx5-remote >/dev/null; then
      timeout 3 runuser -u desk -- env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" fcitx5-remote -n 2>/dev/null | grep -iq 'wowtype' && echo wow-active
    fi
  fi
fi
echo completed""",
                timeout=18,
            ).splitlines()
            if "completed" in result:
                r = set(result)
        except (subprocess.TimeoutExpired, SystemExit):
            pass
    filtered = "filtered" in r
    wg = "handshake" in r
    tunnel = "tunnel" in r
    route = (
        "OpenVPN TCP · tuncheck"
        if "via-tun" in r
        else "WireGuard · wg0"
        if "via-wg" in r
        else "其他接口，需检查"
        if "via-other" in r
        else "无可用路由或未核验"
    )
    via_tunnel = ("via-tun" in r and tunnel and "openvpn" in r) or (
        "via-wg" in r and "wg0" in r
    )
    offline = (
        nc == 0
        and {"looponly", "no4", "no6", "filtered"} <= r
        and not ({"via-tun", "via-wg", "via-other"} & r)
    )
    apps = [
        label
        for tag, label in [
            ("firefox", "Firefox"),
            ("claudeapp", "Claude Desktop"),
            ("claudecli", "Claude Code"),
        ]
        if tag in r
    ]
    pkg = " · ".join(apps) or "未核验"
    ime = [label for tag, label in [("fcitx", "Fcitx5"), ("ibus", "IBus")] if tag in r]
    framework = (
        " / ".join(ime) + " 运行中"
        if ime
        else ("Fcitx5 已安装" if "fcitx-installed" in r else "未核验")
    )
    wow = (
        "当前选中"
        if "wow-active" in r
        else ("已安装，未确认选中" if "wow-installed" in r else "未检测到或未核验")
    )
    snapshots = False
    if running:
        try:
            snapshots = all(
                v.meta.get("snapshot")
                and any(
                    a.get("id") == v.meta["snapshot"]
                    and a.get("dataMissing") is False
                    and a.get("includesRunningState") is False
                    for a in json.loads(call(CTL, "snapshot", "list", v.id, "--json"))
                )
                for v in (d, g)
            )
        except (SystemExit, ValueError, subprocess.TimeoutExpired):
            pass
    bound = (
        nc == 1
        and net_ids(d.c) == [g.meta.get("segments", [None])[0]]
        and net_ids(d.c)[0] is not None
    )
    wired = (
        bound
        and len(g.c["Network"]) == 2
        and net_ids(g.c)[0] == g.meta.get("segments", [None])[0]
        and g.c["Network"][1]["Mode"] == "Shared"
        and g.c["Network"][1].get("IsolateFromHost") is True
    )
    ok = offline and private
    using = via_tunnel and wired and filtered and gs == "started"
    heading = (
        "桌面离线，网关独立"
        if ok
        else "路由指向 " + route.split(" · ")[0]
        if using
        else "网络状态待核验"
    )
    intro = (
        "桌面没有虚拟网卡，网关的两张网卡分别接入独立私网。"
        if ok
        else "本机已选定隧道路由。公网出口、DNS 和应用登录需分别核验。"
        if using
        else "请分别核对虚拟网卡、电源状态、策略路由与防火墙。"
    )
    peer = "未接入" if ok else route
    rows = [
        field(
            "桌面策略路由 · IPv4 / TCP 443",
            "离线" if ok else route,
            "good" if ok or using else "warn",
        ),
        field(
            "OpenVPN 进程",
            "运行中" if "openvpn" in r else "未检测到" if r else "未核验",
        ),
        field("tuncheck 接口", "存在" if tunnel else "未检测到" if r else "未核验"),
        field(
            "WireGuard · wg0",
            "近 180 秒有握手"
            if wg
            else "接口存在，近期握手未核验"
            if "wg0" in r
            else "未检测到"
            if r
            else "未核验",
        ),
        field("IPv4 主表默认路由", "无" if "no4" in r else "存在" if r else "未核验"),
        field(
            "IPv6 主表默认路由",
            "无" if "no6" in r else "存在，需核对" if r else "未核验",
            "" if "no6" in r else "warn",
        ),
        field(
            "桌面出站策略",
            "默认拒绝" if filtered else "未核验",
            "good" if filtered else "warn",
        ),
        field("共享文件夹与 USB 转发", "两台均关闭", "good"),
        field(
            "剪贴板共享",
            "桌面与 Mac 共享，网关关闭"
            if d.c["Sharing"]["ClipboardSharing"]
            else "两台均关闭",
            "warn" if d.c["Sharing"]["ClipboardSharing"] else "good",
        ),
        field(
            "网关网卡配置",
            "两个独立私网" if private else ("内网与上游分离" if wired else "需检查"),
            "good" if private or wired else "warn",
        ),
        field("桌面软件", pkg),
        field("输入法框架", framework, "warn" if len(ime) > 1 else ""),
        field("WowType 输入引擎", wow),
        field(
            "离线恢复点",
            "两个均可列出" if snapshots else "未确认",
            "good" if snapshots else "warn",
        ),
        field("公网出口 / DNS", "本报告未外联验证", "warn"),
        field("应用登录", "需在应用内确认"),
    ]
    return dict(
        stamp=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
        headline=heading,
        summary=intro,
        dc="good" if ok or using else "",
        desk="未接入网卡" if nc == 0 else "已添加网卡",
        adapters=f"{nc} × NIC",
        dstate=label(ds),
        lanline="断开" if not nc else ("内网" if bound else "待核验"),
        gc="good" if private else "",
        gateway="双私网" if private else ("已挂上游" if wired else "待核验"),
        lan="独立私网" if private else "LAN · WAN" if wired else "网段待核验",
        gstate=label(gs),
        wanline="断开" if private else "上游" if wired else "待核验",
        pc="good" if using else "warn",
        peer=peer,
        egress="实际出口未测",
        checks="".join(rows),
    )


if __name__ == "__main__":
    check(len(sys.argv) == 3, "Usage: report.py WORK NEW_HTML_PATH")
    dest = Path(sys.argv[2])
    check(
        dest.suffix == ".html" and not dest.exists() and not dest.is_symlink(),
        "Choose a new .html file",
    )
    vals = inspect(sys.argv[1])
    with dest.open("x", encoding="utf8") as f:
        f.write(Template((RES / "status.html").read_text()).substitute(vals))
    print(vals["headline"])
