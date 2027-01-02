# Transfer lab • reversible deletion only

Install with `python -m pip install ".[learning]"` on Linux x86-64 with AVX2. From [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) place tokenizer.json and onnx/model_quint8_avx2.onnx side by side in a folder. Run `python lab.py /path/to/folder proposal.json` with a new output path.

The local model ranks schema names using similarity. Literal matches take priority. The search tries major units and cents and alternative columns. On the synthetic bills fixture, the first interpretation inflated the expected amount by 100. The second matched and passed delete and restore. This fixture has no mail transport and uses a constant zero test counter.

- Pass reviewed OpenAdapt Flow 4.4 steps with action and intent to learn(), together with before and after records and a measured mail count. Only clicks, waits and scrolls are accepted. No screenshot analysis, recording or click replay occurs. Intent text can contain personal data. Inspect it before sharing.
- The only supported contract is a retained draft with unchanged items. The developer supplies trial and restore callbacks, known field values, a dedicated mail counter and reviewed ignored names. Never give a model authority to execute code.
- adapt() copies a small trusted SQLite fixture per attempt. A copy isolates database writes only. Callbacks can still access files or networks. Use a separate disposable offline runtime. We do not run untrusted code.
- The first matching calibration is a candidate for human review. Duplicate values can hide mapping errors. A mismatch during execution stops the trial. Mapping repair cannot fix business logic. Generated profiles never authorize live actions.
- This does not demonstrate generalization to an unseen production application. A blind evaluation needs an independently selected app and multiple held-out records.

## Run the optional cross-app trial

With the [integration prerequisites](../integration/README.md) and the model folder above, run

```sh
EFFECTPORT_MODEL=/absolute/path/to/model bash integration/run.sh
```

The integration trial reads actual before and after values from Invoice Machine and uses a manually labelled click intent. It measures the dedicated sink, proposes a profile from Inkvoice schema names and checks the result against a calibration record from the existing Inkvoice adapter. The calibration record and an explicit ignore list are provided to the verifier. Inkvoice test actions are still hand-written. The experiment runs delete and restore on a copy, then reports unknown because Inkvoice mail is unobserved and saves no candidate. The temporary copy and output are removed at exit.

On the pinned apps the revised ranker matched database fields on proposal one. The implementation was developed using these apps, so treat this as a regression test. Ordinary CI runs the three applications and deterministic ranker tests without downloading model weights.

## Column search and second model

For each distinct column, the search tracks the best partial assignments for
every subset of the five required fields. This prevents two fields from claiming
one column and keeps lower-ranked columns available. The default trial budget
is twelve proposals, including money-unit alternatives. Table selection still
uses the top-ranked header and item tables.

The same lab command also works with the tokenizer and quantized AVX2 ONNX
file from [paraphrase-MiniLM-L3-v2](https://huggingface.co/sentence-transformers/paraphrase-MiniLM-L3-v2/tree/4ca70771034acceecb2e72475f72050fcdde4ddc).
Use separate model directories and new output files. In a local run the L6
model took two proposals and L3 took four. Both verified the same cents mapping.
