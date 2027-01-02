# What the transfer and developer tools can do

These are the acceptance checks for the research preview on main. Use a checkout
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

| Step | Capability | Evidence |
| --- | --- | --- |
| 7 | Record browser demonstrations, with private values hidden | [Five recordings on Invoice Machine](../integration/learn.py) and [privacy checks](../tests/test_private.py) |
| 8 | Replace demonstrated values with named inputs | [Repeated tasks and password handling](../tests/test_record.py) |
| 9 | Transfer text inserts and propose reversible draft deletion mappings | [Admin demo](../integration/admin_transfer.py) and [transfer lab](transfer.md) |
| 10 | Flag missing evidence, duplicate rows, changed values and late writes | [Browser and database checks](../tests/test_replay.py) |
| 11 | Run selected trials with networking disabled | [Docker runner](../integration/offline.sh) for synthetic insert and deletion trials |
| 12 | Independently check stored effects and restoration | [App checks](../integration/check.py) and Django ORM assertion |
| 13 | Repair renamed labels, relocated or collapsed fields and column mappings | [Route tests](../tests/test_replay.py) and [assignment checks](../tests/test_skills.py) |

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
