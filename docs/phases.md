# What the transfer and developer tools can do

This is what the research preview on main does and does not do yet. Use a checkout
with Python 3.12 and Chrome or Chromium. The earlier PyPI alpha has a smaller API.

## Try a transfer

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
| 7 | A different recording produces a different skill | Partial | Holds for [five recordings on Invoice Machine](../integration/learn.py), with [private values hidden](../tests/test_private.py). All were scripted. No person has recorded a task |
| 8 | Three different actions work, with no expected result written for any of them | Done | [Four tasks on Invoice Machine](../integration/learn.py) are each learned once and judged again with other values. The expected result comes from the recording, and a [test](../tests/test_skill.py) checks that the code names no task. Used in the app it was recorded in |
| 9 | An AI performs the task in a new app, compared with name matching and with the same AI without the skill | Not done | Words are matched against a fixed list. Nothing uses an AI to operate a screen. [One framework pair](../integration/admin_transfer.py) works. The blind trial completed 0 of 3 tasks |
| 10 | Catches a wrong record, duplicate, changed value, late change, extra email and an AI that did nothing, among many records | Partial | Each is caught on [made-up databases](../tests/test_monitor.py). Not yet shown on a real app |
| 11 | The whole app runs isolated, with only the test mail server in reach | Done | [Three real apps](../integration/whole_apps.py) run whole in [a sandbox](../effectport/sandbox.py) on macOS and Linux. A probe inside cannot reach the internet or touch host files, and [the same probe outside can](../tests/test_sandbox.py). Windows is not supported |
| 12 | Every transferred task gets a verdict, and missing evidence is never a match | Partial | Holds for [the checks that exist](../integration/check.py). Few kinds of task can be transferred |
| 13 | Retries in a fresh sandbox, with a limit, and saves what worked | Partial | [Renamed and moved fields](../tests/test_replay.py) are handled from the same fixed word list. There is no retry |

The automatic path supports one inserted row of directly stored text fields,
a similar sequence of links and buttons, English labels, and one level of native
HTML disclosure. It uses a small shared vocabulary and token overlap. Ties stop
the attempt. A high lexical score can still be wrong. Never point it at production.
The separate draft deletion lab uses reviewed callbacks. It does not click Delete
in an arbitrary app. Missing Inkvoice mail evidence still prevents promotion.

The [change experiment](../tests/test_change_transfer.py) uses
`transfer_change(source, factory, identity=name, value=email)` for edits or
`transfer_change(source, factory, identity=number)` for trash. It requires
one recorded update and a visible unique target in a fresh disposable fixture.
It checks the target key and other row changes, allowing updated_at and reviewed
ignored tables. Trash requires a draft with a deleted_at column. The list check
assumes a stable URL. Retention cannot establish restorability. The routes use
written English control names. Neither experiment ran on a new unseen app.

## Phase 3

| Step | Capability | Evidence |
| --- | --- | --- |
| 14 | Python API | [Automatic and manual replay](replay.md) |
| 15 | Browser adapter | Real Chromium in CI |
| 16 | Experimental native label evidence | [Win32, AppKit, GTK](../integration/native.py) and [Tk](../integration/desktop.py) |
| 17 | Embedding adapters | [Local models](transfer.md) and [installed provider SDKs](../integration/providers.py) |
| 18 | Read-only MCP tools | [Stdio client](../integration/interfaces.py) |
| 19 | Bounded schema and vector caches | [Cache and failure tests](../tests/test_replay.py) and [request counts](../integration/providers.py) |
| 20 | CLI with machine-readable results | [Exit codes and input errors](../tests/test_tools.py) |

Run `python integration/providers.py` after installing the demo dependencies.
The loopback benchmark repeats one ranking ten times with two unique strings.
Each installed SDK makes 30 requests without caching and 2 with caching. These are
HTTP fixture counts. They say nothing about live provider accuracy, pricing or latency.
See [developer usage](developers.md) for adapter boundaries.
