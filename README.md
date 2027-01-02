# EffectPort

**Your AI agent says “done”. Was it?** EffectPort checks what actually changed in a SQLite database and a test inbox. Use it in Python tests or through MCP.

![Five simulated invoice actions. Only moving the right draft to the trash matches.](https://raw.githubusercontent.com/AtulJoshi1206/effectport/main/site/demo.gif)

## Try it locally

Python 3.10+ in a virtual environment. Install the latest source for this demo. The older PyPI package lacks this command.

```sh
python -m pip install https://github.com/AtulJoshi1206/effectport/archive/refs/heads/main.zip
effectport demo
```

Five simulated actions run against temporary SQLite files and a local test mail server. No API key or external delivery. From a checkout, run `python -m effectport demo` without installing.

## Check your own test

```python
from effectport import added, expect

def check_client(test_db, agent):
    with expect(test_db, added("clients", name="Ada Ltd"), mail="unmonitored") as check:
        agent.run("Add a client called Ada Ltd")
    print(check)
    assert check.ok
```

A **match** covers only the measured effects. A **mismatch** means something differed. **Unknown** means evidence is missing. Here the operator explicitly excludes mail. Omit that option without a working mail monitor and an otherwise correct write returns unknown.

Use disposable test data. The context manager observes the block with its normal permissions and cannot undo it. It can miss transient writes, concurrent activity, effects after its wait and external services it cannot observe.

## What happened in real apps

Invoice Machine restored a deleted draft. Invoice App removed the draft and its item from the tested tables. Both apps followed their own designs. [Run the comparison](https://github.com/AtulJoshi1206/effectport/blob/main/integration/README.md).

**SolidInvoice scored 0/3** on the [frozen trial](https://github.com/AtulJoshi1206/effectport/issues/13#issuecomment-8304252422). Login was unavailable. Insertion failed while reading SQLite and the other two actions were unsupported. Exact name matching also scored 0/3. There was no AI executor in that tag.

On known development apps Claude completed [24/24 both with and without the skill](https://github.com/AtulJoshi1206/effectport/blob/main/integration/results/transfer.jsonl). The skill showed no success advantage in that trial. Word matching is a separate baseline.
A [local model trial](https://github.com/AtulJoshi1206/effectport/blob/main/integration/local_trial.md) found a benefit on two small admin fixtures. Both model variants also took an unnecessary step after deleting a draft.

## More examples

[Python guide](https://github.com/AtulJoshi1206/effectport/blob/main/docs/guide.md) · [MCP setup](https://github.com/AtulJoshi1206/effectport/blob/main/docs/developers.md) · [Research status](https://github.com/AtulJoshi1206/effectport/blob/main/docs/phases.md) · [Contribute](https://github.com/AtulJoshi1206/effectport/blob/main/CONTRIBUTING.md)

Experimental alpha · [Apache 2.0](https://github.com/AtulJoshi1206/effectport/blob/main/LICENSE)

<details>
<summary>Original two-app demo output from python demo.py</summary>

```text
Goal: Add one invoice with no other row changes.
AppA MATCH ()
AppB MISMATCH ('outgoing_mail.added',)
Missing invoice evidence: UNKNOWN
```
</details>
