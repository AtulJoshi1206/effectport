# Operating EffectPort

## Scope for 0.3.0a1

Use the CLI for supplied evidence. The MCP server reads its own configured
database before and after each action. The base install requires Python 3.10 or later and has no third-party
runtime dependencies. Install the reviewed wheel in an isolated environment and
pin its version and digest in your application's lock file.

Browser demonstrations, schema inference and automatic repair are experimental.
Run them only on trusted fixtures with a new database, no credentials, no external
delivery and no real customers. The SDK does not isolate Python callbacks.
`bash integration/offline.sh` runs selected synthetic checks in a container with
networking disabled after the build. Never treat a match as permission to execute
a live action.

## Observation contract

1. Record the application version, profile version, action identifier, observation
   window, monitored channels and exclusions with each run. Use synthetic IDs.
2. Isolate one writer and one counter namespace per trial. Sample counters before
   and after the action. Choose a window long enough for expected jobs and monitor
   the queue independently for later events.
3. A missing counter or reset is unknown. A known difference takes precedence.
   Treat unknowns, errors and mismatches as requiring human review. A failed
   callback can already have changed data. Discard the fixture before retrying.
4. Log verdicts, field names, elapsed time and observer health. Keep sensitive
   names out of labels. Do not ship raw recordings, prompt data, browser state
   or row values to telemetry. Store recordings privately and delete after review.
5. Alert on any wrong match in known checks or a lost observer. Stop rollout,
   retain the failing synthetic case, and repeat it on the previous pinned wheel.
   Reverting software does not undo application writes.

### Add a counter plugin

```python
from effectport import App, CounterPlugin

def check_draft(db, save, smtp_count, webhook_count):
    app = App(db, "machine", count=smtp_count, wait_seconds=1,
              plugins=[CounterPlugin("webhook", webhook_count)])
    return app.check("save draft", save)
```

The plugin is an explicitly supplied, trusted zero-argument function returning a
cumulative nonnegative integer. Use None for unavailable evidence. An OSError
also yields unknown. Unexpected exceptions propagate. A positive webhook delta
appears as an unexpected `webhook.added` unless included in the contract.
A counter cannot establish recipients, contents or absence of later delivery.

### Check invoice totals independently

```python
from effectport import invoice_goal

goal = invoice_goal([(2, "10.00"), (1, "0.005")], "USD", digits=2, rounding="line")
report = goal.check({"item.added": 2, "currency": "USD", "amount": 2001})
assert report.verdict == "match"
```

Supply line quantities and unit prices from the intended purchase. Obtain the
actual count, currency and integer minor-unit amount from independent evidence.
Use strings for decimal inputs. Half-up rounding may be applied to each line or
once to the invoice (`rounding="invoice"`). Set minor digits explicitly for
currencies such as JPY (0) and KWD (3). These are pre-tax totals. This helper
does not verify tax, discounts, payment settlement or individual item identities.

## Rollout and recovery

Build on Linux with Python 3.12 and `python -m pip install build twine`. From a
clean checkout run `bash integration/package.sh "$PWD/release-output"` with an
empty destination. This builds the wheel from the source distribution, checks
metadata and runs tests in a clean wheel install. Separately run the browser,
platform, provider and real-app jobs. Review the CI artifacts and release notes.

The manual **Publish verified package** workflow requires main and an exact
version. It repeats CI and publishes only that run's two verified files via
the PyPI trusted publisher, environment `pypi`. Reserve release approval for
maintainers. Test the alpha on a small opt-in workload before widening
rollout. Roll back by pinning the previous known-good version. For an incorrect
published artifact, yank it on PyPI and release a new version. Versions cannot
be reused. Keep production execution disabled throughout these checks.
