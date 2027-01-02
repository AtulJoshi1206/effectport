"""Ask Claude through the Claude Code command line, and count what each answer costs.

Any function that takes (system, prompt) and returns a Reply can stand in for this.
Prompts contain text from the app's screen and database. Use made-up data.
"""
import json
import os
import re
import subprocess
from dataclasses import dataclass
from tempfile import TemporaryDirectory
from time import monotonic

KEPT = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "SHELL")


class ModelError(Exception):
    """The model could not be reached or gave no usable answer."""


@dataclass(frozen=True)
class Reply:
    text: str
    seconds: float = 0.0
    cost: float = 0.0  # US dollars at list prices, as reported. A subscription is not billed this.
    tokens: int = 0


class Claude:
    """Answers one prompt at a time. It gets no tools, no settings and no memory of earlier prompts."""

    def __init__(self, model="claude-haiku-5-5", *, command="claude", timeout=120):
        self.model, self.command, self.timeout = model, command, timeout

    def __call__(self, system, prompt):
        start = monotonic()
        arguments = [self.command, "-p", "--safe-mode", "--tools", "", "--no-session-persistence",
                     "--output-format", "json", "--model", self.model, "--system-prompt", system]
        # An empty folder and a short environment, so nothing of this project or its keys goes along.
        with TemporaryDirectory() as empty:
            try:
                done = subprocess.run(arguments, input=prompt, capture_output=True, text=True, cwd=empty,
                                      timeout=self.timeout, env={k: os.environ[k] for k in KEPT if k in os.environ})
                data = json.loads(done.stdout)
            except (OSError, subprocess.TimeoutExpired, ValueError) as error:
                raise ModelError(f"No answer from {self.command}: {type(error).__name__}") from None
        if data.get("is_error") or not isinstance(data.get("result"), str):
            raise ModelError(str(data.get("result") or "No answer")[:200])
        used = data.get("usage") or {}
        return Reply(data["result"], monotonic() - start, float(data.get("total_cost_usd") or 0), sum(
            used.get(name) or 0 for name in ("input_tokens", "cache_creation_input_tokens",
                                             "cache_read_input_tokens", "output_tokens")))


def answer(model, system, prompt, check, *, tries=2):
    """Ask until the reply is JSON that `check` accepts. Returns the result and every reply paid for."""
    replies, problem = [], ""
    for _ in range(tries):
        reply = model(system, prompt + (f"\n\nYour last reply could not be used: {problem}. Reply again." if problem else ""))
        replies.append(reply)
        try:
            found = re.search(r"\{.*\}", reply.text, re.S)
            if not found:
                raise ValueError("it held no JSON object")
            return check(json.loads(found[0])), replies
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            problem = str(error)[:200] or type(error).__name__
    raise ModelError(problem)
