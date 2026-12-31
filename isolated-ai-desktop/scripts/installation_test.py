"""CI-only, disposable pair. Never use a live peer or start an uplink."""

import base64
import os
import secrets
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import guest
import kit
import native
import network
import wireguard


def test():
    assert os.environ.get("GITHUB_ACTIONS") == "true"

    def key():
        return base64.b64encode(secrets.token_bytes(32)).decode()

    data = f"""[Interface]
PrivateKey = {key()}
Address = 10.88.0.2/32
DNS = 10.88.0.1
[Peer]
PublicKey = {key()}
AllowedIPs = 0.0.0.0/0
Endpoint = 192.0.2.10:51820
"""
    values = wireguard.parse(data.encode())
    with TemporaryDirectory() as tmp:
        old = Path.cwd()
        try:
            os.chdir(tmp)
            for name in ("gateway.img", "gateway.pass"):
                shutil.copyfile(kit.HOME / name, name)
            native.configure_gateway("gateway.img", values[:2])
            print("Offline gateway rule verified", flush=True)
            kit.overlay(str(kit.HOME / "desktop.qcow2"), "test.qcow2")
            with guest.offline("test.qcow2") as agent:
                network.stage(agent, kit.LAN, values, "02:00:00:00:00:01")
                agent.guest(
                    'test -s /etc/wireguard/wg0.conf; test "$(ls /sys/class/net)" = lo; nft list chain inet desktop output | grep -q "policy drop"'
                )
            print("Offline network provisioning passed")
        finally:
            os.chdir(old)


if __name__ == "__main__":
    test()
