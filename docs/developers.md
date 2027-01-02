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

Install `python -m pip install '.[mcp]'`. Configure a stdio client to launch the absolute path of the virtual environment's `effectport-mcp` executable with no arguments. It exposes only `evaluate(expected, observed)` for inline dictionaries. There is no file access tool or execution tool. Supply only non-sensitive evidence.

## Interface evidence

- Browser: install `.[browser]` and use `effectport.browser(page, {"status": "#status"})` with a synchronous Playwright page.
- Desktop: use `effectport.desktop(session, {"status": ("accessibility id", "status")})` with an existing compatible Appium/WebDriver session and selectors supported by its driver. The library does not install drivers or start a desktop. This adapter has mock coverage only. Native Windows, macOS and Linux compatibility remains unverified.
- Both read displayed text. Missing, hidden or ambiguous targets return None. Driver errors propagate. UI text alone cannot verify a database change.

## Embeddings

`effectport.models.embedding_ranker(embed)` takes a callable returning one numeric vector per string. For example, pass `lambda text: client.embeddings.create(model=model, input=text).data[0].embedding` with your own compatible client. This shares schema names with the provider. Use the local MiniLM option in the transfer lab for private schemas. Each ranker caches up to 512 vectors in memory. Create a fresh ranker when switching models. No execution verdict is cached.

## Desktop applications with Tk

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
the configured service and can incur charges. CI uses simulated SDK responses. The local
MiniLM trial requires no service credentials.

[Form replay](replay.md) verifies each run again even when reusing a route.
