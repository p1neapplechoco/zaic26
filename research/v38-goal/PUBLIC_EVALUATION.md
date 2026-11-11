# V38 public evaluation

V38 reached **0.900 PA** on a fresh run of all **1,000 public questions**, with **925 correct**, **25 wrong**, and **50 abstentions**. Independent local scoring reproduced the Molab result against the user-provided maximum-scoring reference. Every submitted row matches the final canonical journal. All inputs retained their frozen hashes, and the run recorded zero infrastructure failures. [Submission](../../submissions/pipeline_v38_d3b143c5/submission.jsonl) · [Verification](../../submissions/pipeline_v38_d3b143c5/verification.json)

| Candidate | Correct | Wrong | Abstained | PA |
| --- | ---: | ---: | ---: | ---: |
| V14 | 873 | 56 | 71 | 0.817 |
| V26 | 911 | 36 | 53 | 0.875 |
| V34 | 922 | 31 | 47 | 0.891 |
| V38 | 925 | 25 | 50 | **0.900** |

V38 gained **nine net points** over V34. Five wrong answers and 11 abstentions became correct, and six wrong answers became abstentions. Three correct answers became wrong, ten became abstentions, and two abstentions became wrong. These transitions compare complete runs and include sampling variation. [Post-terminal diagnostic](full-public-v38/POST_TERMINAL_DIAGNOSTIC.json)

The source-checked device cohort gained three points, the five dated-debtor targets gained five, and the counter-sales cohort gained one. A previously wrong debtor-count control also became correct. Other observed controls retained their scores. The production changes bind sold devices to their reconciled source population, enforce distinct-customer debt counts at the requested cutoff, and bind positive counter-sales shares to a recorded channel.

The remaining 75 misses contain 16 cases with a correct final sample that selection left unused, 24 with answered samples that missed the reference, 31 with recorded rejection evidence, and four with no answered sample. The diagnostic records each saved plan and rejection. Retrospective sample scores were used to inspect failures after the submitted output was fixed.

The run used **2,295 generation calls**, **99 cutoffs**, and **2,174,157 completion tokens**, including 2,058,656 reasoning tokens. Inference took **3,586.332 seconds**. Twenty verified backups and the terminal transfer are saved locally. [Metrics](full-public-v38/metrics.json) · [Backup verification](checkpoints/public-supervision/SUPERVISION_COMPLETE.json)

The fixed TRAIN development slice scored **0.78125 PA**, with 26 correct answers, one wrong answer, and five abstentions across 32 questions. Full TRAIN and the reserved business holdout remain unevaluated. Model weights were unchanged. V43 remains a prepared experimental candidate with source-replay evidence and no fresh inference score. [TRAIN log](TRAIN_EVALUATION.md) · [Verified source package](SOURCE_PACKAGE.json)

The source package metadata records its build-time state. The later final suite receipt confirms
**3,358 passing tests**, one slow test deselected, and unchanged source hashes before and after.
[Final test receipt](FULL_SUITE_VERIFICATION.json) · [Frozen configuration](candidate-config.json)

This score uses the repository evaluator and the user-provided reference. Official accepted alias sets are unavailable. No leaderboard submission was made.
