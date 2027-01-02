# EffectPort guide

**Can you undo “Delete draft”?** An AI assistant might learn that deleting a draft moves it to the trash. We tried the same task in two real billing apps with disposable data.

| What happened | Invoice Machine | Invoice App |
| --- | --- | --- |
| After deleting one draft | Invoice marked deleted, item retained | Invoice and item rows removed |
| Can the app restore it? | Restored through the app service | No retained draft in the tested tables |
| Expected a recoverable deletion | **Match** | **Mismatch** |

Neither app is wrong. They are designed differently.

This checks the application database. Backups and external recovery systems are outside the test.

**Even saving has a hidden difference.** Both apps created a $100 USD draft with one item. Invoice Machine assigned a number immediately. Invoice App left it blank. Checking row counts alone missed this.

Run `bash integration/run.sh` in an isolated Linux environment with the [benchmark prerequisites](https://github.com/AtulJoshi1206/effectport/blob/main/integration/README.md). The command runs the upstream applications on temporary data. See the [test code](https://github.com/AtulJoshi1206/effectport/blob/main/integration/check.py).

## Check a disposable draft with one call

```python
from effectport import App

def test_delete(database, delete_draft, count_test_emails):
    app = App(database, "ink", count=count_test_emails, wait_seconds=0.5)
    return app.check("delete draft", delete_draft)
```

Use an isolated test database containing exactly one active draft and one item. Deletion checks need one item linked by a single foreign key to the invoice or by a conventional column such as invoice_id or bill_id. Missing or ambiguous item evidence is unknown. Supply a trusted, zero-argument action and a dedicated SMTP counter. This executes the callback once and cannot undo it. Without a mail counter, missing evidence is reported as unknown. The benchmark separately tests actual restoration.

For `delete draft`, a match means the row is still there, its deletion marker is set, and its status, number, currency and amount are unchanged. A changed field is reported by name, such as `amount.changed`. If the profile maps no deletion column, a retained row is reported as unknown.

For `save draft`, a match also needs the one new row to have the status `draft`. An invoice that was finalised on save is a mismatch on `status`.

The bundled [profiles](https://github.com/AtulJoshi1206/effectport/tree/main/effectport/profiles) are `machine` (Invoice Machine), `node` (Invoice App), and `ink` (Inkvoice). A bare name such as `"ink"` always loads a bundled profile. To use your own, pass a path such as `"./billing.json"`. Profiles map tables and columns, specify major units or cents for two-decimal currencies, list ignored tables and define expected changes. Use `app.values(id)` to read fields, including amounts in cents. The benchmark also checks Inkvoice's placeholder number, delete and restore. Nothing measures Inkvoice's email there, so its verdicts are unknown rather than a match.

## Record a task and try word matching

[Try the Flask-Admin to Django Admin demo](https://github.com/AtulJoshi1206/effectport/blob/main/docs/phases.md). EffectPort records a Team form, finds the Group form and verifies the new group through Django’s ORM. The guide lists the scope and tests for steps 7–20.

Do a task once in an app with made-up data. EffectPort names each step from the screen, records what changed in the database, and turns the values you used into inputs. Recording another task gives another skill. The same task with other values gives the same one. See [Skills](https://github.com/AtulJoshi1206/effectport/blob/main/docs/skills.md).

[Replay a recorded form](https://github.com/AtulJoshi1206/effectport/blob/main/docs/replay.md) in a second disposable app. The example checks new values, duplicate writes and missing mail evidence. It requires reviewed field and label mappings.

## Quick local example

The smaller example below simulates an extra email in a local outbox. Neither real app sent mail on draft save in our tests.

EffectPort snapshots a SQLite database before and after a test action and compares the changes with your expectations. It flags unexpected changes and missing evidence separately.

![One invoice matches. A queued email makes it a mismatch. Missing invoice evidence is unknown.](https://raw.githubusercontent.com/AtulJoshi1206/effectport/main/docs/invoice.png)

### Run the demo

Download and unzip the project or clone the repository. In the folder containing [demo.py](https://github.com/AtulJoshi1206/effectport/blob/main/demo.py), run this with Python 3.10 or newer. No installation, API keys or internet connection required.

```sh
python demo.py
```

```text
Goal: Add one invoice with no other row changes.
AppA MATCH ()
AppB MISMATCH ('outgoing_mail.added',)
Missing invoice evidence: UNKNOWN
```

Both miniature apps write to temporary SQLite files. App A saves a row in `invoices`. App B saves one in `bills` and queues a notification in `outgoing_mail`. The goal mentions only invoices. EffectPort discovers the second write by scanning the database. The last line illustrates missing evidence separately.

**Try it yourself.** Remove the `INSERT INTO outgoing_mail` line from [demo.py](https://github.com/AtulJoshi1206/effectport/blob/main/demo.py) and rerun it. App B should match. No email leaves your machine.

## Test two real invoice applications

Run `bash integration/run.sh` in an isolated Linux environment with the [benchmark prerequisites](https://github.com/AtulJoshi1206/effectport/blob/main/integration/README.md). The harness uses Invoice App and Invoice Machine with temporary SQLite databases and a local SMTP sink.

| Action | Expected result in both apps |
| --- | --- |
| Create an invoice with one item | Match |
| Create it and also send a message | Mismatch on `smtp.added` |
| Create it with mail observation disabled | Unknown |

Use `observe_with_mail(db, save, count=read_message_count)` to include an isolated sink's cumulative message count. The database-only `observe` function has no visibility into SMTP. Use `wait_seconds=0.5` to wait half a second before the final database and mail checks. The default is zero. Later messages can still escape detection. A person must review the evidence and approve any live execution.

## Observe an isolated test action

```python
from effectport import Action, normalize, observe

def check_save(db, save):
    goal = Action("save", {"invoice.added": 1})
    changes = observe(db, save)
    return goal.check(normalize(changes, {"bills": "invoice"}))
```

Pass an existing SQLite file and a zero-argument function that commits before returning. The callback executes once with its normal permissions. **Use a disposable database and disable external delivery first.** EffectPort provides no sandbox or rollback. Exceptions propagate.

- Export a contract with `goal.to_dict()` and restore it with `Action(**data)`.
- Each table gets `.added` and `.removed` counts. Updates appear as removal plus addition. Table creation and deletion also produce `.created` and `.dropped` flags.
- Aliases are explicit. Unmapped tables keep their names and collisions raise an error. Use `ignore={"audit_log"}` only for reviewed noise. Changes in ignored tables aren't checked, but the table names are listed.
- Extra integer zeros on row counts represent no change. Other extra values including False and ordinary zeros remain unexpected. Extra None values are unknown.

Pass the observation directly to `goal.check` or through `normalize` to retain the excluded table names in `report.ignored`. Converting it to a plain dictionary loses this metadata.

For a value check, select one record by its unique key. Normalize money to integer minor units before comparing.

```python
from effectport import Action, read_fields

def check_status(db, invoice_id):
    fields = read_fields(db, "invoices", {"status": "status"},
                         key="id", identity=invoice_id)
    return Action("draft", {"status": "draft"}).check(fields)
```

Missing rows and SQL NULL produce unknown values. The invoice benchmark separately verifies that the row exists before interpreting a NULL number as unassigned.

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

Desktop integrations are experimental on every platform. CI uses synthetic windows. The insert runner handles simple forms. It uses written browser code. MCP reads a launch-configured SQLite database before and after one action. Only the CLI accepts supplied observations. An empty change list means an observed no-op. Use `"changes": null` for unavailable change evidence. Treat recordings as sensitive, including database changes and related records.

Snapshots scan and hold all included rows in memory. Use small isolated databases without concurrent writers. Net counts cannot verify amounts, draft status, transient writes, delayed jobs or direct network calls. A match alone cannot establish that a live action is safe.

## Alpha and playground

[Run the local playground and benchmarks](https://github.com/AtulJoshi1206/effectport/blob/main/docs/phase4.md) or read the [operations guide](https://github.com/AtulJoshi1206/effectport/blob/main/docs/operations.md) for counter plugins, multi-item totals, rollout and rollback. The alpha on this branch includes experimental browser automation. Use disposable fixtures for every workflow trial.

## Research roadmap

1. Extend pre-tax totals to discounts and app-specific tax rules.
2. Test a third, unfamiliar app. Include duplicate invoices, different tax rules and delayed notifications.
3. Compare transfer against starting from scratch on identical tasks. Publish wrong approvals, unnecessary blocks, unknowns, task success, time and total model cost including setup.

See [Contributing](https://github.com/AtulJoshi1206/effectport/blob/main/CONTRIBUTING.md) for starter tasks. Licensed under [Apache 2.0](https://github.com/AtulJoshi1206/effectport/blob/main/LICENSE).

See the [transfer lab](https://github.com/AtulJoshi1206/effectport/blob/main/docs/transfer.md) for experimental profile generation.

[Developer preview](https://github.com/AtulJoshi1206/effectport/blob/main/docs/developers.md) covers the CLI, MCP, interface evidence and model adapters.

## Check an isolated copy and a webhook

Point the test app at the yielded path. Each run gets a separate SQLite backup,
including committed WAL rows. Close the app and its workers before leaving the outer block.

```python
from threading import Event
from effectport import CounterPlugin, added, disposable, expect

def check_job(seed, start_job, test_server):
    finished = Event()
    webhook = CounterPlugin("webhook", test_server.request_count)
    with disposable(seed) as copy:
        with expect(copy, added("jobs", id=1), completed=finished, timeout=5,
                    counters=[(webhook, 0)], mail="unmonitored") as check:
            start_job(copy, finished)
        return check
```

Have a trusted worker set the fresh event after its last commit. A timeout leaves
completion unknown. A known discrepancy still takes precedence. Use a dedicated
test receiver with a verified connection and a cumulative count. An unavailable
or decreasing count is unknown. An unconnected counter stuck at zero cannot prove
the absence of calls. Each counter covers only requests reaching that receiver.

The default limit for the copy and each Python `expect` snapshot is 16 MiB of
logical SQLite pages. Pass `max_bytes` to each to change it. Too large before the
action stops the run. Too large afterward leaves database evidence unknown.
Python objects may take much more memory. This is intended for small fixtures.

Discarding a copy leaves the original rows alone. It does not restrict process
permissions or undo network, filesystem or other database effects. Keep external
delivery disabled and use [process isolation](../effectport/sandbox.py) for untrusted
work. Writers sharing one copy are indistinguishable. Use one copy and one
receiver per trial. Transient changes and jobs after the observation window can
still escape detection.
