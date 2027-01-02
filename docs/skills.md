# Skills

Experimental. Use apps with made-up data on your own computer.

## Record a task

Install the browser extra and have Google Chrome or Chromium installed.

```sh
python -m pip install ".[browser]"
python -m effectport.record http://127.0.0.1:8080 path/to/app.db add-client.json
```

A browser opens and recording starts. Do the task once in that window. Each step appears in the terminal as you do it. When the task is finished and saved, press Enter in the terminal. Nothing is saved until the app has changed something, so an early Enter does no harm.

The recording holds:

- **Steps.** Each click, typed value, choice and key, named by its role and visible label. Nobody writes labels. Use trusted pages only. A page can call the recording binding directly.
- **Changes.** Every record the task added, changed or removed, before and after.
- **Linked records**, such as the client an invoice belongs to, and which columns hold one of a few values, such as a status.

The browser uses a restrictive proxy. This does not isolate the server. 

**Private values are hidden before the file is written.** That covers:

- Text typed in password, one-time-code and card fields, wherever else it turns up.
- Columns and fields named for a secret, such as `password_hash`, `api_key` or `session_token`.
- Values shaped like one: password hashes, private keys, common API tokens and card numbers.

A hidden value reads `[hidden]`, or `[hidden, changed]` if the task changed it. Checking one gives `unknown`. Only you can read the file.

This cannot recognise everything. Names, email addresses and other personal details are kept, because the skill is learned from them. **Use made-up data, and read the file before sharing it.**

## Turn it into a skill

```python
from effectport.record import Recording
from effectport.skill import learn

skill = learn(Recording.load("add-client.json"))
print(skill.describe())
```

```text
1. click link "Clients"
2. click link "New Client"
3. fill textbox "Business Name" with {clients.business_name}
4. fill textbox "Email" with {clients.email}
5. click button "Create Client"
```

Each typed value becomes an input named after the column that stored it. A record you picked from a list becomes an input too, named by the values that were visible in its row.

## What the skill expects

`learn` also works out what the task leads to. It asks where each stored value came from: an input, two inputs multiplied, a link to the record you chose, a status that was on screen, or a date that was set.

```python
print(skill.outcome())
```

```text
Adds 1 record in clients: clients.business_name {clients.business_name}, clients.email {clients.email}.
Sends no email. Nothing else changes.
```

Read it before relying on it. One demonstration cannot show every rule. Changes that nothing explains, such as new ids and default values, are listed in `skill.unexplained` and are not checked.

## Judge a run

```python
from effectport.changes import read
from effectport.mailbox import Mailbox
from effectport.verify import verify

before = read("app.db")
...  # someone or something does the task
result = verify(skill, {"clients.business_name": "Fern Optics", "clients.email": "desk@fern.example"},
                before, read("app.db"), mail=mail())
print(result.verdict, result.reasons())
```

Only the database and the mail count are read. Nobody's claim about the run is used.

| Verdict | Meaning |
| --- | --- |
| `match` | Everything expected happened to the right record, and nothing else changed |
| `mismatch` | A difference, named with what was expected and what was found |
| `unknown` | No difference was seen, but some evidence is missing |

`Mailbox` is a local server that never passes mail on. Its count stays unknown until the app delivers one message through `mailbox.prove(...)`. Otherwise an app that never could send mail would look like one that chose not to.

## Use a skill in another app

```python
from effectport import mapping, perform
from effectport.claude import Claude
from effectport.screen import Screen

model = Claude()                                          # Uses the Claude Code command line, signed in.
before = read("app.db")
profile, replies = mapping.ask(skill, before, model)      # Where this app keeps things.
run = perform.by_model(Screen(page), model, perform.taught("add client", skill, inputs), inputs.values())
result = verify(skill, inputs, before, read("app.db"), profile, mail=mail())
```

- **Profile mapping** matches the skill's fields to the new app's tables. It is settled before anything is done. A model may only name places that exist, and may not set aside a table that could hold an email, a payment or a job.
- **Acting** shows the model one screen at a time as text. It answers with clicks and typing. It has no tools, and sees no files.
- **Judging** ignores what the model says. `run.said` is kept only to compare it with the truth.

Any function that takes `(system, prompt)` and returns a `Reply` can replace Claude. Text from the screen and the database goes to the model, so use made-up data.

## Keep a way that worked, and repair it

```python
from effectport.route import follow, keep, repair

route = keep(run, inputs, profile, skill, result)   # Refused unless the result was a match.
follow(screen, route, other_inputs)                 # Done again without a model.
```

When the app changes, `follow` stops at the first step that no longer fits. `repair` lets a model carry on from there, each try in a fresh app and at most three. It saves the new route only if `verify` gives a match against the **same** expected result. It cannot change what the skill expects.

## Limits

- Frames and closed shadow roots are not read. Dragging, drawing and file uploads are not recorded.
- Browser confirm boxes are dismissed by default. Disposable test fixtures can opt in with Recorder(page, db, accept_confirmations=True).
- A value shorter than four letters in a picked row is not used to identify it.
- SQLite only.
- A route that picks a record from a long list may depend on where the list shows it. Try it with other values before relying on it, as [keep.py](../integration/keep.py) does.
- A record in a state that was not demonstrated gives `unknown`. A skill shown on a draft says nothing about a sent invoice.
- Columns of a new record that the skill does not mention are not checked. The list is in `skill.unexplained`.
