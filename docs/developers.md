# Developer preview

Use a virtual environment. Run `python -m pip install .` from this branch.

## Command line

```sh
echo '{"drafts":1}' > expected.json
echo '{"drafts":1,"messages":1}' > observed.json
effectport expected.json observed.json
```

This intentionally returns 1. Exit codes are 0 for match, 1 for mismatch, 2 for input error and 3 for unknown. The CLI compares local JSON objects and runs no workflow.

## MCP

The operator installs the MCP extra and starts a dedicated stdio process with
`effectport-mcp --database /absolute/app.db --contract /absolute/goal.json`.
For example, use `{"action":"create","table":"customers","op":"add","after":{"name":"Demo"}}`.
Use before for remove and both before and after for update. Identify the target
in before. Only fields listed in after may change during an update. A column
named for edits, such as updated_at, may move forward. It is then listed under ignored.

A record that is saved with others needs every change listed:

```json
{"action": "save draft", "effects": [
  {"table": "invoices", "op": "add", "after": {"status": "draft", "total": 375}},
  {"table": "invoice_items", "op": "add", "after": {"description": "Paint", "quantity": 3}}]}
```

The line must point to the new invoice through a declared foreign key. If no key
is declared between the tables, the result is unknown. Write decimals as text, such as "375.5".

The agent calls `begin_check("create")`, acts through a separate UI, then calls
`finish_check(id)` once. Restart the process to abandon a pending check.
Only committed SQLite differences between those calls count. Use an isolated
database with one writer. Actor identity and transient effects are not verified.

**Email.** Add `--mail 2525` and point the app's mail settings at 127.0.0.1:2525.
The server keeps what it receives and never passes it on. Send one test message from
the app first. Until one has arrived, no email is unknown rather than zero. A contract
expects no email unless it says `"mail": 1`. Without `--mail` the result is unknown,
unless the contract says `"mail": "unmonitored"`, which every result then lists under
ignored. Mail sent through a web service instead of SMTP is not seen.

`finish_check` waits half a second for late saves and messages. Set `"wait_seconds"`
from 0 to 60. Anything later is missed. Keep the launch configuration and database access outside the agent.

## Interface evidence

- Browser: install `.[browser]` and use `effectport.browser(page, {"status": "#status"})` with a synchronous Playwright page.
- Desktop (experimental): use `effectport.desktop(session, {"status": ("accessibility id", "status")})` with an existing compatible Appium/WebDriver session and selectors supported by its driver. The library does not install drivers or start a desktop. This adapter has mock coverage only. The native label APIs below have separate platform tests.
- Both read displayed text. Missing, hidden or ambiguous targets return None. Driver errors propagate. UI text alone cannot verify a database change.

## Embeddings

`effectport.models.embedding_ranker(embed)` takes a callable returning one numeric vector per string. For example, pass `lambda text: client.embeddings.create(model=model, input=text).data[0].embedding` with your own compatible client. This shares schema names with the provider. Use the local MiniLM option in the transfer lab for private schemas. Each ranker caches up to 512 vectors in memory. Create a fresh ranker when switching models. No execution verdict is cached.

## Desktop applications with Tk (experimental)

Call `effectport.tk_desktop(window, {"invoice": "status"})` in the GUI thread after
the window has been displayed. Name a label with `tk.Label(window, name="status", text="Draft")`.
The adapter reads the text option of uniquely named visible widgets in that window.
It cannot inspect arbitrary external apps. CI exercises [a live Tk window](../integration/desktop.py)
on macOS, Windows and Linux. External WebDriver sessions remain separately configured.

## Provider clients

Pass `effectport.models.openai_ranker(client, model=model_id)` or
`effectport.models.gemini_ranker(client, model=model_id)` as the rank argument to
`propose` or `adapt`. Supply a synchronous OpenAI or google-genai client and an embedding
model available to your account. These optional adapters send schema names and prompts to
the configured service and can incur charges. CI runs installed SDKs against local HTTP fixtures. The local
MiniLM trial requires no service credentials.

[Form replay](replay.md) verifies each run again even when reusing a route.

## Verify a recording

```sh
echo '{"table":"customers","fields":{"name":"Demo"}}' > contract.json
echo '{"changes":[{"op":"add","table":"customers","after":{"name":"Demo"}}],"mail":0}' > recording.json
effectport --insert contract.json recording.json
```

The CLI insert mode compares supplied JSON. MCP instead observes SQLite directly.
Omitting the mail count returns unknown if everything else matches. Every extra
change is reported. Use trusted evidence for CLI comparisons.

## Native labels (experimental)

Call these functions from the owning application on its UI thread. Each returns
a mapping of evidence names to label text. Missing, hidden and duplicate labels
yield None. They read controls inside the supplied window and have no click API.

| Platform | Call | Optional dependency |
| --- | --- | --- |
| Windows | `win32_labels(hwnd, {"state":101})` | pywin32 |
| macOS | `appkit_labels(window, {"state":"status"})` | pyobjc-framework-Cocoa |
| Linux | `gtk_labels(window, {"state":"status"})` | PyGObject with GTK 3 |

See [live platform tests](../integration/native.py) for the exact widget types.

## Skipped tables

Recordings and verification reports name unobserved virtual and shadow tables in
`skipped`, including names present in only one snapshot. Even a successful insert
is unknown if any skipped name is unreviewed. A known wrong write still wins.
Inspect each name before passing an explicit list to the Python `ignore` argument
or the operator's MCP contract `ignore` array. Ignoring a table excludes its
writes from review. Never ignore a real outbox just to obtain a match. Legacy
recordings loaded without coverage information need a fresh recording.
