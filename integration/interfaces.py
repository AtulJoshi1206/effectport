"""Smoke test installed entry points and real Chromium against local content."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright

from effectport import browser


async def mcp_check():
    params = StdioServerParameters(command=shutil.which("effectport-mcp"))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            assert [x.name for x in (await client.list_tools()).tools] == ["evaluate"]
            result = await client.call_tool("evaluate", {
                "expected": {"amount": 100}, "observed": {"amount": 9}
            })
            assert not result.isError and "mismatch" in str(result.content)


with TemporaryDirectory() as folder:
    data = Path(folder) / "data.json"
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
