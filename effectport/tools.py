"""Read-only interfaces for supplied evidence. No shell or live action tools."""
import argparse
from dataclasses import asdict
import json
import sys

from .core import compare


def evaluate(expected: dict, observed: dict) -> dict:
    """Compare evidence. A match is not authorization to run an action."""
    if not isinstance(expected, dict) or not isinstance(observed, dict):
        raise ValueError("Expected two JSON objects")
    report = compare(expected, observed)
    return {"verdict": report.verdict, **{k: list(v) for k, v in asdict(report).items()}}


def cli():
    parser = argparse.ArgumentParser(description=evaluate.__doc__)
    parser.add_argument("expected", help="JSON file with required effects")
    parser.add_argument("observed", help="JSON file with observed effects")
    options = parser.parse_args()
    try:
        with open(options.expected, encoding="utf8") as first, open(options.observed, encoding="utf8") as second:
            result = evaluate(json.load(first), json.load(second))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return {"match": 0, "mismatch": 1, "unknown": 3}[result["verdict"]]


def server():
    from mcp.server.fastmcp import FastMCP
    service = FastMCP("EffectPort")
    service.tool()(evaluate)
    service.run(transport="stdio")


if __name__ == "__main__":
    sys.exit(cli())
