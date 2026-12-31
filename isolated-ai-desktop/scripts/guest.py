"""QEMU Guest Agent over private stdin/stdout. No host port or guest SSH."""

import base64
import json
import time
from contextlib import contextmanager

from create import check
from native import machine, disk


class Agent:
    def __init__(self, child):
        self.child = child

    def rpc(self, cmd, timeout=30, **args):
        request = json.dumps({"execute": cmd, "arguments": args})
        self.child.send(request + "\n")
        self.child.expect(r'\{"(?:return|error)":[^\r\n]*\}\r?\n', timeout=timeout)
        data = json.loads(self.child.after)
        check("return" in data, "Guest agent rejected request")
        return data["return"]

    def guest(self, cmd, data=None, timeout=90):
        args = {"path": "/bin/sh", "arg": ["-ec", cmd], "capture-output": True}
        if data is not None:
            args["input-data"] = base64.b64encode(data).decode()
        pid = self.rpc("guest-exec", **args)["pid"]
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            status = self.rpc("guest-exec-status", pid=pid)
            if status.get("exited"):
                check(
                    status.get("exitcode") == 0,
                    "Guest configuration or health check failed",
                )
                return base64.b64decode(status.get("out-data", "")).decode().strip()
            time.sleep(0.5)
        raise SystemExit("Guest operation timed out")


@contextmanager
def offline(image):
    from pexpect.popen_spawn import PopenSpawn
    import pexpect

    args = (
        machine()
        + disk(image)
        + [
            "-device",
            "virtio-gpu-pci",
            "-nic",
            "none",
            "-display",
            "none",
            "-monitor",
            "none",
            "-serial",
            "null",
            "-device",
            "virtio-serial-pci",
            "-chardev",
            "stdio,id=agent,signal=off",
            "-device",
            "virtserialport,chardev=agent,name=org.qemu.guest_agent.0",
        ]
    )
    child = PopenSpawn(args, encoding="utf-8", codec_errors="replace")
    agent = Agent(child)
    ready = False
    try:
        for _ in range(90):
            try:
                agent.rpc("guest-ping", timeout=5)
                ready = True
                break
            except pexpect.TIMEOUT:
                pass
        check(ready, "No QEMU guest agent after boot")
        # Drain delayed ping replies before sending guest-exec.
        agent.child.send('{"execute":"guest-sync","arguments":{"id":1001}}\n')
        agent.child.expect(r'"return": *1001\}\r?\n')
        yield agent
    except Exception:
        raise SystemExit(
            "Guest agent unavailable; no console output disclosed"
        ) from None
    finally:
        if child.proc.poll() is None:
            try:
                if ready:
                    child.send('{"execute":"guest-shutdown"}\n')
                    child.proc.wait(timeout=120)
            finally:
                if child.proc.poll() is None:
                    child.proc.kill()
                    child.proc.wait()


def verify(image):
    with offline(image) as a:
        a.guest(
            """test -f /etc/isolated-desktop/sealed
test "$(ls /sys/class/net)" = lo
test -x /usr/bin/firefox-esr
test -x /usr/bin/xfdesktop
test -f /etc/cloud/cloud-init.disabled
! systemctl is-active --quiet ssh
nft list chain inet desktop output | grep -q 'policy drop'
for i in $(seq 1 90); do
    if systemctl is-active --quiet lightdm && pgrep -x Xorg >/dev/null; then exit 0; fi
    sleep 1
done
exit 1""",
            timeout=120,
        )
    print(
        "Offline boot verified: LightDM, Xorg, Firefox, Xfce and nftables", flush=True
    )
