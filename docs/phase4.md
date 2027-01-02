# Phase 4 · distribution and validation

The previous guide ends at step 20. This checklist groups the distribution
work by deliverable. The release candidate is staged separately from publication.

| Step | Deliverable | Reproduce |
| --- | --- | --- |
| 21 | Documentation and operations | [Runbook](operations.md), [API examples](developers.md), [security policy](../SECURITY.md) |
| 22 | Static project site | From the repository root, run `python -m http.server 8000 --bind 127.0.0.1 --directory site` |
| 23 | Interactive playground | Open the local site, choose a task and case, and download the example |
| 24 | Benchmarks | Run the three checks below |
| 25 | Observer plugins | [Counter plugin example](operations.md) and [tests](../tests/test_plugins.py) |
| 26 | Distribution | [Build and verify](../integration/package.sh), then use the manual [Trusted Publishing workflow](../.github/workflows/publish.yml) for an approved release |

The website has no remote dependencies or submission form. Its 30 examples
are precomputed by the Python engine. Run `python integration/benchmark.py --write`
after updating the fixtures. CI compares every rendered verdict with Python
at two viewport widths and checks the download. Deploy the contents of the
`playground` CI artifact to a static host.

## Benchmarks

Install from the repository root with `python -m pip install '.[browser]'` in a
disposable environment with Chrome or Chromium.

1. `python integration/benchmark.py` compares 30 labeled synthetic cases and
   reports median batch time per comparison. The expected distribution is
   6 matches, 18 mismatches and 6 unknowns. This is a correctness check.
2. `python integration/transfer_benchmark.py` records once on a source design
   and once directly on the target design. Both use the same replay engine with
   fresh databases for the same seven tests. Setup includes recording. Totals
   include setup and browser startup. Both use zero model calls. The fixtures
   have no mail transport and the missing-counter case tests unknown handling.
   Timing depends on hardware. This comparison does not measure human labor
   or generalization to unseen software.
3. `bash integration/run.sh` runs the [three real invoice apps](../integration/README.md).
   The [cross-framework transfer](phases.md) is an additional independent check.

The benchmarks count a match on any reference case requiring review as a wrong
match. An unnecessary block is any non-match on a reference match. Unknowns
are counted even when expected. Wrong results fail the run.
