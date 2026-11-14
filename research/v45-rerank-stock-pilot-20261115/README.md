# Model-selected fictional stock demonstrations

This is a research-only paired TRAIN20 experiment. The selected V45 release is
unchanged. [PROTOCOL.md](PROTOCOL.md) freezes the comparison before inference;
[NATIVE_CODE.json](NATIVE_CODE.json) pins the 17 uploaded code, test and protocol
files. `certified` links to the existing fictional source package, without a
second copy of its 36 artifacts.

Both arms use the fixed model selector and V2 lot-stock source. The comparison
tests adding four certified demonstrations to the original 238-row corpus.
Preselection must retrieve a new vector-output teacher before either arm runs.
The model owner imports original source58; fresh isolated child processes import
source59 for preselection and planning. Credentials are absent from inference;
the separate checkpoint process uploads private recovery archives.

Focused checks pass: 18 preselection/runtime tests and 28 analyzer tests, plus
the final checkpoint-inventory regression test after adding the protocol files
to the declared archive inventory. A separate agent reviewed source isolation,
the preselection gate, arm fairness, raw call replay and the reference fence.
Tests use fictional inputs and injected clients. Native results are separate.

After a terminal archive is independently verified, grade locally with the
unchanged original 100-row reference file. The analyzer filters the 20 IDs in
memory only after all native provenance and trace gates. No reference file is
uploaded to inference, and no public-score claim follows from this small cohort.
