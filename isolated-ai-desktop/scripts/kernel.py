"""Boot the official ARM64 kernel directly, leaving the released guest root partition intact."""

import uuid, hashlib, shutil

DIGEST = "10380bc7e628ab16c5a946894b42739d8ed00eebdb41b963776e14e689ece711"
ARGS = [
    "-append",
    '"root=/dev/vda2 rootwait rootfstype=ext4 rw console=tty0 console=ttyAMA0,115200"',
]


def verified(path):
    return (
        not path.is_symlink()
        and path.is_file()
        and hashlib.sha256(path.read_bytes()).hexdigest() == DIGEST
    )


def attach(c, wd, bundle):
    src = wd / "images" / "generic-kernel.bin"
    dst = bundle / "Data" / "openwrt-kernel.bin"
    if not verified(src) or dst.exists() or dst.is_symlink() or len(c["Drive"]) != 1:
        raise SystemExit("Check OpenWrt kernel or existing disks")
    shutil.copyfile(src, dst)
    dst.chmod(0o600)
    c["Drive"].append(
        dict(
            Identifier=str(uuid.uuid4()).upper(),
            ImageName=dst.name,
            ImageType="LinuxKernel",
            Interface="None",
            InterfaceVersion=1,
            ReadOnly=True,
        )
    )
    c["QEMU"]["UEFIBoot"] = False
    c["QEMU"]["AdditionalArguments"] = ARGS.copy()
    return c


def direct(c):
    return (
        c["QEMU"].get("UEFIBoot") is False
        and c["QEMU"]["AdditionalArguments"] == ARGS
        and len(c["Drive"]) == 2
        and c["Drive"][1].get("ImageName") == "openwrt-kernel.bin"
        and c["Drive"][1].get("ImageType") == "LinuxKernel"
        and c["Drive"][1].get("ReadOnly") is True
    )
