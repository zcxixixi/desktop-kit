"""Short, observable stages. No credential or machine output in reports."""

from machine import *
import time


def stop(vm):
    vm.require("started")
    vm.owner_check()
    # The guest agent can disappear before returning its status. UTM is authoritative.
    try:
        vm.guest("sync; systemctl --no-block poweroff", timeout=15)
    except (SystemExit, subprocess.TimeoutExpired):
        pass
    for _ in range(145):
        if vm.state() == "stopped":
            return
        time.sleep(1)
    raise SystemExit("Wait for normal shutdown; do not detach disks.")


def wait_guest(vm):
    for _ in range(45):
        try:
            vm.owner_check()
            if vm.guest("systemctl is-active --quiet lightdm && echo ok") == "ok":
                return
        except (SystemExit, subprocess.TimeoutExpired):
            pass
        time.sleep(2)
    raise SystemExit("No verified login screen on this boot. Inspect UTM.")


def status(vm):
    check(vm.state() == "started", "Desktop not running")
    vm.owner_check()
    result = vm.guest(
        "cat /run/desktop-install-step 2>/dev/null || echo waiting; cloud-init status | head -n1"
    )
    lines = result.splitlines()
    print(
        "Stage:",
        lines[0]
        if lines[0]
        in {
            "waiting",
            "repositories",
            "desktop",
            "locales",
            "signed-packages",
            "verify",
            "installed",
            "unexpected-key",
        }
        else "unknown",
    )
    print(
        "Cloud-init:",
        lines[-1]
        if lines[-1]
        in {"status: done", "status: running", "status: error", "status: disabled"}
        else "not ready",
    )
    if lines[-1] != "status: done" or lines[0] != "installed":
        raise SystemExit(2)


def seal(vm):
    vm.require("started")
    check(vm.meta["stage"] == "installing", "Wrong stage")
    status(vm)
    check(
        len(vm.c["Drive"]) == 2
        and vm.c["Drive"][1]["Identifier"] == vm.meta["seed"]
        and vm.c["Drive"][1]["ImageName"] == "cidata.img",
        "Media mismatch",
    )
    vm.guest(
        "umask 077; cat >/etc/isolated-desktop/locked.nft",
        (RES / "locked.nft").read_bytes(),
    )
    out = vm.guest("/bin/sh -se", (RES / "seal.sh").read_bytes(), 180)
    check(out.endswith("SEALED"), "Unexpected preparation result")
    vm.save(stage="sealed-in-guest")
    stop(vm)
    detach(vm)


def detach(vm):
    vm.require("stopped")
    check(vm.meta["stage"] == "sealed-in-guest", "Not sealed by this run")
    c = vm.read()
    check(
        len(c["Drive"]) == 2
        and c["Drive"][1]["Identifier"] == vm.meta["seed"]
        and c["Drive"][1]["ImageName"] == "cidata.img",
        "Not the installation disk",
    )
    c["Drive"] = c["Drive"][:1]
    c["Network"] = []
    vm.apply(c)
    for f in (vm.bundle / "Data" / "cidata.img", vm.w / "cidata.img"):
        if f.is_file() and not f.is_symlink():
            f.unlink()
    vm.save(stage="detached")
    vm.snapshot()
    vm.start()
    wait_guest(vm)
    verify(vm)


def verify(vm):
    vm.require("started")
    check(
        not vm.c["Network"] and len(vm.c["Drive"]) == 1,
        "Expected no network or installer",
    )
    vm.owner_check()
    cmd = """test -f /etc/isolated-desktop/sealed
test -f /etc/cloud/cloud-init.disabled
test ! -e /dev/vdb
test ! -e /var/lib/cloud/instance/user-data.txt
test "$(ls /sys/class/net)" = lo
test -z "$(ip -4 route show default)"
test -z "$(ip -6 route show default)"
test -z "$(findmnt -rn -t cifs,nfs,nfs4,9p,virtiofs -o FSTYPE || true)"
systemctl is-active --quiet lightdm
systemctl is-active --quiet nftables
nft list chain inet desktop output | grep -q 'policy drop'
test "$(systemctl is-enabled ssh.service || true)" = masked
test "$(systemctl is-enabled ssh.socket || true)" = masked
test -x /usr/bin/wg
test -x /usr/bin/firefox-esr
if grep -qx claude /etc/isolated-desktop/application; then
  test -x /usr/bin/claude-desktop && test -x /usr/bin/claude
fi
echo READY"""
    check(vm.guest(cmd) == "READY", "Desktop not ready")
    vm.save(stage="offline")
    print(
        "OFFLINE: one system disk, zero NICs, restricted firewall, desktop and tools ready"
    )


if __name__ == "__main__":
    actions = dict(status=status, seal=seal, verify=verify, stop=stop, detach=detach)
    check(
        len(sys.argv) == 3 and sys.argv[2] in actions,
        "Usage: desktop.py WORK status|seal|verify|stop|detach",
    )
    actions[sys.argv[2]](VM(sys.argv[1], "desktop"))
