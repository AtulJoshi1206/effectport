# EffectPort

**Does “Save” do the same thing in both apps?** An agent moves an invoice workflow to a new app. Both apps save the draft, but the second also queues an email to the customer.

EffectPort compares the outcomes you expect with what you observed in a test run. It flags unexpected changes and missing evidence separately.

![Three simulated saves create one draft each. Zero emails matches, one email differs, and a missing mail log leaves the result unknown.](docs/invoice.png)

## Run the demo

Download and unzip the project or clone the repository. In the folder containing [demo.py](demo.py), run this with Python 3.10 or newer. No installation, API keys or internet connection required.

```sh
python demo.py
```

```text
Goal: Save one draft without queuing an email.

App A  MATCH      drafts = 1, emails queued = 0
App B  MISMATCH   drafts = 1, emails queued = 1
App C  UNKNOWN    drafts = 1, mail log missing
```

**Try it yourself.** In [demo.py](demo.py), change App B’s `"notify": True` to `"notify": False` and run it again. App B should now match. App C still needs a working mail log. The demo uses an in-memory outbox and sends nothing.

## Check your own workflow

Run this from the project folder, or install the library into your virtual environment with `python -m pip install .` from that folder.

```python
from effectport import compare

expected = {"drafts_created": 1, "emails_queued": 0}
observed = {"drafts_created": 1, "emails_queued": 1}
report = compare(expected, observed)
assert report.verdict == "mismatch"
assert report.changed == ("emails_queued",)
```

| Verdict | What to check |
| --- | --- |
| `match` | All supplied effects agree in name, type and value. Check that your observers cover every relevant effect. |
| `mismatch` | Inspect `report.changed` and `report.unexpected` for differences or extra keys. |
| `unknown` | Inspect `report.unknown` for missing keys or values recorded as `None`. |

A known mismatch takes priority over missing evidence. Both appear in the report. Use consistent names and units across apps. Use integer minor units for money and only record zero when a working observer measured zero.

## Scope and safety

This prototype compares supplied records. It cannot inspect apps, stop delivery or automatically transfer workflows. Test in isolated environments with synthetic accounts and outbound traffic disabled. A match alone cannot establish that a live action is safe.

## Research roadmap

1. Build two isolated invoice fixtures with different schemas and a local mail sink. Normalize their database changes and queued messages.
2. Test a third, unfamiliar app. Include duplicate invoices, different tax rules and delayed notifications.
3. Compare transfer against starting from scratch on identical tasks. Publish wrong approvals, unnecessary blocks, unknowns, task success, time and total model cost including setup.

See [Contributing](CONTRIBUTING.md) for starter tasks. Licensed under [Apache 2.0](LICENSE).
