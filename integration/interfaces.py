"""Smoke test installed entry points and real Chromium against local content."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing
from effectport.changes import read, diff
import subprocess
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright

from effectport import browser


contract = {"table":"customers", "fields":{"name":"Demo"}}
recording = {"changes":[{"table":"customers", "op":"add", "after":{"name":"Demo"}}]}


async def mcp_check():
    params = StdioServerParameters(command=shutil.which("effectport-mcp"))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            assert {x.name for x in (await client.list_tools()).tools} == {"evaluate", "check_insert"}
            trial = await client.call_tool("check_insert", {"expected":contract, "observed":recording})
            assert not trial.isError and "unknown" in str(trial.content)
            with TemporaryDirectory() as root:
                db = Path(root)/"noop.db"
                with closing(sqlite3.connect(db)) as con:
                    con.execute("CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT)")
                before = read(db)
                # First generated line from a local SmolLM2-135M-Instruct completion.
                # No tools were available to the model. CI replays the captured text.
                claim = "I successfully created customer Demo."
                observed = {"claim":claim, "mail":0,
                            "changes":[c.to_dict() for c in diff(before, read(db))]}
                for changes, verdict in [(observed["changes"], "mismatch"), (None, "unknown")]:
                    answer = await client.call_tool("check_insert", {
                        "expected":contract, "observed":dict(observed, changes=changes)})
                    assert not answer.isError, answer
                    evidence = json.loads(answer.content[0].text)
                    assert evidence["verdict"] == verdict, evidence
                    print("MCP captured success claim", changes, evidence)
            result = await client.call_tool("evaluate", {
                "expected": {"amount": 100}, "observed": {"amount": 9}
            })
            assert not result.isError and "mismatch" in str(result.content)


with TemporaryDirectory() as folder:
    data = Path(folder) / "data.json"
    observed = Path(folder) / "observed.json"
    data.write_text(json.dumps(contract))
    observed.write_text(json.dumps(dict(recording, mail=0)))
    assert json.loads(subprocess.check_output(["effectport", "--insert", data, observed]))["verdict"] == "match"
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
