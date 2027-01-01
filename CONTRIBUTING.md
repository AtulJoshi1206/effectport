# Your first contribution

1. Fork this repository to get your own writable copy. Clone your fork and run `python demo.py`.
2. Create a branch with `git switch -c test/duplicate-draft`.
3. Add a case to tests/test_effectport.py. Try a workflow that creates two drafts instead of one.
4. Run `python -m unittest discover -s tests -v`. Explain what the result demonstrates.
5. Commit your change and push your branch to your fork. Open a pull request against the original main branch.

Anyone can propose changes. @AtulJoshi1206 reviews and merges accepted contributions. Discuss changes to verdict semantics in an issue first. Keep feedback respectful and focused on the work. Contributions use the project's Apache 2.0 license.

## Starter tasks

- Add a regression test for a changed currency with an unchanged amount.
- Demonstrate a delayed email in an isolated synthetic fixture.
- Document how an observer distinguishes zero messages from unavailable evidence.

Use fictional records only. Never submit credentials, customer data or production traces.
