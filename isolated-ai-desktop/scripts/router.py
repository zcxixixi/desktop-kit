"""Use OpenWrt UCI and firewall4 on this installation's isolated guest, via its UTM serial port."""

from machine import *
import time, ipaddress, secrets, string


def waitstop(vm):
    for _ in range(45):
        if vm.state() == "stopped":
            return
        time.sleep(1)
    raise SystemExit("Waiting for clean shutdown. Do not force-stop.")


def private(vm):
    c = vm.read()
    check(
        offline_gateway(c) and net_ids(c) == vm.meta["segments"],
        "Two original private adapters required",
    )


def boot(vm):
    import tty, select, termios

    vm.start()
    fd = os.open(vm.serial(), os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
    settings = termios.tcgetattr(fd)
    started = time.monotonic()
    buf = b""
    try:
        tty.setraw(fd, termios.TCSANOW)
        while time.monotonic() - started < 100:
            if select.select([fd], [], [], 0.6)[0]:
                part = os.read(fd, 8192)
                if not part:
                    break
                buf = (buf + part)[-32768:]
                if b"activate this console" in buf or b"OpenWrt login" in buf:
                    time.sleep(4)
                    return
            elif not buf and time.monotonic() - started > 15:
                # Already booted PTYs may contain no scrollback. Login prompt is checked by Expect.
                return
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, settings)
        finally:
            os.close(fd)
    raise SystemExit("OpenWrt console not ready. Do not send credentials.")


def console(vm, action, endpoint="0.0.0.0", port=0):
    private(vm)
    if vm.state() == "stopped":
        boot(vm)
    if action == "allow":
        addr = ipaddress.IPv4Address(endpoint)
        check(
            not addr.is_multicast and not addr.is_loopback and 1 <= int(port) <= 65535,
            "Invalid endpoint",
        )
    args = [
        "/usr/bin/expect",
        SCRIPTS / "router.exp",
        vm.serial(),
        action,
        vm.w / "gateway.pass",
        vm.meta["lan"],
        endpoint,
        str(port),
    ]
    r = subprocess.run(args, timeout=180)
    check(
        r.returncode == 0,
        f"OpenWrt {action} not complete ({r.returncode}). Inspect the named console. Do not retry a password or reset a disk automatically.",
    )
    if action != "health":
        waitstop(vm)


def configure(vm):
    vm.require("stopped")
    private(vm)
    check(vm.meta["stage"] == "imported", "Not fresh")
    key = vm.w / "gateway.pass"
    check(not key.exists(), "Existing guest credential")
    ranges = call("/usr/sbin/netstat", "-rn", "-f", "inet")
    choices = [i for i in range(70, 230) if "192.168." + str(i) not in ranges]
    check(choices, "No LAN candidate")
    lan = "192.168." + str(secrets.choice(choices)) + ".1"
    with key.open("x") as f:
        f.write(
            "".join(
                secrets.choice(string.ascii_letters + string.digits) for _ in range(24)
            )
            + "\n"
        )
    vm.save(stage="configuring", lan=lan)
    console(vm, "setup")
    vm.save(stage="configured")
    console(vm, "health")
    console(vm, "poweroff")
    vm.snapshot()
    vm.save(stage="offline")
    print("Offline OpenWrt baseline verified")


if __name__ == "__main__":
    check(len(sys.argv) == 3, "Usage: router.py WORK setup|health|poweroff")
    vm = VM(sys.argv[1], "gateway")
    action = sys.argv[2]
    if action == "setup":
        configure(vm)
    elif action in ("health", "poweroff"):
        vm.require("started")
        console(vm, action)
    else:
        raise SystemExit("Unsupported command")
