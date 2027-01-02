# Transfer one form between two apps

In the source app a user fills in **Name** and **Email**, then clicks **Create client**.
The target app calls the same fields **Full name** and **Contact email**.
EffectPort repeats the steps with fresh values, then checks the target database and mail counter.
The fixtures use different schemas, with 300 existing contacts each.

From a checkout with Chrome or Chromium installed, run

```sh
python -m pip install '.[browser]'
python -m unittest discover -s tests -p test_replay.py -v
```

The [executable example](../tests/test_replay.py) uses real Chromium and two designs of a
synthetic app. It simulates a zero counter because this configuration has no mail transport.
The fixture also checks that its search index mirrors only audit paths. The tests explicitly exclude that index and its shadow tables alongside the audit log. Review your own exclusions independently.
It checks duplicate writes, missing mail evidence and a renamed button.
For the real billing applications, see the separate [delete and restore trial](transfer.md).

## Use your own trusted fixtures

Supply a reviewed Recording of one insert with a measured zero mail delta. In the SDK,
`learn_recording(source)` names the inputs. The separate `learn` in the transfer lab
takes annotated steps for reversible deletion. Recordings can include private values.

```python
from effectport import replay_insert

def try_customer(source, factory):
    return replay_insert(
        source, factory,
        {"clients.name": "Second Ltd", "clients.email": "second@example.test"},
        table="customers",
        columns={"clients.name": "full_name", "clients.email": "contact_email"},
        aliases={"Clients": ["Customers"], "New client": ["Add customer"],
                 "Name": ["Full name"], "Email": ["Contact email"],
                 "Create client": ["Add to address book"]},
        ignore=("audit_log",), wait=0.5,
    )
```

`factory(folder)` must return a context manager that starts a fresh test app and shuts
it down on exit. Its object supplies `origin` (http://127.0.0.1 with an explicit port),
`db` (a database inside folder), and `mail()` (a dedicated cumulative counter).
Without the target counter, the result cannot match. Use a disposable offline environment.
The browser restricts requests and the temporary directory is removed after each trial.
Python factories and app servers still have the permissions of their processes.

Read `trial.report.verdict`. Only a match returns a nonempty `trial.route`. Save the
labels privately and pass them as `route=trial.route` with the same source and mapping
on a later trial. For a renamed button supply an additional reviewed alias. A unique
visible replacement can be used and checked again. Missing or ambiguous controls raise
StepError. No live actions are authorized. Labels and mappings are trusted input.

Only directly stored text fields are supported. The check covers the mapped columns,
one insertion, other tracked row changes outside the ignore list and the mail delta
during the wait window. Unmapped columns, virtual tables, later jobs and other channels
remain outside the verdict. A mismatch can be detected after the write has occurred.

## Run the trials with the network disabled

From a checkout with Git and Docker installed, run `bash integration/offline.sh`.
The build downloads Chromium and Playwright and copies source from the current
Git commit. Local uncommitted edits are excluded. The trials then run inside
a temporary non-root container with only loopback networking, a read-only test marker as its sole host bind mount,
a read-only root filesystem and writable temporary storage. This covers the
form replay tests and SQLite mapping trials. Calling the Python SDK directly
does not start a container. Use only trusted code and synthetic data.

## Infer the mapping automatically

The [cross-framework example](phases.md) uses this SDK path. For the customer
fixture above the call becomes

```python
from effectport import transfer_insert, save_route, load_route

def transfer_customer(source, factory):
    values = {"clients.name": "Second Ltd", "clients.email": "second@example.test"}
    trial = transfer_insert(source, factory, values, ignore=("audit_log",))
    if trial.report.verdict == "match":
        save_route(trial, "customer-route.json")
    return trial.report
```

Pass `route=load_route("customer-route.json")` on a future trial to check for
conflicting controls. Labels are resolved again. A vanished label may be repaired
when a unique alternative exists. Ambiguity raises StepError. Save a repaired
route under a new name. Files contain labels, which can be sensitive. Save
operations refuse to overwrite an existing file. The in-memory mapping cache
holds up to 128 schema and source-field combinations. Inspect it with
`effectport.mapping_cache()`. Every attempt reads fresh effects.

### What the automatic insert demo uses

The automatic runner uses word matching. When no table name overlaps the source,
it tries a unique exact set of field names apart from the id column. It then
compares visible link labels with the selected table name. Multiple compatible
tables stop the trial. A unique layout can still represent the wrong concept,
so only run against disposable data. The Flask-Admin example demonstrates this
heuristic and carries no evidence of AI generalization.
