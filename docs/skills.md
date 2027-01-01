# Skills

Experimental. Use apps with made-up data on your own computer.

## Record a task

Install the browser extra and have Google Chrome installed.

```sh
python -m pip install ".[browser]"
python -m effectport.record http://127.0.0.1:8080 path/to/app.db add-client.json
```

A browser opens. Go to where the task starts and press Enter in the terminal. Do the task once and press Enter again.

The recording holds:

- **Steps.** Each click, typed value, choice and key, named by its role and visible label. Nobody writes labels. Only real input counts, so scripts on the page cannot add steps.
- **Changes.** Every record the task added, changed or removed, before and after.
- **Linked records**, such as the client an invoice belongs to, and which columns hold one of a few values, such as a status.

The page can reach the app and nothing else. Passwords are never kept. Other typed values and the changed records are kept in the file, so read it before sharing it.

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
- Browser confirm boxes are answered yes while recording, and the step says so.
- A value shorter than four letters in a picked row is not used to identify it.
- SQLite only.
