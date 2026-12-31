"""Synthetic disks only. --smoke exercises QEMU without executing guest code."""

import plistlib
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import portable as p
import preflight


def test():
    for system in ("Windows", "Linux"):
        with patch("platform.system", return_value=system):
            assert preflight.probe()["adapter"] == "QEMU"
    segment = str(uuid.uuid4())

    def nic(i):
        return dict(
            MacAddress=f"02:00:00:00:00:0{i}",
            Mode="Host",
            HostNetUuid=segment,
            PortForward=[],
        )

    d = dict(
        Backend="QEMU",
        System=dict(Architecture="aarch64"),
        Sharing=dict(DirectoryShareMode="None"),
        Input=dict(UsbSharing=False),
        QEMU=dict(AdditionalArguments=[], UEFIBoot=True),
        Drive=[dict(ImageName="os.img", ImageType="Disk")],
        Information=dict(Name="Test Desktop", UUID=str(uuid.uuid4())),
        Network=[nic(1)],
    )
    g = dict(
        Information=dict(Name="Test Gateway", UUID=str(uuid.uuid4())),
        Network=[nic(2), dict(nic(3), Mode="Shared", IsolateFromHost=True)],
    )
    dn, gn = p.network(d, g, 23456)
    assert "user" not in str(dn) and "127.0.0.1" in str(gn)
    for obj, key, bad in [
        (d["Network"][0], "HostNetUuid", str(uuid.uuid4())),
        (g["Network"][1], "PortForward", [1]),
        (g["Network"][1], "IsolateFromHost", False),
        (g["Network"][0], "MacAddress", nic(1)["MacAddress"]),
    ]:
        with patch.dict(obj, {key: bad}):
            try:
                p.network(d, g, 23456)
            except SystemExit:
                continue
            raise AssertionError(key)
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp)
        (bundle / "Data").mkdir()
        (bundle / "config.plist").write_bytes(plistlib.dumps(d))
        disk = bundle / "Data/os.img"
        disk.write_bytes(bytes(1048576))
        assert p.load(bundle, "desktop") == (d, disk)
        with patch.dict(d["System"], MemorySize=3072, CPUCount=3):
            cmd = p.base("qemu", d, disk, "raw", False)
            assert cmd[cmd.index("-m") + 1] == "3072"
            assert cmd[cmd.index("-smp") + 1] == "3"
        if "--smoke" not in sys.argv:
            return
        print(p.probe(), flush=True)
        exe, img = p.tools().values()
        bios = p.firmware(exe)
        assert bios and img
        assert p.disk_format(img, disk) == "raw"
        gdisk = disk.with_name("gw.img")
        gdisk.write_bytes(bytes(1048576))
        gateway = p.base(exe, g, gdisk, "raw", True) + [
            "-display",
            "none",
            "-monitor",
            "stdio",
            "-serial",
            "null",
            "-S",
        ]
        desktop = (
            p.base(exe, d, disk, "raw", False)
            + p.display(bios)
            + ["-display", "none", "-S"]
        )
        pos = desktop.index("-monitor")
        desktop[pos : pos + 2] = ["-monitor", "stdio"]
        subprocess.run(
            desktop + ["-nic", "none"], input=b"quit\n", timeout=25, check=True
        )
        with subprocess.Popen(gateway + gn, stdin=subprocess.PIPE) as gw:
            try:
                time.sleep(3)
                assert gw.poll() is None
                subprocess.run(desktop + dn, input=b"quit\n", timeout=25, check=True)
            finally:
                gw.communicate(b"quit\n", timeout=15)
            assert gw.returncode == 0


if __name__ == "__main__":
    test()
    print("Portable checks passed")
