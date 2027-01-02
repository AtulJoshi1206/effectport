"""Smoke test installed entry points and real Chromium against local content."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import smtplib
import socket
import sqlite3
from contextlib import closing
import subprocess
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright

from effectport import browser


contract = {"table":"customers", "fields":{"name":"Demo"}}
recording = {"changes":[{"table":"customers", "op":"add", "after":{"name":"Demo"}}]}


async def mcp_check():
    with TemporaryDirectory() as root:
        db = Path(root)/"noop.db"
        spec = Path(root)/"contract.json"
        spec.write_text(json.dumps(dict(action="create", table="customers", op="add", after={"name":"Demo"})))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        def send():
            with smtplib.SMTP("127.0.0.1", port, timeout=5) as client:
                client.sendmail("app@example.test", "someone@example.test", "Subject: Hello\r\n\r\nHello")
        with closing(sqlite3.connect(db)) as con:
            con.execute("CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT)")
            params = StdioServerParameters(command=shutil.which("effectport-mcp"),
                args=["--database", str(db), "--contract", str(spec), "--mail", str(port)])
            async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                assert {t.name: list(t.inputSchema["properties"]) for t in tools} == {
                    "begin_check":["action"], "finish_check":["id"]}
                invented = dict(expected=contract, observed=dict(recording, mail=0))
                assert (await client.call_tool("check_insert", invented)).isError
                # Silence proves nothing until the app has sent its first message.
                for write, mail, verdict in [(True, False, "unknown"), (False, False, "mismatch"),
                                             (True, True, "mismatch"), (True, False, "match")]:
                    begin = await client.call_tool("begin_check", {"action":"create"})
                    assert not begin.isError
                    token = begin.content[0].text
                    if write:
                        con.executescript("INSERT INTO customers(name) VALUES('Demo')")
                    else:
                        # Captured local SmolLM2 completion. No customer was created.
                        print("AI claim: I successfully created customer Demo.")
                    if mail:
                        send()
                    finish = await client.call_tool("finish_check", {"id":token})
                    assert not finish.isError, finish
                    result = json.loads(finish.content[0].text)
                    print("MCP independent observation", result)
                    assert result["verdict"] == verdict
                    assert (await client.call_tool("finish_check", {"id":token})).isError


with TemporaryDirectory() as folder:
    data = Path(folder) / "data.json"
    observed = Path(folder) / "observed.json"
    data.write_text(json.dumps(contract))
    observed.write_text(json.dumps(dict(recording, mail=0)))
    assert json.loads(subprocess.check_output(["effectport", "--insert", data, observed]))["verdict"] == "match"
    observed.write_text(json.dumps(recording))
    absent = subprocess.run(["effectport", "--insert", data, observed], capture_output=True)
    assert absent.returncode == 3 and json.loads(absent.stdout)["verdict"] == "unknown"
    data.write_text('{"invoice": 1}')
    assert json.loads(subprocess.check_output(["effectport", data, data]))["verdict"] == "match"

with sync_playwright() as p:
    chromium = p.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = chromium.new_page()
    page.set_content('<p id="status">Draft</p><span hidden>paid</span>')
    fields = browser(page, {"status": "#status", "hidden": "span", "missing": "aside"})
    assert fields == {"status": "Draft", "hidden": None, "missing": None}
    chromium.close()

asyncio.run(mcp_check())
