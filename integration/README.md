# Invoice integration benchmark

From the repository root run

```sh
bash integration/run.sh
```

Use an isolated Linux development container with Python 3.12, uv, Git, Node 24, npm, native build tools and the libraries for WeasyPrint (Pango). The hostname must resolve to a private non-loopback IPv4 address on the container. Allow package downloads and GitHub access. The script installs and executes third-party code in a temporary directory. Run without production secrets. The first install can take several minutes.

The script runs unit tests, checks out two fixed revisions and installs EffectPort in a fresh environment. Each case starts with a new SQLite database. A temporary aiosmtpd server binds to the machine's private address on a random port. It accepts DATA only from the same address, counts messages and discards them without relaying. Use a dedicated network namespace. Invoice Machine refuses loopback SMTP.

| Workflow | Invoice Machine | Invoice App | Required evidence |
| --- | --- | --- | --- |
| draft | match | match | One invoice and one item, zero messages |
| send | mismatch | mismatch | One captured message absent from the goal |
| off | unknown | unknown | Draft with no SMTP counter supplied |

[Invoice Machine](https://github.com/davidtorcivia/invoice-machine/tree/abc8b466fdb9e56a7dba1075ee292fc34365a410) runs its invoice service and, in the send case, its plain-message service with the invoice ID. [Invoice App](https://github.com/JlordS32/invoice-app/tree/78d728cd8cc6a20cbc00505e2230729c1ac9f189) runs its HTTP routes via Supertest and sends without a PDF. The harness deliberately adds a send step. Neither app was found to email automatically on draft save.

Both schemas use invoices and invoice_items. We normalize them to invoice and item. The demo and unit suite separately test bills versus invoices. We exclude events and invoice_events as audit logs. In the send case Invoice App also added three settings rows during the first trial.

The script prints elapsed seconds including action execution and observation, excluding setup. Node timings include process startup. Compare verdicts, not relative app speeds. A wrong verdict or missing expected evidence exits with failure.

The counter measures acceptance within the synchronous observation window. It cannot establish recipient identity, detect late messages, or monitor other transports. Use an independent sink per concurrent run. A disabled counter reports unknown even when no messages were expected.
