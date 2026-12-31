"""Build one per-install NoCloud data disk for a new Debian VM and start the package-only phase."""

from machine import *
import secrets, string, argparse, gzip, base64, warnings, zoneinfo


def secret():
    return "".join(
        secrets.choice(string.ascii_letters + string.digits) for _ in range(24)
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("work")
    p.add_argument("--app", choices=["claude", "browser"], required=True)
    p.add_argument("--locale", choices=["en_US.UTF-8", "zh_CN.UTF-8"], required=True)
    p.add_argument("--mirror", choices=["debian", "ustc"], default="debian")
    p.add_argument("--timezone", default="UTC")
    p.add_argument("--allow-install-network", action="store_true", required=True)
    args = p.parse_args()
    zoneinfo.ZoneInfo(args.timezone)
    vm = VM(args.work, "desktop")
    vm.require("stopped")
    check(
        vm.meta["stage"] == "imported"
        and not vm.c["Network"]
        and len(vm.c["Drive"]) == 1,
        "Must be a fresh isolated import",
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        from pyfatfs.PyFatFS import PyFatFS
    w = vm.w
    seed = w / "cidata.img"
    key = w / "desktop.pass"
    check(
        not any(f.exists() for f in [key, seed, w / "cidata.dmg"]),
        "Existing credentials or seed; do not overwrite",
    )
    openssl = shutil.which("openssl")
    check(
        openssl and "OpenSSL 3." in call(openssl, "version"),
        "Install OpenSSL 3 and put it on PATH",
    )
    secretvalue = secret()
    hashed = subprocess.run(
        [openssl, "passwd", "-6", "-stdin"],
        text=True,
        input=secretvalue + "\n",
        capture_output=True,
        check=True,
    ).stdout.strip()
    check(hashed.startswith("$6$"), "No suitable local password hash")
    from cloud import config
    conf = config(args, vm.id, hashed)
    call(
        "hdiutil",
        "create",
        "-size",
        "8m",
        "-fs",
        "MS-DOS",
        "-layout",
        "NONE",
        "-volname",
        "CIDATA",
        w / "cidata.dmg",
    )
    (w / "cidata.dmg").rename(seed)
    data = {
        "user-data": (
            "#cloud-config\n" + json.dumps(conf, ensure_ascii=True, indent=1) + "\n"
        ).encode(),
        "meta-data": (
            "instance-id: " + vm.id + "\nlocal-hostname: workstation\n"
        ).encode(),
    }
    with PyFatFS(str(seed)) as disk:
        for n, b in data.items():
            disk.writebytes(n, b)
    with PyFatFS(str(seed), read_only=True) as disk:
        for n, b in data.items():
            check(disk.readbytes(n) == b, "Invalid seed media")
    with key.open("x") as f:
        f.write(secretvalue + "\n")
    vm.save(stage="media-prepared", app=args.app, locale=args.locale)
    call(
        "osascript",
        SCRIPTS / "utm.applescript",
        "seed",
        vm.name,
        vm.id,
        vm.meta["disk"],
        seed,
        timeout=650,
    )
    c = vm.read()
    check(
        len(c["Drive"]) == 2
        and c["Drive"][1]["ImageName"] == "cidata.img"
        and not c["Network"],
        "Check NoCloud media",
    )
    vm.save(seed=c["Drive"][1]["Identifier"])
    c["Network"] = [
        dict(
            Hardware="virtio-net-pci",
            Mode="Shared",
            MacAddress="02:" + ":".join(f"{v:02X}" for v in secrets.token_bytes(5)),
            PortForward=[],
            IsolateFromHost=True,
        )
    ]
    vm.apply(c)
    vm.save(stage="installing")
    vm.start()
    print("Debian installer started. Wait for cloud-init completion before sealing.")


if __name__ == "__main__":
    main()
