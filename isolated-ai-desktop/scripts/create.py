"""Register fresh UTM guests using the vendor AppleScript bridge. Never delete an existing VM."""

from pathlib import Path
import hashlib, json, os, platform, plistlib, re, shutil, subprocess, sys, uuid

SCRIPTS = Path(__file__).resolve().parent
CTL = Path("/Applications/UTM.app/Contents/MacOS/utmctl")
STORE = Path.home() / "Library/Containers/com.utmapp.UTM/Data/Documents"


def check(flag, msg):
    if not flag:
        raise SystemExit(msg)


def call(*args, timeout=120):
    r = subprocess.run(
        [str(x) for x in args], capture_output=True, text=True, timeout=timeout
    )
    if r.returncode:
        raise SystemExit(
            f"{Path(str(args[0])).name} returned {r.returncode}. Stop and inspect this phase. Do not retry creation blindly."
        )
    return r.stdout.strip()


def check_input(role, src):
    expected = {
        "desktop": (
            "sha512",
            "659b0c994ed75fc74aeeb1b199b25c584caac2128726546343165e9b5bf5598f838cd6ed72c0a8114498722b796bb5cb3b39fce2a7c435f7f431b3ba03b10a9d",
        ),
        "gateway": (
            "sha256",
            "bc3e6a2f3393836725d6a1783491a989a6f24dfbb15bc95448117d8b93977b2d",
        ),
    }
    img = src if role == "desktop" else src.with_suffix(".img.gz")
    check(
        img.is_file()
        and not img.is_symlink()
        and src.is_file()
        and not src.is_symlink(),
        "Missing validated image",
    )
    alg, want = expected[role]
    h = hashlib.new(alg)
    with img.open("rb") as f:
        for b in iter(lambda: f.read(1048576), b""):
            h.update(b)
    check(h.hexdigest() == want, "Image checksum mismatch")
    if role == "gateway":
        import gzip

        with gzip.open(img, "rb") as f, src.open("rb") as g:
            for b in iter(lambda: f.read(1048576), b""):
                check(g.read(len(b)) == b, "Image changed")
            check(not g.read(1), "Trailing image bytes")


def main():
    check(len(sys.argv) == 4, "Usage: python3 create.py WORK PREFIX desktop|gateway")
    wd = Path(sys.argv[1]).resolve()
    prefix, role = sys.argv[2:]
    check(
        re.fullmatch("[A-Za-z][A-Za-z0-9_-]{1,23}", prefix)
        and role in ("desktop", "gateway"),
        "Invalid role or prefix",
    )
    check(
        platform.system() == "Darwin" and platform.machine() == "arm64",
        "Apple Silicon Mac required",
    )
    check(
        CTL.is_file() and call(CTL, "version").startswith("5."),
        "Check UTM 5 and permissions",
    )
    check(
        wd.is_dir()
        and wd.stat().st_uid == os.getuid()
        and wd.stat().st_mode & 0o077 == 0,
        "Need a private work directory, mode 700",
    )
    check(
        shutil.disk_usage(STORE).free > 10 * 1024**3,
        "Free additional disk space before import",
    )
    name = prefix + " " + role.title()
    path = STORE / (name + ".utm")
    src = (
        wd
        / "images"
        / ("debian-arm64.qcow2" if role == "desktop" else "router-arm64.img")
    )
    check_input(role, src)
    record = wd / (role + ".json")
    pending = wd / (role + ".pending")
    check(
        not record.exists()
        and not pending.exists()
        and not path.exists()
        and not path.is_symlink(),
        "Target exists or previous import pending. Do not duplicate.",
    )
    check(
        all(
            not line.strip().casefold().endswith(" " + name.casefold())
            for line in call(CTL, "list").splitlines()
        ),
        "VM name already in use",
    )
    with pending.open("x") as f:
        json.dump({"name": name, "role": role}, f)
    print("UTM importing", role, "— wait for completion", flush=True)
    ident = call(
        "osascript", SCRIPTS / "utm.applescript", role, name, src, timeout=1900
    )
    uuid.UUID(ident)
    cfg = path / "config.plist"
    meta = plistlib.loads(cfg.read_bytes())
    check(
        not path.is_symlink()
        and meta["Information"]["UUID"] == ident
        and meta["Information"]["Name"] == name
        and call(CTL, "status", ident) == "stopped",
        "UTM identity mismatch",
    )
    check(
        len(meta["Drive"]) == 1
        and meta["Drive"][0]["ImageName"] == src.stem + ".qcow2",
        "Unexpected drive layout",
    )
    check(
        len(meta["Network"]) == (2 if role == "gateway" else 1)
        and all(n["Mode"] == "Host" for n in meta["Network"]),
        "Unexpected network",
    )
    check(not meta["QEMU"]["AdditionalArguments"], "Review extra QEMU arguments")
    path.chmod(0o700)
    (path / "Data").chmod(0o700)
    for item in (path / "Data").iterdir():
        if item.is_file() and not item.is_symlink():
            item.chmod(0o600)
    meta["Sharing"].update(
        ClipboardSharing=False, DirectoryShareMode="None", DirectoryShareReadOnly=True
    )
    meta["Input"].update(UsbSharing=False, MaximumUsbShare=0)
    for n in meta["Network"]:
        n.update(HostNetUuid=str(uuid.uuid4()).upper(), PortForward=[])
    meta["Information"]["Notes"] = "Isolated desktop | " + role
    if role == "desktop":
        meta["Network"] = []
    if role == "gateway":
        import kernel

        kernel.attach(meta, wd, path)
    tmp = wd / (role + ".new.plist")
    tmp.write_bytes(plistlib.dumps(meta))
    shutil.copyfile(tmp, cfg)
    cfg.chmod(0o600)
    tmp.unlink()
    call("osascript", SCRIPTS / "utm.applescript", "reload", name, ident)
    check(plistlib.loads(cfg.read_bytes()) == meta, "Reload drift")
    data = {
        "name": name,
        "uuid": ident,
        "disk": meta["Drive"][0]["Identifier"],
        "role": role,
        "stage": "imported",
    }
    if role == "gateway":
        data["segments"] = [n["HostNetUuid"] for n in meta["Network"]]
    with record.open("x") as f:
        json.dump(data, f)
    pending.unlink()
    print("Verified fresh, stopped and isolated", role)


if __name__ == "__main__":
    os.umask(0o077)
    main()
