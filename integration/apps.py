"""Start the pinned apps and fill them with 60 clients and 90 invoices through their own APIs.

This is test setup. Nothing here is used to perform or to check an action.
"""
import json
import os
import shutil
import socket
import subprocess
from contextlib import contextmanager
from http.cookiejar import CookieJar
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

RECIPES = Path(__file__).with_name("recipes")
PASSWORD = "Synthetic-pass-1"
FIRST = ["Harbour", "Juniper", "Cobalt", "Maple", "Tide", "Granite", "Willow", "Ember", "Lantern", "Orchard",
         "Saffron", "Pebble"]
SECOND = ["Bakery", "Dental", "Studio", "Cycles", "Books"]
CLIENTS = [f"{a} {b}" for b in SECOND for a in FIRST]
WORK = ["Shop sign", "Window lettering", "Menu design", "Logo refresh", "Site visit", "Photo session"]


def address(name):
    return f"accounts@{name.lower().replace(' ', '-')}.example"


def invoices():
    """90 invoices over 60 clients. Every client has at least one draft or issued invoice."""
    for number in range(90):
        yield dict(client=CLIENTS[number % len(CLIENTS)], work=WORK[number % len(WORK)],
                   quantity=number % 4 + 1, price=40 + 7 * number,
                   state=("draft", "sent", "paid")[number % 3])


class Api:
    def __init__(self, origin, headers=None):
        self.origin, self.headers, self.jar = origin, {"Origin": origin, **(headers or {})}, CookieJar()
        self.open = build_opener(ProxyHandler({}), HTTPCookieProcessor(self.jar)).open
        self.calls = 0

    def __call__(self, method, path, data=None):
        body = None if data is None else json.dumps(data).encode()
        # Invoice Machine allows 30 new clients an hour per address. Its recipe
        # trusts this header, so each request can count as its own address.
        self.calls += 1
        self.headers["X-Forwarded-For"] = f"10.0.{self.calls // 250}.{self.calls % 250 + 1}"
        request = Request(self.origin + path, body, {"Content-Type": "application/json", **self.headers},
                          method=method)
        try:
            with self.open(request, timeout=20) as reply:
                text = reply.read()
        except HTTPError as error:
            raise RuntimeError(f"{method} {path}: {error.code} {error.read()[:300]!r}") from None
        try:
            return json.loads(text) if text else None
        except ValueError:
            return None

    def session(self):
        """Cookies in the form a browser context accepts."""
        host = self.origin.split("//")[1].split(":")[0]
        return {"origins": [], "cookies": [
            dict(name=c.name, value=c.value, domain=host, path=c.path or "/", expires=-1,
                 httpOnly=False, secure=False, sameSite="Lax") for c in self.jar]}


def fill_machine(api):
    api("POST", "/api/auth/setup", dict(username="owner", password=PASSWORD))
    api.headers["X-CSRF-Token"] = api("GET", "/api/auth/status")["csrf_token"]
    api("PUT", "/api/profile", dict(name="Rosa Lind", business_name="Lind Studio", email="me@lind-studio.example"))
    ids = {name: api("POST", "/api/clients", dict(business_name=name, email=address(name)))["id"]
           for name in CLIENTS}
    for row in invoices():
        made = api("POST", "/api/invoices", dict(
            client_id=ids[row["client"]],
            items=[dict(description=row["work"], quantity=row["quantity"], unit_price=str(row["price"]))]))
        if row["state"] != "draft":
            api("PUT", f"/api/invoices/{made['id']}", dict(status=row["state"]))


def fill_ink(api):
    api("POST", "/api/v1/auth/login", dict(username="admin", password=PASSWORD))
    api("PUT", "/api/v1/settings", dict(company_name="Lind Studio", company_email="me@lind-studio.example",
                                        company_country="US", currency="USD", base_currency="USD",
                                        locale="en-US", onboarding_completed="true"))
    ids = {name: api("POST", "/api/v1/customers", dict(name=name, email=address(name)))["data"]["id"]
           for name in CLIENTS}
    for row in invoices():
        made = api("POST", "/api/v1/invoices", dict(
            customer_id=ids[row["client"]], issue_date="2026-06-01", currency="USD",
            items=[dict(description=row["work"], quantity=row["quantity"], unit_price=row["price"], tax_rate=0)]))
        path = f"/api/v1/invoices/{made['data']['id']}"
        if row["state"] != "draft":
            api("POST", path + "/mark-sent", {})
        if row["state"] == "paid":
            api("POST", path + "/mark-paid", {})


def fill_node(api):
    api("PATCH", "/api/v1/settings", dict(business=dict(displayName="Lind Studio", ownerName="Rosa Lind",
                                                        email="me@lind-studio.example", currency="USD",
                                                        timezone="UTC")))
    ids = {name: api("POST", "/api/v1/clients", dict(name=name, email=address(name)))["id"] for name in CLIENTS}
    for row in invoices():
        made = api("POST", "/api/v1/invoices", dict(
            clientId=ids[row["client"]], description=row["work"], createdAt="2026-06-01",
            paymentDue="2026-07-01", paymentTerms=30, markSent=row["state"] != "draft",
            items=[dict(name=row["work"], quantity=row["quantity"], price=row["price"])]))
        if row["state"] == "paid":
            api("POST", f"/api/v1/invoices/{made['id']}/payments", dict(
                amount=row["quantity"] * row["price"], date="2026-06-15", method="bank",
                version=made["version"]))


FILL = {"machine": fill_machine, "ink": fill_ink, "node": fill_node}


def recipe(name):
    return json.loads((RECIPES / f"{name}.json").read_text(encoding="utf-8"))


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def ready(origin, path, process, limit=40):
    opener = build_opener(ProxyHandler({}))
    end = monotonic() + limit
    while monotonic() < end:
        if process.poll() is not None:
            raise RuntimeError(f"The app stopped with code {process.returncode}")
        try:
            with opener.open(origin + path, timeout=2):
                return
        except (URLError, OSError):
            sleep(0.1)
    raise RuntimeError("The app did not start in time")


@contextmanager
def launch(name, code, data, *, port=None, wrap=(), log=None):
    """Run one app on a local port with its data in the given folder."""
    plan, data = recipe(name), Path(data).resolve()
    port = port or free_port()
    origin = f"http://127.0.0.1:{port}"
    fill = lambda text: text.format(port=port, data=data, origin=origin, password=PASSWORD)  # noqa: E731
    env = {"PATH": os.environ["PATH"], "HOME": str(data), "TMPDIR": str(data),
           **{key: fill(text) for key, text in plan["env"].items()}}
    with open(log or data / "app.log", "ab") as out:
        for command in plan.get("prepare", []):
            subprocess.run([*wrap, *map(fill, command)], cwd=code, env=env, stdout=out, stderr=out,
                           check=True, timeout=60)
        process = subprocess.Popen([*wrap, *map(fill, plan["command"])], cwd=code, env=env, stdout=out, stderr=out)
        try:
            ready(origin, plan["ready"], process)
            yield origin, data / plan["database"]
        finally:
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def seed(name, code, folder, *, wrap=()):
    """Make a filled copy of an app's data that every test can start from."""
    Path(folder).mkdir(parents=True)
    with launch(name, code, folder, wrap=wrap) as (origin, _):
        api = Api(origin)
        FILL[name](api)
        (Path(folder) / "session.json").write_text(json.dumps(api.session()), encoding="utf-8")


@contextmanager
def signed_in(name, code, filled, folder, *, wrap=()):
    """Start an app on its own copy of filled data and open a signed-in page."""
    from effectport.screen import browser

    shutil.copytree(filled, folder)
    with launch(name, code, folder, wrap=wrap) as (origin, db):
        session = json.loads((Path(folder) / "session.json").read_text(encoding="utf-8"))
        with browser(origin, storage=session) as page:
            yield page, db
