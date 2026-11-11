# V46: frozen R1 corpus-only full-public candidate

V46 is an **unmeasured, unpromoted experiment** against verified V45 (public PA 0.931). It changes only the frozen runtime's `src/plan/examples.jsonl`: the exact 67,754-byte, 238-row V45 file remains its prefix, followed by 18 certified fictional training examples (6,850 added bytes; 256 rows and 74,604 bytes total). Main production source and its 238-row example file remain unchanged. No model, network, GPU, remote preparation, or public inference was run during this freeze.

The runtime is `research/goal096/frozen-v46`; evaluation helpers and provenance are under `research/v46-goal`. The intended remote runtime is `/marimo/zaic26-v46`. Root owns receiving context preparation, synthetic validation, preflight, inference, and independent scoring.

## Controlled treatment and provenance

- Base: the verified V45 archive `research/v45-goal/v45-source-1313961b8c12.tar.gz`, SHA256 `0fb6c08be765a5be060af95b05a742a348c399390553687e1b8dcb0fc9f26447`; V45 source freeze `1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d`. Its 216 payload hashes were checked against both archive bytes and `frozen-v45` before derivation. Production source lineage is commit `9378f4b665d08e85cd83dd8e43ac4162f6b7fee3`; repository HEAD at request was `dd6e68bd74e63cf64f111bf5b71efee815a0657a`.
- R1 is copied byte-for-byte from `research/goal096/teaching/examples.combined.jsonl`, SHA256 `a55ffa31883561d30e835f3fad5c3d7671a8354f85d7022dfc66b7e9b443e856`. Its authoritative manifest hash and every teacher export pin are recorded in `DERIVATION.json` and checked in `retrieval-audit.json`.
- The original base SHA256 is `5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3`. The teaching manifest's entire 58-file source map equals V45 production source. Each added plan was checked against its own certified source profile, declared recorded measures/fields/capabilities/profile flags, bound source identities, and physical source-file hashes. Certification was inspected, not rerun.
- Training sources are `fictional_phone_train` (7 rows), `synth_repair_train` (5), and `synth_dispensary_train` (6). The policy is the supplied public rulebook, SHA256 `959ebb63b709fad68f7e8a339cde955c96b6e9af2e48141db3ad5a2429510e10`; this does not claim shared TRAIN policy coverage.
- All six synthetic validation rows and their three validation businesses are excluded. Original base businesses exactly match the existing DEV20 split; public and holdout business IDs are disjoint from the corpus. Added question text has zero exact overlap with public input questions, and corpus question identities have zero overlap with public or synthetic validation inputs. Public input text was read only for these exclusion checks. This preparation parsed no target answer/reference file.
- Inference rows have exactly `business_id`, `question`, `as_of_date`, and `plan`. Answer, gold, correct, prediction, expected-answer, and SQL-result fields are absent. Rich teacher profiles, certificates, source rows, and numeric answer values are not inference inputs.

This is the authorized quick corpus comparison: all 238 original rows are retained. It is not the later filtered formal DEV pilot. The four historical unanswerable rows remain byte-preserved at zero-based row indices 38, 39, 115, and 234, and the unchanged retriever excludes them.

## Runtime and helper controls

All 57 other production files, all tests, scripts, metric, evaluator, and dependencies are byte-identical to V45. `DERIVATION.json` contains the complete example-file patch and exact helper patches. Reversing V46 identifiers and the two recomputed SHA pins recovers every V45 helper byte exactly.

| File | Exact change |
| --- | --- |
| `src/plan/examples.jsonl` | Append the 18 certified synthetic training rows; preserve original bytes as prefix. |
| `full_public.py` | Version identifier and research/work/output paths V45/v45 → V46/v46. |
| `runner_readiness.py` | Version label in the docstring only. |
| `prepare_candidate.py` | Version labels and research/work paths only. |
| `independent_public_score.py` | Version labels/paths, `SOURCE` to `frozen-v46`, `REMOTE_ROOT` to `/marimo/zaic26-v46`, and new runner/readiness SHA pins. |
| `candidate-config.json` | No byte change. |
| `DERIVATION.json` | New explicit V45→V46 patches, source/R1 provenance, exclusions, and unchanged-controls record. |

CACHE8, SEM36, and DATA_VERSION `8:36` stay unchanged. The model is `gemma-43c9d014b231-43c9d014b231`, root `google/gemma-4-12B-it`; model and tokenizer revision remain `43c9d014b231474fa7212dbb48a762566c2b255d`. Configuration SHA256 is `29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8`: three samples, temperature 0.6, thinking enabled, 4,096 max tokens, two repairs, lexical retrieval with two examples, and the existing intent/source-fact/structured-output/extended-tool settings.

The full-public helper keeps the V45 gates: exactly all 1,000 unique questions over all 14 businesses, isolated source import, no `answers.jsonl` in runtime public inputs, prepared fingerprint validation, frozen before/after snapshots, manifest and question hashes, stable per-question/sample seeds, infrastructure retries with unchanged-manifest resume, and reference-blind solving. The first reference-content parse and scoring occur only after all 1,000 records are terminal with no infrastructure failures. V46 requires a fresh output directory and first manifest; it must not import V45 predictions or records. The independently reviewed terminal pins and independent scorer completion/source/model/config/reference checks are unchanged.

## Actual retrieval compatibility and limit

The actual frozen `ExamplePool` loads all 256 four-key rows without adapter code. Under the existing extended configuration, **all 18 added plans pass schema/surface checks, meet their own certified source requirements, remain retrievable, and occur in the top two for their own wording under an external fictional receiving business**. Repeated selection is deterministic; same-business exclusion holds. These are offline compatibility checks, not accuracy measurements.

Retrieval masks accents, digit runs and supported entities, then uses lexical token-set Jaccard similarity. It excludes the receiving business, disallowed businesses if configured, nonanswer plan leaves, disabled measures, and schema/surface-incompatible plans. Ties retain the existing question-string/row-index ordering. Lexical policy adds no intent-tag bonus. Pipeline measure and field sets remain rulebook/surface controlled; they are not a general intersection with recorded facts.

**The unchanged retriever does not consult rich teacher requirements or comprehensively filter by receiving source capabilities.** A diagnostic over the three fictional source profiles makes this concrete:

| Fictional receiving profile | Synthetic rows eligible under existing runtime checks | Eligible rows missing some authored source requirements |
| --- | ---: | ---: |
| Phone | 18 | 9 |
| Repair | 18 | 12 |
| Dispensary | 18 | 12 |

The row-level missing requirements and exact retrieval audits are in `research/v46-goal/retrieval-audit.json`. No capability filter, reranking, increased example count, or profile repair was added. Public SEM36 receiving profiles were not available in the local candidate tree and were not claimed checked; stale local public profiles were excluded from this proof. Root's current preparation/preflight and benchmark must establish actual receiving behavior.

## Frozen artifacts and hashes

The self-excluded source-freeze has the same V45 shape after helper-path versioning: 216 payloads = 58 production + 124 tests + 25 scripts + 6 research payloads + 3 root files. The archive has exactly those payloads plus source-freeze, for **217 unique safe regular-file members**, with no links, absolute/parent-traversal paths, target datasets, submissions, outputs, or local caches. Frozen tree and archive contents were independently rehashed after construction.

| Artifact | SHA256 |
| --- | --- |
| `research/v46-goal/source-freeze.json` | `aeb372a1a05e495f09e80814bb8b51331625a42d852a7d8aabf6ef87d0c58e5e` |
| `research/v46-goal/v46-source-aeb372a1a05e.tar.gz` (650,773 bytes) | `5e8452a8e34142c7d56bf7265c5c87728cb9d9e10e24015eb232f550308ca0e5` |
| `DERIVATION.json` | `be699030af17ff5fbb5373d4b1a7806876dd57851701e4dbf101acfdeaeb473e` |
| `candidate-config.json` | `29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8` |
| `full_public.py` | `dfc9b0c08dfcd65ca8524b584ba4fe4ab9c7e2e0e2630a6f0097015161fab65e` |
| `runner_readiness.py` | `02ef380dbc22de8389395a7ce40cd750633a423367f3b832a5d870cb832711e3` |
| `prepare_candidate.py` | `f2f02b2bc2aff49a7908de00655051670309410f401f8f15a21d11937b9aaf34` |
| `independent_public_score.py` | `8ae270307b6ed497d77eede8b3a8bef8046e488434540eb979413d4d3582baae` |
| Unchanged `scripts/score_public.py` | `dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3` |
| Unchanged `src/evaluator.py` | `957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77` |
| `retrieval-audit.json` | `403118b9c2fad251823247a84ac99a4c423736d39dabe06c6c651ef49dcb64d1` |
| `VERIFICATION.json` | `6bffaf387505b385988051745498a4b538fd9be048ee2277597867ee350632f1` |

`SOURCE_BUNDLE.json` pins archive bytes/counts, source-freeze, R1 and configuration. Every individual payload hash is in source-freeze. Audit receipts and this design report stay outside the 216-payload runtime shape.

## Verification and explicit historical test failures

Fresh offline verification checked all 216 payloads, all 217 archive members, exact main-production preservation, exact helper derivations, compilation of four helpers, all 18 added plans' extended schema/surface/source requirements, physical fictional source files, deterministic retrieval, same-business/nonanswer exclusion, and validation/public/holdout disjointness. `research/goal096/teaching/test_exports.py` passed **1 test**.

Running the unchanged frozen `tests/test_plan_prompt.py` produced **25 passed, 2 failed**:

1. `test_examples_file_is_mvp_only` hardcodes the historical MVP measure allowlist and rejects `customer_pays`. R1 intentionally demonstrates extended measures; all 18 additions pass the actual `extended_tools=true` configuration. The historical assertion was not edited or treated as a passing test.
2. `test_blind_extractor_uses_same_compact_capability_metadata` requires `frozen-v46/data/train/rulebook.md`, which is absent from the code-only archive. No data was added to the freeze to satisfy this fixture.

Exact commands and outcomes are retained in `research/v46-goal/VERIFICATION.json`. There was no broad full-suite rerun, synthetic model validation, public preparation/preflight, or full-public inference. V46 has no measured accuracy yet.
