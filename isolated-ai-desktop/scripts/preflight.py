"""Read-only system preflight, without starting UTM or downloading anything."""

import json, os, platform, shutil, subprocess, sys, re
from pathlib import Path


def probe():
    key = platform.system()
    chip = platform.machine()
    if key in ("Linux", "Windows"):
        import native

        missing = [x for x in (native.EXE, "qemu-img") if not shutil.which(x)]
        if native.ARM and not native.firmware(shutil.which(native.EXE)):
            missing.append("ARM64 UEFI")
        return dict(
            platform=key,
            arch=chip,
            adapter="QEMU",
            missing=missing,
            result="NEEDS_REVIEW" if missing or not native.ARCH else "READY_FOR_PLAN",
            changed=False,
        )
    if key != "Darwin" or chip != "arm64":
        return {"platform": key, "arch": chip, "result": "NO_ADAPTER", "changed": False}
    from create import call, CTL, STORE

    missing = [
        tool
        for tool in [
            "uv",
            "openssl",
            "osascript",
            "hdiutil",
            "curl",
            "pgrep",
            "shasum",
            "expect",
            "gzip",
            "netstat",
            "cmp",
        ]
        if not shutil.which(tool)
    ]
    if not CTL.is_file():
        missing.append("UTM")
    else:
        bundle = CTL.parents[2]
        try:
            call("codesign", "--verify", "--deep", "--strict", bundle)
            plist = bundle / "Contents/Info.plist"
            v = call("plutil", "-extract", "CFBundleShortVersionString", "raw", plist)
            if not v.startswith("5."):
                missing.append("UTM 5.x")
        except SystemExit:
            missing.append("signed UTM 5")
    if "openssl" not in missing and "OpenSSL 3." not in call("openssl", "version"):
        missing.append("openssl@3 on PATH")
    if call("/usr/sbin/sysctl", "-n", "kern.hv_support") != "1":
        missing.append("Hypervisor")
    free = shutil.disk_usage(STORE if STORE.is_dir() else Path.home()).free // 2**30
    mem = int(call("/usr/sbin/sysctl", "-n", "hw.memsize")) // 2**30
    if free < 15:
        missing.append("15 GiB free for staging and installation")
    if mem < 8:
        missing.append("at least 8 GiB RAM for this layout")
    version = platform.mac_ver()[0]
    if int(version.split(".")[0]) < 26:
        missing.append("macOS 26 or later for this tested workflow")
    return dict(
        platform=key,
        arch=chip,
        macOS=version,
        ramGiB=mem,
        freeGiB=free,
        missing=missing,
        result="NEEDS_REVIEW" if missing else "READY_FOR_PLAN",
        utmRunning=subprocess.run(
            ["pgrep", "-x", "UTM"], stdout=subprocess.DEVNULL
        ).returncode
        == 0,
        changed=False,
    )


if __name__ == "__main__":
    info = probe()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    sys.exit(0 if info["result"] == "READY_FOR_PLAN" else 2)
