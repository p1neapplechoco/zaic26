# V55 source-only coverage decision

Both native v2 probes completed with actual integer return code0 and all1024 rows: DEV24 plus PUBLIC1000. The local guarded join completed successfully in the fresh v2/joined directory. Worker217311d6 and both extracted output hashes match the actual launch/result receipts. V1 was interrupted with SIGTERM for tracing overhead; its receipts are preserved and do not count as coverage.

**Only two field signatures change, both on DEV24: unit changes unknown→known with argument=base_unit.** Their other fields remain unchanged. The new partial-unit helper supplies exactly those two unit-only proofs. This is an argument obligation, not proof of a complete query, period, measure, grouping or executable plan. Fictional source tests explicitly preserve those boundaries and reject wrong/missing argument roles.

PUBLIC1000 has no changed field signatures. The named Tết comparison helper returns None on all1024 questions; no period, operation or comparison signature changes are observed. Debt proof success remains seven on PUBLIC and zero on DEV, unchanged. No additional debt-alias activation is inferred. Return-line offsets changed as source lines moved; they are not semantic coverage events.

Each version retains its exact protected-input snapshot before and after (668 checked files for V54,673 for V55). Shared input identity is identical. Both perform601 permitted source-index SELECT queries, with zero blocked API attempts, models/answers/scores/references and unselected TRAIN/HOLDOUT question-body decodes. The analyst opened only body-free outputs/receipts, helper code and fictional tests; no question, answer or reference bodies, native/generation/model/evaluator/network calls or production edits occurred.

Decision: there are two concrete DEV unit-intervention targets to test if a later native generation run is desired. This receipt offers no public quality-gain evidence and no new calendar or debt activation. It traces deterministic question_evidence coverage only; it does not evaluate planner choices, rejected generated plans, executable-period behavior or answers. Even unchanged contracts do not prove the full pipeline is a behavioral no-op. V56's later cold-prepared/tie changes require their own receipts and evaluation.

| Dataset | Paired rows | Changed unit signatures | Known units V54→V55 |
|---|---:|---:|---:|
| DEV24 | 24 | 2 | 0→2 |
| PUBLIC1000 | 1000 | 0 | 30→30 |

Full contract hash differences: DEV24=2, PUBLIC1000=0. This is reported separately from the field-signature join.
