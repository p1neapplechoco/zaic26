# Postterminal paired94 breakdown

`analyze_pair.py` reads saved artifacts and prints JSON. It never launches a
model, writes into an evaluation directory or reexecutes a source reference.
Use it only after root has downloaded and independently verified the completed
terminal package. Supply hashes from that verified package, not hashes computed
from otherwise untrusted received files.

```bash
PYTHONPATH="$PWD/research/goal096/frozen-v48" \
python -B research/goal096/finetuning/validation_eval/analyze_pair.py PAIRED_RUN \
  --pair-sha256 VERIFIED_PAIRED_REPORT_SHA \
  --base-metrics-sha256 VERIFIED_BASE_METRICS_SHA \
  --adapter-metrics-sha256 VERIFIED_ADAPTER_METRICS_SHA \
  --meta-sha256 af861239ee1ec8fc64d4051275b7bc026220c61f040bffedbb56d68248666bd9
```

The default question and metadata paths are the original frozen assets beside
the script. `--questions-path` and `--meta-path` allow an exact verified copy.
Set `PYTHONPATH` to the verified frozen V48 source root: the reused verifier
imports its journal identity helper and scorer from `src`. The script directory
alone does not provide that package. This preserves CACHE8/SEM36 and avoids
silently choosing the development source when running the CLI.
`PAIRED_RUN` contains `paired-evaluation.json`, `base/` and `adapter/`. Preserve
completed reports; if saving stdout, use a fresh `paired-breakdown.json` path.
This helper is outside the deployed evaluator package and does not require
rebuilding evaluation inputs or changing a running experiment.

Both metrics must establish terminal paired mode, then both inference stamps
must bind their run IDs, count94 and actual canonical/journal hashes before
predictions are parsed. The journals and frozen contexts must cover all94
questions before the existing terminal verifier reads references. The helper
reuses its hash, journal, blinding and score checks, and independently reconciles
paired IDs, shared inputs, actual requests, overall scores, transitions and gain.
The output records hashes of every checked terminal file and both analysis tools.

The report includes all94, DEV88, business validation54, template validation34,
fictional validation6 and each business. Signed-point deltas use the existing
scorer: wrong to correct contributes two points; abstain to correct contributes
one. Partition PA uses that partition's own denominator. The full denominator
keeps the teacher-loss quarantine case.

Telemetry separates canonical records from every historical journal attempt.
`repair`, `cutoff_fresh` and a `length` finish reason are counted independently.
Token fields are summed from attempts once, with missing counts beside known
sums. Reasoning belongs to completion tokens and is not added again. Recorded
client-call attempts omit hidden SDK retries and cannot establish exact billed
cost; asynchronous timing and walltime are not inferred.

Verification used fictional terminal artifacts only: nine missing-helper RED
failures, then an explicit stamp-order RED regression, and **14 passing controls**.
They cover signed changes,54/34/6 partitions, business transitions, missing usage,
historical retries, repair/cutoff distinction, pins, self-consistent context
tampering, incomplete arms, paired blinding and resealed invalid stamps. No live
evaluation result was inspected, and no repository-wide suite was rerun.
