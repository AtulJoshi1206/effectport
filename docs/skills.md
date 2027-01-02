# Skills

Experimental. Use apps with made-up data on your own computer.

## Record a task

Install the browser extra and have Google Chrome or Chromium installed.

```sh
python -m pip install ".[browser]"
python -m effectport.record http://127.0.0.1:8080 path/to/app.db add-client.json
```

A browser opens. Go to where the task starts and press Enter in the terminal. Do the task once and press Enter again.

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

## Limits

- Frames and closed shadow roots are not read. Dragging, drawing and file uploads are not recorded.
- Browser confirm boxes are dismissed by default. Disposable test fixtures can opt in with Recorder(page, db, accept_confirmations=True).
- A value shorter than four letters in a picked row is not used to identify it.
- SQLite only.
