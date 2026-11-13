V66 adds optional, bounded inspection of declared text and CSV sources during failed plan repairs. It is off by default, leaves the model weights unchanged, and does not change the grader, aliases or example corpus. Source commit: `b10c0837dd5fbe55ea13ef131de138d7e4d83344` on `work/goal096-declared-source-inspection`.

The exact source passed the native suite: **4,462 passed, 13 original skips, 1 original deselection**. Both the pytest child and its controller exited zero. All 308 payload files and 14 test fixtures remained unchanged. Source freeze: `c578eb6fd117d9b4d0804e09b064df4c359a47e23e78386a3e7ad809a00663b0`.

Fresh source preparation completed for all 14 PUBLIC and 30 TRAIN businesses, producing 56 and 120 artifacts. Actual children and controller exited zero. Preparation made no model calls, decoded no question payloads and opened no references; no previous cache was adopted. CACHE 8 and semantic version 38 are retained.

The preregistered DEV pilot selects eight questions per original DEV business, 160 total, by the frozen hash rule. All three native source-only preflights passed with unchanged protected inputs and zero generation calls. The three arms share the exact source, cohort, model, seeds and serving process: repair context alone; repair context plus source inspection; and repair context with thinking disabled. The driver passed 36 fictional controls and independent review. Binding: `2e9bd94c93846df8d1490a3aef3faba56e6e2ccfb67347bc29ee2236d4478104`.

Inference started at 2026-11-13 17:26:46 UTC after independent binding and service reviews passed. The notebook owns controller PID 44334 (birth 2890268); its first child is 44335 (birth 2890274). No quality score is available yet. All three complete 160-row terminals, actual child exits and durable artifacts are required before unchanged TRAIN grading. This business-balanced DEV pilot is not a full TRAIN metric and cannot automatically select a submission. Source inspection cannot repair most initially accepted wrong plans and currently excludes spreadsheet contents. Its quality benefit is unmeasured.

**Selected baseline remains V45: PUBLIC PA 0.931; last selected full TRAIN PA 0.954.** V64 completed PUBLIC1000 at 0.928 (945 correct, 17 wrong, 38 abstained) and remains unselected. The goal of 0.96+ is still unmet.

Native full/preparation/preflight essentials are privately checkpointed at Hugging Face revision `ec4f4e9b9ecef6817eb865ecd96ee9ddfb1137e7`; all 11 files were independently downloaded and hash-verified.
