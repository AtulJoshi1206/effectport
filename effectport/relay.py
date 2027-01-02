"""Carry connections between a Linux sandbox without a network and the outside, over socket files.

Runs inside the sandbox as `python relay.py '<json>' <command...>`. It opens one way in, to the
app's port, and one way out, to the test mail server. Nothing else leads anywhere.
"""
import json
import os
import socket
import subprocess
import sys
from threading import Thread


def _copy(source, target):
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        pass
    finally:
        for end, how in ((target, socket.SHUT_WR), (source, socket.SHUT_RD)):
            try:
                end.shutdown(how)
            except OSError:
                pass


def _join(near, connect):
    try:
        far = connect()
    except OSError:
        near.close()
        return
    with near, far:
        back = Thread(target=_copy, args=(far, near), daemon=True)
        back.start()
        _copy(near, far)
        back.join()


def carry(listener, connect):
    """Accept connections for as long as the listener is open."""
    def loop():
        while True:
            try:
                near, _ = listener.accept()
            except OSError:
                return
            Thread(target=_join, args=(near, connect), daemon=True).start()
    Thread(target=loop, daemon=True).start()
    return listener


def to_file(path):
    def connect():
        link = socket.socket(socket.AF_UNIX)
        link.connect(path)
        return link
    return connect


def to_port(host, port):
    return lambda: socket.create_connection((host, port), 10)


def from_file(path):
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(path)
    listener.listen(64)
    return listener


def main():
    plan, command = json.loads(sys.argv[1]), sys.argv[2:]
    carry(from_file(plan["app"]), to_port("127.0.0.1", plan["port"]))
    if plan.get("mail"):
        host, port = plan["mail_at"]
        # Some apps refuse a mail server on loopback, so it gets a private address in here.
        subprocess.run(["ip", "addr", "add", f"{host}/32", "dev", "lo"], check=True, capture_output=True)
        carry(socket.create_server((host, port)), to_file(plan["mail"]))
    os.environ.pop("EFFECTPORT_PLAN", None)
    return subprocess.call(command)


if __name__ == "__main__":
    sys.exit(main())
