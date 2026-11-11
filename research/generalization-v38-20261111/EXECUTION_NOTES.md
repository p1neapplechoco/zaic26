# V38 pilot execution notes

The user approved the component comparison and asked for a fine-tuning recommendation. No weights were trained or production modules edited.

- New companions select 100 questions by input-only salted hashes, ten per historical holdout business, and schedule 748 paired cases including 24 reviewed paraphrases.
- Focused verification: 27 harness/analysis/schema tests passed; 10 checkpoint tests passed. Optional broad test runs were interrupted and are not reported as passing suites.
- The first launch used runner da7bfcbc and study d6666920. No terminal records were saved. SQL trace date objects were incompatible with its JSON publication. A ThreadPoolExecutor shutdown then waited on queued work. That launch was stopped by verified PID/group identity and excluded from all performance comparisons.
- Regression tests reproduced the date failure, including an actual frozen PlanPipeline/engine/compiler subprocess. The corrected runner normalizes records using stock-compatible date serialization before returning futures, records serialization failures explicitly, and cancels queued work on publication errors.
- The active fresh launch uses runner 7fadc02c, study edc42e23 and 24 workers. Full model weights and six metadata files were byte-verified; server PID/start/argv, weight stat and metadata were rechecked before the fresh launch. Separate runtime receipts supplement the runner's model alias/context checks.
- An independent input-only review found all 24 paraphrases preserve dates, numbers, units, entities, output order and scope. They are embedded in the frozen study. Polite wrappers are reported separately from these authored paraphrases.
- Local checkpoints verify archive/member hashes and exact same-study case identity without parsing references. Scoring requires all 748 cases and terminal stability receipts. Current checkpoint state is WATCH_STATE.json.

These are historical-holdout and synthetic perturbation tests. No available businesses remain untouched. The synthetic schema checks use canonical README descriptions and hand-authored plans without model calls; they do not establish arbitrary natural-language or metadata recovery generalization.
