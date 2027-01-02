# What the transfer and developer tools can do

This is what the research preview on main does and does not do yet. Use a checkout
with Python 3.12 and Chrome or Chromium. The earlier PyPI alpha has a smaller API.

## Try word matching

In an isolated test environment, run from the repository root

```sh
python -m pip install '.[browser]' -r integration/transfer-requirements.txt
python integration/admin_transfer.py
```

The [demo](../integration/admin_transfer.py) records creating a Team in Flask-Admin.
It then asks for a new record with a different name in Django Admin. It infers
the target table, column and four controls. The source recording supplies the
navigation pattern. The developer supplies the disposable apps, start pages,
sign-in setup, a reviewed audit exclusion and the new name.

| Source | Target chosen at runtime |
| --- | --- |
| Teams | Groups |
| Create | Add group |
| Name * | Name: |
| Save | Save |

The trial checks SQLite and the Django test mail backend. A separate Django ORM
query requires exactly one group with the requested name. The source model has
no mail transport and uses a fixed zero. The two frameworks use test configurations
with synthetic data. This is a regression test developed against known frameworks.
It cannot establish generalization to unseen applications.

## Phase 2

Each step is measured against the rule set for it, not against what its tests cover.

| Step | Done when | Status | What is true today |
| --- | --- | --- | --- |
| 7 | A different recording produces a different skill | Done | Holds for [five scripted recordings on Invoice Machine](../integration/learn.py), with [private values hidden](../tests/test_private.py). On 2 January 2027 a person recorded adding a client in Invoice App. Claude then did that task in Inkvoice with other values, and the result was a match. One task by one person so far |
| 8 | Three different actions work, with no expected result written for any of them | Done | [Four tasks on Invoice Machine](../integration/learn.py) are each learned once and judged again with other values. The expected result comes from the recording, and a [test](../tests/test_skill.py) checks that the code names no task. Used in the app it was recorded in |
| 9 | An AI performs the task in a new app, compared with name matching and with the same AI without the skill | Partial | Claude did four tasks learned on Invoice Machine in Inkvoice and Invoice App, [24 of 24 runs](../integration/results/transfer.jsonl). **The same Claude without the skill also did 24 of 24**, so the demonstrated steps did not help it. Name matching did 1 of 8. Both apps were known while this was built |
| 10 | Catches a wrong record, duplicate, changed value, late change, extra email and an AI that did nothing, among many records | Partial | [56 faults and controls](../integration/faults.py) in Inkvoice and Invoice App, each with 60 clients and 90 invoices. CI runs them all. A change that comes after the waiting time is missed |
| 11 | The whole app runs isolated, with only the test mail server in reach | Done | [Three real apps](../integration/whole_apps.py) run whole in [a sandbox](../effectport/sandbox.py) on macOS and Linux. A probe inside cannot reach the internet or touch host files, and [the same probe outside can](../tests/test_sandbox.py). Windows is not supported |
| 12 | Every transferred task gets a verdict, and missing evidence is never a match | Done | All [56 transfer runs](../integration/results/transfer.jsonl) got the right verdict, with no false match. Unmeasured mail gives `unknown` in every task |
| 13 | Retries in a fresh sandbox, with a limit, and saves what worked | Done | Claude repaired [a renamed button in both apps and a moved field](../integration/results/repair.json), each on the first of three tries. When the app was changed to delete for good, nothing was saved. The expected result is [checked to be the same](../tests/test_route.py) before and after |

The automatic path supports one inserted row of directly stored text fields,
a similar sequence of links and buttons, English labels, and one level of native
HTML disclosure. It uses a small shared vocabulary and token overlap. Ties stop
the attempt. A high lexical score can still be wrong. Never point it at production.
The separate draft deletion lab uses reviewed callbacks. It does not click Delete
in an arbitrary app. Missing Inkvoice mail evidence still prevents promotion.

A [local action-ranking experiment](../integration/local_trial.md) compares source labels, no labels and word matching on two development fixtures. General transfer remains unproven.

## Phase 3

| Step | Capability | Evidence |
| --- | --- | --- |
| 14 | Python API | [Automatic and manual replay](replay.md) |
| 15 | Browser adapter | Real Chromium in CI |
| 16 | Experimental native label evidence | [Win32, AppKit, GTK](../integration/native.py) and [Tk](../integration/desktop.py) |
| 17 | Embedding adapters | [Local models](transfer.md) and [installed provider SDKs](../integration/providers.py) |
| 18 | MCP observation (Partial) | Launch-configured SQLite and local SMTP only.  [Stdio client](../integration/interfaces.py) |
| 19 | Bounded schema and vector caches | [Cache and failure tests](../tests/test_replay.py) and [request counts](../integration/providers.py) |
| 20 | CLI with machine-readable results | [Exit codes and input errors](../tests/test_tools.py) |

Run `python integration/providers.py` after installing the demo dependencies.
The loopback benchmark repeats one ranking ten times with two unique strings.
Each installed SDK makes 30 requests without caching and 2 with caching. These are
HTTP fixture counts. They say nothing about live provider accuracy, pricing or latency.
See [developer usage](developers.md) for adapter boundaries.
