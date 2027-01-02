"""CLI comparison and operator-configured SQLite MCP checks. No shell or live action tools."""
import argparse
from dataclasses import asdict
import json
import sys

from .core import compare
from ._json import loads


def evaluate(expected: dict, observed: dict) -> dict:
    """Compare evidence. A match is not authorization to run an action."""
    if not isinstance(expected, dict) or not isinstance(observed, dict):
        raise ValueError("Expected two JSON objects")
    report = compare(expected, observed)
    return {"verdict": report.verdict, **{k: list(v) for k, v in asdict(report).items()}}


def check_insert(expected: dict, observed: dict) -> dict:
    """Verify supplied insert evidence. No database or shell access."""
    from .record import Recording
    from .replay import verify_insert

    if (not isinstance(expected, dict) or set(expected) != {"table", "fields"}
            or not isinstance(expected["table"], str) or not expected["table"].strip()
            or not isinstance(expected["fields"], dict)
            or not isinstance(observed, dict) or "changes" not in observed
            or (observed["changes"] is not None and not isinstance(observed["changes"], list))):
        raise ValueError("Supply table and fields plus recording changes")
    compare(expected["fields"], {})
    for change in observed["changes"] or ():
        if (not isinstance(change, dict) or not isinstance(change.get("table"), str)
                or not change["table"].strip()
                or change.get("op") not in ("add", "remove", "update", "create", "drop")
                or (change["op"] == "add" and not isinstance(change.get("after"), dict))):
            raise ValueError("Invalid recording change")
    mail = observed.get("mail")
    if mail is not None and (type(mail) is not int or mail < 0):
        raise ValueError("Use a nonnegative mail count or null")
    if observed["changes"] is None:
        return evaluate({"inserts": 1, "mail": 0}, {"inserts": None, "mail": mail})
    skipped = observed.get("skipped", [])
    if not isinstance(skipped, list) or any(not isinstance(name, str) for name in skipped):
        raise ValueError("Invalid skipped tables")
    evidence = Recording([], observed["changes"], mail=mail, skipped=skipped)
    report = verify_insert(evidence, expected["table"], expected["fields"])
    return {"verdict": report.verdict, **{k: list(v) for k, v in asdict(report).items()}}


def cli():
    if sys.argv[1:] == ["demo"]:
        from .demo import main
        return main()
    parser = argparse.ArgumentParser(description=evaluate.__doc__, epilog='Run "effectport demo" for a short example.')
    parser.add_argument("--insert", action="store_true", help=check_insert.__doc__)
    parser.add_argument("expected", help="JSON file with required effects")
    parser.add_argument("observed", help="JSON file with observed effects")
    options = parser.parse_args()
    try:
        with open(options.expected, encoding="utf8") as first, open(options.observed, encoding="utf8") as second:
            check = check_insert if options.insert else evaluate
            result = check(loads(first.read()), loads(second.read()))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    return {"match": 0, "mismatch": 1, "unknown": 3}[result["verdict"]]


def server():
    from contextlib import nullcontext
    from mcp.server.fastmcp import FastMCP
    from .mailbox import Mailbox
    from .monitor import Monitor
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", required=True)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--mail", metavar="PORT", type=int, help="Receive the app's email on this port of 127.0.0.1")
    args = parser.parse_args()
    contract = loads(Path(args.contract).read_text(encoding="utf8"))
    with Mailbox(port=args.mail) if args.mail is not None else nullcontext() as mail:
        if mail:
            print(f"Send the app's email to {mail.host}:{mail.port}, and send one test message before the first check.",
                  file=sys.stderr, flush=True)
        monitor = Monitor(args.database, contract, mail)
        service = FastMCP("EffectPort")
        service.tool()(monitor.begin_check)
        service.tool()(monitor.finish_check)
        service.run(transport="stdio")


if __name__ == "__main__":
    sys.exit(cli())
