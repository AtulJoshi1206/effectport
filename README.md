# EffectPort

**Two apps have a Save button. Only one emails the customer.**

EffectPort helps developers compare the effects of an AI agent's workflow across applications. This early Python prototype checks observations you supply from an isolated test run. It has zero runtime dependencies.

## Try it locally

From this checkout with Python 3.10 or newer, run

```sh
python demo.py
python -m unittest discover -s tests -v
```

To use it in another project, run `python -m pip install .` inside a virtual environment.

```python
from effectport import compare

expected = {"drafts_created": 1, "emails_queued": 0}
observed = {"drafts_created": 1, "emails_queued": 1}
report = compare(expected, observed)
assert report.verdict == "mismatch"
assert report.changed == ("emails_queued",)
```

| Verdict | Meaning |
| --- | --- |
| match | Every declared value and type agrees, with no extra keys |
| mismatch | An effect changed or an extra key appeared |
| unknown | Evidence is missing or unavailable, with no known conflict |

Use consistent names and units across adapters. Express money in integer minor units. A missing mail log is unknown. Only use zero when a working observer counted zero messages. The report lists missing evidence even when a mismatch takes priority.

## What this proves

The demo uses synthetic data. The library cannot observe hidden effects, stop email delivery, or prove two apps equivalent. Run candidate workflows in isolated environments with outbound traffic disabled and synthetic accounts. Never authorize a live action solely from a match.

## Research roadmap

1. Build two isolated invoice fixtures with different schemas and a local mail sink. Normalize their database changes and queued messages.
2. Test a third, unfamiliar app. Include duplicate invoices, different tax rules and delayed notifications.
3. Compare transfer against starting from scratch on identical tasks. Publish wrong approvals, unnecessary blocks, unknowns, task success, time and total model cost including setup.

See [Contributing](CONTRIBUTING.md) for starter tasks. Licensed under [Apache 2.0](LICENSE).
