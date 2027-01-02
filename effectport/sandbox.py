"""Run a whole app shut off from the internet and from this computer's files.

The app can read its own code and the programs that run it, write to one throwaway folder,
answer on one port of this computer, and reach the test mail server. Nothing else.
macOS uses its built-in sandbox. Linux uses bubblewrap (`bwrap`).

The browser that drives the app runs outside, limited to the app's address by `screen.browser`.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
from functools import lru_cache
from pathlib import Path
from tempfile import mkdtemp
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

from .relay import carry, from_file, to_file, to_port

MAIL_HOST = "10.77.0.1"  # Can exist only inside a Linux sandbox.
MAC_RULES = """(version 1)
(deny default)
(import "system.sb")
(allow process-fork process-exec*)
(allow signal (target same-sandbox))
(allow sysctl-read)
(allow file-read-metadata)
(allow file-read* (literal "/") (subpath "/usr") (subpath "/bin") (subpath "/sbin") (subpath "/System")
  (subpath "/Library/Apple") (subpath "/opt/homebrew") (subpath "/private/etc/ssl") (subpath "/dev")
  (literal "/private/etc/localtime") (subpath "/private/var/db/timezone")
  ; Public lists that runtimes look things up in. They hold nothing about this computer's user.
  (literal "/private/etc/mime.types") (literal "/private/etc/apache2/mime.types") (literal "/private/etc/services")
  (literal "/private/etc/protocols") (literal "/private/etc/hosts"))
(allow file-write* (literal "/dev/null") (literal "/dev/zero") (literal "/dev/tty"))
(allow file-ioctl (subpath "/dev"))
"""


class SandboxError(Exception):
    """The app could not be isolated or did not start. It is never run without isolation instead."""


def available():
    """Whether this computer can isolate an app, or the reason it cannot."""
    if sys.platform == "darwin":
        return True if os.access("/usr/bin/sandbox-exec", os.X_OK) else "sandbox-exec is missing"
    if sys.platform.startswith("linux"):
        if not shutil.which("bwrap"):
            return "bubblewrap is not installed"
        tried = subprocess.run([*_isolated(), "true"], capture_output=True, text=True)
        return True if tried.returncode == 0 else f"bubblewrap is not allowed to isolate: {tried.stderr.strip()[:200]}"
    return f"{sys.platform} is not supported"


def _isolated():
    """The start of every bubblewrap command. Nothing of the host is writable and no network exists.

    Devices are listed one by one. Its own `--dev` adds a second user namespace, and
    there the permission to give the mail server an address is lost.
    """
    command = ["bwrap", "--unshare-all", "--unshare-user", "--die-with-parent", "--new-session", "--cap-add", "CAP_NET_ADMIN",
               "--ro-bind", "/", "/", "--proc", "/proc", "--tmpfs", "/dev", "--dir", "/dev/shm"]
    for device in ("null", "zero", "full", "random", "urandom", "tty"):
        command += ["--dev-bind-try", f"/dev/{device}", f"/dev/{device}"]
    for name, target in (("fd", ""), ("stdin", "/0"), ("stdout", "/1"), ("stderr", "/2")):
        command += ["--symlink", f"/proc/self/fd{target}", f"/dev/{name}"]
    return command


@lru_cache(maxsize=1)
def _mail_address():
    """Where the mail server appears inside a Linux sandbox.

    Some apps refuse one on loopback, so it gets a private address if the system lets the
    sandbox add one. Ubuntu's own profile for bubblewrap does not.
    """
    tried = subprocess.run([*_isolated(), sys.executable, str(Path(__file__).with_name("relay.py")), "--try-address", MAIL_HOST],
                           capture_output=True)
    return MAIL_HOST if tried.returncode == 0 else "127.0.0.1"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _programs(command, path):
    """The folders that hold a program, where it is linked and where it really is."""
    found = shutil.which(command, path=path)
    if not found:
        raise SandboxError(f"There is no program {command}")
    places = set()
    # A virtual environment may itself be a link, and its Python is a link to another one.
    for file in (Path(found), Path(found).parent.resolve() / Path(found).name, Path(found).resolve()):
        places.add(file.parent.parent if file.parent.name == "bin" else file.parent)
    return {place for place in places if place not in (Path("/"), Path.home())}


class Sandbox:
    """One isolated run of an app. Use as `with Sandbox(...) as app:` and open `app.origin`."""

    def __init__(self, command, *, code, data, env=None, prepare=(), ready="/", mail=None, read=(),
                 path=None, port=None, list_parents=False):
        self.code, self.data = Path(code).resolve(strict=True), Path(data).resolve(strict=True)
        if self.data == Path.home() or self.data in Path.home().parents or self.data in self.code.parents:
            raise SandboxError("Use a separate folder for the app's data")
        self.path = path or os.environ.get("PATH", "")
        self.command, self.prepare, self.env = list(command), [list(item) for item in prepare], dict(env or {})
        self.ready, self.mail, self.port = ready, mail, port or free_port()
        self.origin, self.process, self.links, self.listeners = f"http://127.0.0.1:{self.port}", None, None, []
        self.read = {Path(item).resolve() for item in read}
        # Bun will not start unless it can list the folders above its code. On macOS that
        # shows the names in them, and nothing of what they hold.
        self.list_parents = list_parents
        self.linux = sys.platform.startswith("linux")
        # Where the app finds the test mail server.
        self.mail_host, self.mail_port = (_mail_address(), 2525) if mail and self.linux and available() is True else (
            (mail.host, mail.port) if mail else (None, None))

    def _filled(self, text):
        for name, value in dict(port=self.port, data=self.data, origin=self.origin, mail_host=self.mail_host,
                                mail_port=self.mail_port).items():
            text = text.replace("{" + name + "}", str(value))
        return text

    def _environment(self):
        kept = {name: self._filled(value) for name, value in self.env.items() if self.mail or "{mail" not in value}
        # Nothing from this computer's own environment goes in, so no keys do either.
        return {"PATH": self.path, "HOME": str(self.data), "TMPDIR": str(self.data), "LANG": "en_US.UTF-8", **kept}

    def _wrapped(self, command, network=True):
        command = [self._filled(part) for part in command]
        local = self.code / command[0]
        if "/" in command[0] and local.exists():
            command[0] = str(local)
        seen = self.read | _programs(command[0], self.path)
        if self.linux:
            return self._linux(command, seen, network)
        rules = MAC_RULES + "".join(f"(allow file-read* (subpath {json.dumps(str(place))}))\n"
                                    for place in sorted(seen | {self.code, self.data}))
        if self.list_parents:
            rules += "".join(f"(allow file-read-data (literal {json.dumps(str(place))}))\n" for place in self.code.parents)
        rules += f"(allow file-write* (subpath {json.dumps(str(self.data))}))\n"
        rules += f'(allow network-bind network-inbound (local ip "localhost:{self.port}"))\n'
        rules += f'(allow network-outbound (remote ip "localhost:{self.port}"))\n'
        if self.mail:
            rules += f'(allow network-outbound (remote ip "localhost:{self.mail_port}"))\n'
        return ["/usr/bin/sandbox-exec", "-p", rules, *command]

    def _linux(self, command, seen, network):
        python, relay = Path(sys.executable), Path(__file__).with_name("relay.py").resolve()
        seen = seen | _programs(str(python), self.path)
        base = Path(sys.base_prefix).resolve()
        arguments = _isolated()
        for hidden in {"/home", "/root", "/tmp", "/var/tmp", "/run", "/mnt", "/media", str(Path.home())}:
            if Path(hidden).is_dir():
                arguments += ["--tmpfs", hidden]
        # Links are followed first. One inside the code folder still leads to the place it names.
        for place in sorted({item.resolve() for item in seen | {self.code, base, relay}}, key=lambda item: len(item.parts)):
            if not any(str(place).startswith(system) for system in ("/usr/", "/bin/", "/lib")) and (
                    place == self.code or self.code not in place.parents):
                arguments += ["--ro-bind", str(place), str(place)]
        arguments += ["--bind", str(self.data), str(self.data), "--bind", str(self.links), str(self.links),
                      "--chdir", str(self.code)]
        plan = dict(app=f"{self.links}/app-{len(self.listeners)}", port=self.port)
        if self.mail:
            plan.update(mail=f"{self.links}/mail", mail_at=[self.mail_host, self.mail_port])
        self.inside = plan["app"]
        return [*arguments, str(python), str(relay), json.dumps(plan), *command]

    def run(self, command, *, timeout=60):
        """Run something else under the same rules, such as a migration or a probe."""
        return subprocess.run(self._wrapped(command), cwd=self.code, env=self._environment(), timeout=timeout,
                              capture_output=True, text=True)

    def __enter__(self):
        reason = available()
        if reason is not True:
            raise SandboxError(reason)
        try:
            if self.linux:
                # Socket file names must be short, so they get a folder of their own.
                self.links = Path(mkdtemp(prefix="ep-"))
                if self.mail:
                    self.listeners.append(carry(from_file(f"{self.links}/mail"), to_port(self.mail.host, self.mail.port)))
            for command in self.prepare:
                done = self.run(command)
                if done.returncode:
                    raise SandboxError(f"{command[0]} failed: {(done.stderr or done.stdout).strip()[-400:]}")
            if self.linux:
                for old in self.links.glob("app-*"):
                    old.unlink()
            self.log = open(self.data / "app.log", "ab")
            self.process = subprocess.Popen(self._wrapped(self.command), cwd=self.code, env=self._environment(),
                                            stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log)
            if self.linux:
                self.listeners.append(carry(socket.create_server(("127.0.0.1", self.port)), to_file(self.inside)))
            self._wait()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def _wait(self, limit=45):
        reach, end = build_opener(ProxyHandler({})), monotonic() + limit
        while monotonic() < end:
            if self.process.poll() is not None:
                break
            try:
                with reach.open(self.origin + self.ready, timeout=2):
                    return
            except HTTPError:
                return  # It answers, which is all that is asked here.
            except OSError:
                sleep(0.1)
        text = (self.data / "app.log").read_text(encoding="utf-8", errors="replace").strip()
        raise SandboxError(f"The app did not start: {text[-400:] or 'it said nothing'}")

    def __exit__(self, *error):
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.log.close()
        for listener in self.listeners:
            listener.close()
        if self.links:
            shutil.rmtree(self.links, ignore_errors=True)
