# Do source labels help a local model choose actions?

The first development run measured final database effects on two small admin apps.
Neither was held out. We tried the interfaces while building the policy. The cases
share layouts and vary synthetic values, so ten repetitions are not ten independent
apps. This does not establish general transfer.

| Policy | Matched / 60 | Mismatches with writes | Browser errors | Action seconds, total | Encoder tokens, padded |
| --- | ---: | ---: | ---: | ---: | ---: |
| Word overlap | 40 | 10 | 20 | 164.39 | 0 |
| MiniLM | 48 | 12 | 1 | 163.88 | 191,616 |
| Same MiniLM with source click labels | 60 | 0 | 0 | 145.05 | 190,080 |

All three cost $0 in API fees. Local compute and setup time are excluded.
[Raw trials](results/local-initial.jsonl) include the visible steps, time, token counts,
verdict and changed tables. No verdict was unknown. An error can occur after a
successful write. Wrong writes count trials with any measured write and a mismatch,
including framework metadata. The score does not require a clean stop.

| App and action | Words | MiniLM | With labels |
| --- | ---: | ---: | ---: |
| Flask-Admin, add client | 10 | 0 | 10 |
| Flask-Admin, change email | 10 | 10 | 10 |
| Flask-Admin, delete draft | 0 | 10 | 10 |
| Django Admin, add client | 0 | 9 | 10 |
| Django Admin, change email | 10 | 10 | 10 |
| Django Admin, delete draft | 10 | 9 | 10 |

The clearest difference was on Flask-Admin. Without source labels MiniLM added
an invoice instead of a client ten times. Word overlap removed a client instead
of a draft ten times. Two MiniLM failures on Django included first-use content
type writes. A follow-up option initializes that metadata before scoring.
Both neural arms navigated to Users after deleting a Django draft in all ten
runs. That extra navigation was unnecessary and did not change the measured
business data. A database match alone cannot certify correct UI behavior.

## How it works

[Fixtures](admin_fixtures.py) use real admin frameworks with two clients and two
invoices, including a distractor. Setup signs in through a normal local form
with a temporary account before scoring. The harness restores cookies and
resets the two business tables between trials. It rotates policy order. Other
framework state and the browser cache persist. Test data only. No mail transport
is measured. The operator excludes the Django admin log and sets the database
and contract. Direct Python Monitor calls bracket the action. There is no
paid model, MCP transport or process sandbox in this benchmark.

[The policy](local_trial.py) supplies generic intents, tracks visited labels,
narrows choices to a matching row when possible and supplies the task values.
MiniLM ranks visible labels at each decision. Playwright executes the selections
for up to six turns. The harness accepts confirmation dialogs in these disposable
apps. No per-target click sequence is supplied. The skill arm adds the click
labels from [Invoice Machine recordings](kept/) to the queries. The other neural
arm receives the same structured goals without those labels. The lexical arm
uses word overlap with first-in-page tie breaking. This tests a narrow ranking
policy, not autonomous planning. Model cache resets between trials. The clock
covers the policy and browser actions, excluding login, reset and judgement.

## Reproduce from the repository root

Use Python 3.12, Chromium and a trusted local MiniLM export. The run used
Flask-Admin 2.2.2, Flask 3.1.3, SQLAlchemy 2.1.10, Django 5.2.20, Chromium 156,
Playwright 1.66.1, ONNX Runtime 1.32.0 and tokenizers 0.22.2. The local files
in EFFECTPORT_MODEL had these SHA-256 digests.

```text
b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21  model_quint8_avx2.onnx
be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037  tokenizer.json
```

```sh
python -m pip install '.[learning,browser]' -r integration/transfer-requirements.txt
export CHROMIUM="$(command -v chromium)"
export EFFECTPORT_MODEL=/path/to/local/model
PYTHONPATH=. python integration/local_trial.py > initial.jsonl
python integration/local_report.py initial.jsonl
WARM_METADATA=1 PYTHONPATH=. python integration/local_trial.py > warm.jsonl
python integration/local_report.py warm.jsonl
```

The offline unit tests check the published counts and reject missing, repeated
or inconsistent rows. CI does not download the model or rerun this experiment.
