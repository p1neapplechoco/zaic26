# V51 source validation and actual protocol failure

V51 passed its source test suite but failed as a usable MODEL-intent experiment. The actual frozen DEV88 pilot scored87 correct,1wrong,0abstain (PA0.977273), matching historical V45 with zero signed-point gain. All88 extraction calls failed JSON parsing and fell back to deterministic evidence; zero questions received model advice. V51 remains unselected and receives no full-public promotion. Selected public V45 remains0.931; the public0.96 goal is unmet.

## Source and test evidence

V51 is exact V45 source1313 with three reviewed production changes: optional model-intent protocol handling, its shared advisory helper, and numeric hour-key validation. Freeze0c085/config2878 retain CACHE8/SEM36 and the original R0-238. All222 frozen payload files and the exact59-file source inventory were verified unchanged after testing.

The complete isolated capsule suite passed3787 tests, skipped13 and deselected1 in837.37s. The13 skips require optional official TRAIN/public fixture paths, which are absent from the QA-clean capsule; their exact reasons are preserved in V51_SOURCE_VERIFICATION.json. This is not a zero-skip result. The suite includes65 added controls (42MODEL protocol and23hour-key tests). A separate65-test run recovered the previously missing notebook/historical-source test fixtures without changing any frozen candidate bytes or weakening guards.

## Measured pilot outcome and bounds

All88 questions reached verified terminal records before scoring with unchanged evaluator957c99 and official TRAIN reference0b5f. Baseline and candidate each scored87/1/0. This uses a historical baseline with different timing/batching;171 of175 shared initial whole-request controls were identical. It does not establish a causal quality gain or a successful semantic-advice intervention.

Every extraction logged `PlanError: invalid JSON: Expecting value: line 1 column 1 (char 0)`. Character0 is the parser error offset, not a measured zero-length response. The calls recorded22600 completion tokens in aggregate and zero extraction cutoffs. Their raw reply bodies were not retained in the original pilot, so the precise response shape of each of the88 failures is unavailable.

One additional postterminal probe reproduced the exact request-message hash for one pilot question. Its response was a fenced flat object with top-level measure/operation/output/period/unit; it lacked the required fields envelope and question-evidence entries. That single observed reply demonstrates an output-protocol mismatch for that replay. It cannot establish that all88 replies had the same format.

Removing fences alone would still leave the observed flat object without the required envelope or evidence. No quotes or semantic evidence were fabricated, and no parser-only salvage was promoted. The source tests established fallback and authority boundaries; scripted tests did not establish the real model's ability to follow this extraction protocol.

## Preservation and next experiment

The terminal archive1d96 preserves the full inference journal, canonical records, native preflight/runtime/source identities and terminal pins. The negative-result bundle keeps the full evaluation, compact single-reply probe, source/config pins, test evidence and prior private-HF source receipt. Expanded journals, raw databases, official gold, credentials and dynamic STATE files are excluded.

V52 is a separate protocol candidate under review. Its schema/envelope changes must be validated against the actual serving grammar and model before another advice-quality claim. V51 source and published stages remain unchanged. No new training, public-label fitting, default model enablement or public-score claim follows from this diagnostic.

The failed-protocol essentials are [uploaded privately and download-verified](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/a91f4fad706d24aa0e9159b84d5326266a64f9ce/experiments/goal096/2026-11-11/failed-v51-intent-protocol-f5a058b562db): 25 files, 1,005,716 bytes. The receipt is [HF_V51_FAILED_PROTOCOL_UPLOAD_RECEIPT.json](HF_V51_FAILED_PROTOCOL_UPLOAD_RECEIPT.json).
