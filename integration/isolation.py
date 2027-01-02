"""Run before the browser suite, inside its Linux network and mount namespaces."""
import errno
from pathlib import Path
import socket

if {name for _, name in socket.if_nameindex()} != {"lo"}:
    raise RuntimeError("Unexpected external network interface")
with socket.socket() as sock:
    sock.settimeout(2)
    # A routing failure is required. A remote refusal or timeout is insufficient.
    if sock.connect_ex(("1.1.1.1", 443)) != errno.ENETUNREACH:
        raise RuntimeError("Expected ENETUNREACH")
print("PASS internet route blocked (ENETUNREACH)", flush=True)

sentinel = Path("/audit/host-marker")
if sentinel.read_text() != "unchanged":
    raise RuntimeError("Wrong host fixture")
try:
    sentinel.write_text("modified")
except OSError as exc:
    if exc.errno != errno.EROFS:
        raise
else:
    raise RuntimeError("Unexpected write to host fixture")
print("PASS host marker write blocked (EROFS)", flush=True)
