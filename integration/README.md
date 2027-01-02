# Invoice integration benchmark

From the repository root run

```sh
bash integration/run.sh
```

Use an isolated Linux development container with Python 3.12, uv, Git, Node 24, npm, native build tools and the libraries for WeasyPrint (Pango). Set EFFECTPORT_BIND to the private local IPv4 address or ensure the hostname resolves to a private non-loopback IPv4 address on the container. Allow package downloads and GitHub access. The script installs and executes third-party code in a temporary directory. Run without production secrets. The first install can take several minutes.

The script runs unit tests, checks out three fixed revisions and installs EffectPort in a fresh environment. Each case starts with a new SQLite database. A temporary aiosmtpd server binds to the machine's private address on a random port. It accepts DATA only from the same address, counts messages and discards them without relaying. Use a dedicated network namespace. Invoice Machine refuses loopback SMTP.

| Workflow | Invoice Machine | Invoice App | Required evidence |
| --- | --- | --- | --- |
| delete draft | match | mismatch | Expect a retained draft and one item. Verify restoration in Invoice Machine |
| numbered draft | match | mismatch | Require a number, draft status, 10000 cents and USD |
| draft | match | match | One invoice with status draft, one item, zero messages |
| send | mismatch | mismatch | One captured message absent from the goal. Invoice App also finalises the invoice, a mismatch on status |
| off | unknown | unknown | Draft with no SMTP counter supplied |

[Invoice Machine](https://github.com/davidtorcivia/invoice-machine/tree/abc8b466fdb9e56a7dba1075ee292fc34365a410) runs its invoice service and, in the send case, its plain-message service with the invoice ID. [Invoice App](https://github.com/JlordS32/invoice-app/tree/78d728cd8cc6a20cbc00505e2230729c1ac9f189) runs its HTTP routes via Supertest and sends without a PDF. The harness deliberately adds a send step. Neither app was found to email automatically on draft save.

Both schemas use invoices and invoice_items. We normalize them to invoice and item. The demo and unit suite separately test bills versus invoices. We exclude events and invoice_events as audit logs. In the send case Invoice App also added three settings rows during the first trial.

The script prints elapsed seconds including action execution and observation, excluding setup. Node timings include process startup. Compare verdicts, not relative app speeds. A wrong verdict or missing expected evidence exits with failure.

The check waits 500 ms after the action returns, reads the database and then reads the counter. It cannot establish recipient identity, detect late messages, or monitor other transports. Use an independent sink per concurrent run. A disabled counter reports unknown even when no messages were expected.


The delete test reuses the newly created draft in each disposable database. Invoice Machine marks the row deleted, which appears in the multiset diff as a removal and an addition. We also inspect the deletion timestamp and call restore. Invoice App removes both records. No production records are involved.

Invoice Machine stores totals in dollars. Invoice App uses cents and falls back to the business currency on drafts, so we read its effective currency from the create response. The benchmark compares number assignment rather than requiring identical sequence numbers across apps. The mail-disabled case uses a separate row-count contract to isolate unknown mail evidence.

## Third app

Install Bun 1.3.14 alongside Node. The runner also fetches [Inkvoice](https://github.com/pigontech/inkvoice/tree/7cd15cba3eb936bbd53ac415bd3eb7f4f2bf4a12). Its adapter calls upstream create, delete and restore services. The profile excludes activity logs and SQLite search index tables. The runner checks a USD 100 draft, its provisional DRAFT- number, soft deletion and restoration. Inkvoice's mail settings do not route to our SMTP sink, so no counter is supplied. Its save and delete checks must both report `unknown`, with `smtp.added` as the only missing evidence and no changed or unexpected effects. The send and disabled-counter scenarios cover the other two apps.

The two final reads are sequential and do not form a single atomic snapshot.

## Whole apps in the sandbox

`integration/whole_apps.py` starts each real app inside [the sandbox](../effectport/sandbox.py), opens its first page and then tries to get out from there. It must fail to reach the internet or a name server, and to read, change, add or delete a file of this computer. Reaching the test mail server must work. The recording and transfer scripts use the same sandbox.

Linux needs `bubblewrap` and permission for ordinary users to isolate programs. Ubuntu 24.04 refuses that by default, so `run.sh` allows it on GitHub's throwaway runners and nowhere else. macOS needs nothing. On macOS, Invoice Machine's mail is not measured, because it refuses a mail server on the same computer.
