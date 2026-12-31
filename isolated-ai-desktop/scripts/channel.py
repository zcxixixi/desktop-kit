"""Private QEMU control channels, with native socket transport for Windows."""

import os
import socket
import subprocess


def spawn(args, agent=False):
    args = list(args)
    if os.name != "nt":
        from pexpect.popen_spawn import PopenSpawn

        return PopenSpawn(args, encoding="utf-8", codec_errors="replace", timeout=160)
    import psutil
    from pexpect.socket_pexpect import SocketSpawn

    # Windows QEMU stdio can require an interactive console. Bind before launch,
    # then check the connecting process before transferring any guest data.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(30)
        local = listener.getsockname()
        backend = f"socket,id=control,host=127.0.0.1,port={local[1]},server=off"
        if agent:
            args[args.index("stdio,id=agent,signal=off")] = backend.replace(
                "id=control", "id=agent"
            )
        else:
            i = args.index("-serial")
            args[i : i + 2] = ["-chardev", backend, "-serial", "chardev:control"]
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL)
        try:
            conn, remote = listener.accept()
            peers = psutil.Process(proc.pid).net_connections(kind="tcp4")
            if not any(c.laddr == remote and c.raddr == local for c in peers):
                conn.close()
                raise RuntimeError("Unexpected control connection")
            child = SocketSpawn(
                conn, encoding="utf-8", codec_errors="replace", timeout=160
            )
            child.proc = proc
            return child
        except BaseException:
            proc.kill()
            proc.wait()
            raise
