"""Bound operations for one named pair. VM identities are read from local, private receipts."""

from create import *
import kernel
import tempfile, stat

os.umask(0o077)
RES = SCRIPTS.parent / "assets"


def secure(w):
    w = Path(w).absolute()
    check(
        w.is_dir()
        and not w.is_symlink()
        and w.stat().st_uid == os.getuid()
        and w.stat().st_mode & 0o077 == 0,
        "Expected a user-owned private workspace",
    )
    return w.resolve()


def write(target, blob):
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, target)


def base_checks(c, clipboard=False):
    return (
        c.get("Backend") == "QEMU"
        and c["System"]["Architecture"] == "aarch64"
        and c["QEMU"]["Hypervisor"] is True
        and (not c["QEMU"]["AdditionalArguments"] or kernel.direct(c))
        and c["Sharing"]["DirectoryShareMode"] == "None"
        and c["Sharing"]["ClipboardSharing"] is clipboard
        and c["Input"]["UsbSharing"] is False
        and c["Input"]["MaximumUsbShare"] == 0
        and all(not n["PortForward"] for n in c["Network"])
    )


def net_ids(c):
    return [
        n.get("HostNetUuid") if n.get("Mode") == "Host" else None for n in c["Network"]
    ]


def offline_gateway(c):
    ids = net_ids(c)
    try:
        return (
            base_checks(c)
            and (len(c["Drive"]) == 1 or kernel.direct(c))
            and len(ids) == 2
            and len({uuid.UUID(i) for i in ids if i}) == 2
        )
    except (ValueError, TypeError, AttributeError, KeyError, IndexError):
        return False


class VM:
    def __init__(self, wd, role):
        self.w = secure(wd)
        check(role in ("desktop", "gateway"), "Unknown VM role")
        self.receipt = self.w / (role + ".json")
        check(
            self.receipt.is_file() and not self.receipt.is_symlink(),
            "Missing local receipt, stop before any changes",
        )
        self.meta = json.loads(self.receipt.read_text())
        self.role = role
        self.name = self.meta["name"]
        self.id = self.meta["uuid"]
        uuid.UUID(self.id)
        check(
            self.meta["role"] == role
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,23} " + role.title(), self.name),
            "Receipt mismatch",
        )
        self.bundle = STORE / (self.name + ".utm")
        self.cfg = self.bundle / "config.plist"
        self.read()

    def read(self):
        check(
            not self.bundle.is_symlink() and not self.cfg.is_symlink(),
            "Linked bundle not supported",
        )
        c = plistlib.loads(self.cfg.read_bytes())
        check(
            c["Information"]["UUID"] == self.id
            and c["Information"]["Name"] == self.name,
            "VM identity changed",
        )
        check(
            c["Drive"]
            and c["Drive"][0]["Identifier"] == self.meta["disk"]
            and c["Drive"][0]["ImageType"] == "Disk",
            "Wrong primary disk",
        )
        check(
            base_checks(
                c, self.role == "desktop" and self.meta.get("clipboard") is True
            ),
            "Isolation settings changed. Review in UTM.",
        )
        if kernel.direct(c):
            check(
                self.role == "gateway"
                and kernel.verified(self.bundle / "Data" / "openwrt-kernel.bin"),
                "Kernel mismatch",
            )
        self.c = c
        return c

    def save(self, **kwargs):
        self.meta.update(**kwargs)
        write(self.receipt, json.dumps(self.meta, indent=2).encode())

    def state(self):
        return call(CTL, "status", self.id)

    def require(self, status):
        check(self.state() == status, "Unexpected power state. Required: " + status)
        self.read()

    def apply(self, c):
        self.require("stopped")
        check(
            base_checks(
                c, self.role == "desktop" and self.meta.get("clipboard") is True
            )
            and c["Information"]["UUID"] == self.id,
            "Unsafe configuration",
        )
        old = self.cfg.read_bytes()
        write(self.cfg, plistlib.dumps(c))
        try:
            call("osascript", SCRIPTS / "utm.applescript", "reload", self.name, self.id)
            self.read()
            check(self.c == c, "Configuration changed during reload")
        except BaseException:
            if self.state() == "stopped":
                write(self.cfg, old)
                call(
                    "osascript",
                    SCRIPTS / "utm.applescript",
                    "reload",
                    self.name,
                    self.id,
                )
            raise

    def guest(self, cmd, data=None, timeout=90):
        check(self.role == "desktop", "Wrong VM")
        args = [CTL, "exec", self.id]
        if data is not None:
            args.append("--input")
        args += ["--cmd", "/bin/sh", "-ec", cmd]
        p = subprocess.run(
            args,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        if p.returncode:
            raise SystemExit(
                "Guest check failed or agent not ready. No output exposed. Code "
                + str(p.returncode)
            )
        return p.stdout.decode(errors="replace").strip()

    def owner_check(self):
        check(
            self.guest("cat /etc/isolated-desktop/instance") == self.id,
            "Guest marker does not match UTM",
        )

    def start(self):
        self.require("stopped")
        call(CTL, "start", self.id, timeout=120)

    def serial(self):
        self.require("started")
        import time

        for attempt in range(3):
            try:
                tty = call(
                    "osascript",
                    SCRIPTS / "utm.applescript",
                    "serial",
                    self.name,
                    self.id,
                    timeout=12,
                )
                if tty:
                    break
            except (SystemExit, subprocess.TimeoutExpired):
                if attempt == 2:
                    raise
            time.sleep(1)
        check(re.fullmatch("/dev/ttys[0-9]+", tty), "No UTM serial port")
        return tty

    def snapshot(self):
        self.require("stopped")
        name = "Offline baseline"
        snaps = json.loads(call(CTL, "snapshot", "list", self.id, "--json"))
        check(
            not any(s.get("name") == name for s in snaps),
            "Existing snapshot; do not overwrite",
        )
        call(CTL, "snapshot", "create", self.id, "--name", name, timeout=300)
        snaps = json.loads(call(CTL, "snapshot", "list", self.id, "--json"))
        matches = [
            s
            for s in snaps
            if s["name"] == name
            and s.get("dataMissing") is False
            and s.get("includesRunningState") is False
        ]
        check(len(matches) == 1, "Cannot verify baseline")
        self.save(snapshot=matches[0]["id"])
