"""Exercise upstream app services against temporary databases and a local sink."""
import asyncio
import ipaddress
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from aiosmtpd.controller import Controller
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from invoice_machine.database import Base, BusinessProfile
from invoice_machine.service.invoices import InvoiceService
from invoice_machine.email import EmailService

from effectport import Action, normalize, observe_with_mail


class Sink:
    messages = 0

    async def handle_DATA(self, server, session, envelope):
        if session.peer[0] != host:
            return "550 Local test clients only"
        self.messages += 1
        return "250 Discarded"


async def machine(db, mode):
    engine = create_async_engine(f"sqlite+aiosqlite:///{db}")
    try:
        if mode == "init":
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        async with AsyncSession(engine, expire_on_commit=False) as session:
            profile = await BusinessProfile.get_or_create(session)
            await session.commit()
            if mode != "init":
                invoice = await InvoiceService.create_invoice(
                    session, items=[dict(description="Design", quantity=1, unit_price=100)]
                )
                if mode == "send":
                    profile.smtp_enabled = True
                    profile.smtp_host = host
                    profile.smtp_port = port
                    profile.smtp_use_tls = False
                    profile.smtp_from_email = "me@example.com"
                    await EmailService(profile).send_message(
                        "client@example.com", "Invoice", str(invoice.id)
                    )
    finally:
        await engine.dispose()


def node(db, mode, client=""):
    env = dict(PATH=os.environ["PATH"], NODE_ENV="test", DATABASE_URL=str(db),
               SMTP_URL=f"smtp://{host}:{port}", MAIL_FROM="me@example.com")
    return subprocess.check_output(
        ["node_modules/.bin/tsx", "--tsconfig", "server/tsconfig.json", "ep.ts", mode, client],
        env=env, cwd=sys.argv[1], text=True, timeout=60
    ).strip()


def run(folder):
    for name in ("machine", "node"):
        for mode, verdict in [("draft", "match"), ("send", "mismatch"), ("off", "unknown")]:
            db = folder / f"{name}-{mode}.db"
            if name == "node":
                client = node(db, "init")
                def execute():
                    node(db, mode, client)
            else:
                asyncio.run(machine(db, "init"))
                def execute():
                    asyncio.run(machine(db, mode))
            start = perf_counter()
            raw = observe_with_mail(db, execute, count=None if mode == "off" else lambda: sink.messages,
                                    ignore={"invoice_events", "events"})
            effects = normalize(raw, {"invoices": "invoice", "invoice_items": "item"})


            goal = Action("save", {"invoice.added": 1, "item.added": 1})
            report = goal.check(effects)
            visible = {k:v for k,v in effects.items() if v != 0}
            print(name, mode, report.verdict, round(perf_counter()-start, 3), visible, flush=True)
            expected_mail = {"draft": 0, "send": 1, "off": None}[mode]
            if (report.verdict != verdict or effects["smtp.added"] != expected_mail
                    or report.changed or effects.get("invoice.added") != 1
                    or effects.get("item.added") != 1
                    or (mode == "send" and "smtp.added" not in report.unexpected)):
                raise AssertionError(report)


host = socket.gethostbyname(socket.gethostname())
if not ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback:
    raise RuntimeError("Run inside an isolated environment with a private IPv4 address")
with socket.socket() as sock:
    sock.bind((host, 0))
    port = sock.getsockname()[1]
sink = Sink()
controller = Controller(sink, hostname=host, port=port)
controller.start()
try:
    with TemporaryDirectory() as folder:
        run(Path(folder))
finally:
    controller.stop()
