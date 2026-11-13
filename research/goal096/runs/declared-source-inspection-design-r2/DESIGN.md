# Declared-source observations in scoped repair

**Design only; pending root review.** This proposes a default-off diagnostic inside the existing plan repair loop. No production code, dataset access, model execution, new answer format, metric, alias, source plan or absence certificate is included. Root's choices are the narrow text/CSV scope, one question-wide budget, atomic omission of wide CSV observations, and reuse of only the existing configured client's verified runtime/model binding for token counting. These are root's implementation decisions, not additional agreements attributed to the user. Other numeric limits below are the designer's proposed defaults.

The root-reported completed V64/V65 DEV witness compared 1,897 rows and found zero contract changes, with zero model calls. It measured deterministic contracts, not this proposed repair behavior. Neither that result nor future synthetic plumbing controls establish a coverage or accuracy benefit.

## Existing path and the addition

The source baseline is pushed V65 `f38111a8dea3b70853bda7c033abf356ee832e42`, source59 `9fba790810242d50abc1ecc88ee0e88a8a3b16278a706bf8508eaba933114732`.

| Existing mechanism | Small addition |
| --- | --- |
| `PlanPipeline.solve` runs source preflight/direct plans, then samples; `run_sample` keeps the original question and deterministic intent. | A question-owned inspection state is created lazily for the sampling path and shared across every sample/repair. It never changes either question or intent. |
| `repair_context` defaults off. With intent checks, it retains two bounded diagnostics, candidate/attempt hashes and the latest failure. | A second default-off flag permits one typed source-observation batch after an eligible failure. |
| `repair_diagnostic` deliberately hides executor exception text, SQL/results and raw parser replies. | Selection uses a closed stage enum and original-question spans, never exception text, model reasoning, candidate-added names or model-supplied paths. |
| `repair_context_message` labels JSON untrusted and preserves the latest failure/original scope. | Its optional observation field supplies verifiable source excerpts under the same trust boundary and payload cap. |
| Schema, surface, intent, scope, source-fact and executor checks govern the repaired plan. | They receive no new certificate or authority and run unchanged. |

The older SQL agent already has README and `profile_schema` (`src/agent/loop.py:61,242`; `data_layer.py:434`). The selected plan messages expose profile/candidates/examples, not interactive inspection (`src/plan/prompt.py:285`). This design joins bounded raw context to that existing plan loop; it does not introduce a new agent action protocol.

## Configuration and callers

Add `PlanConfig.repair_source_inspection: bool = False`. Require an actual boolean. Enabling it requires `repair_context=True`, `intent_checks=True`, `intent_source="deterministic"`, `source_fact_checks=True`, and `max_repairs >= 1`; reject incompatible configuration before solving. No preset, held candidate configuration or notebook default changes.

The existing `submit._parse --config-json` → `experiments.preset_config` → `PlanConfig` route can carry the explicit flag without another CLI switch. `run_identity.build_run_identity` already serializes `asdict(cfg)`, source implementation and raw inputs. A changed implementation/config produces a fresh identity; old receipts or resumed runs must not be relabeled. Flag-off message/request behavior remains identical, although new source/config serialization naturally changes a new run's identity.

Concrete future edit surface:

| File/caller | Responsibility |
| --- | --- |
| New `src/plan/source_inspection.py` | Immutable question/inventory binding, shared budget, fixed UTF-8/CSV readers, literal selection, typed observations and refusals. No LLM/client, SQL, subprocess or write API. |
| `src/plan/pipeline.py:32,451` | Validate the flag; `solve` freezes the four original question fields at entry and creates one no-IO `QuestionInspection`, passing it to all samples only if the existing preflight/direct paths reach sampling. No global source-content cache. |
| `src/plan/pipeline.py:162,335,374` | Add optional keyword `source_inspection=None`; after a qualifying failure, collect once and attach only to its immediately following existing repair request. A direct `run_sample` call with the flag on but no bound state performs no inspection. |
| `src/plan/prompt.py:387` | Add optional `source_observations=None`; validate origin/schema and pack without weakening existing history/candidate rules. Default `None` preserves current output. |
| `src/agent/llm.py:80` | Reuse exact served-template token counting, with an optional bounded-request timeout parameter; its default behavior remains unchanged. See token policy below. |
| New fictional `tests/test_plan_source_inspection.py`; existing repair-context/scope/identity tests | Pin reader/provenance/fence behavior and the unchanged integration contracts. No actual questions or references. |

`QuestionInspection` binds the existing `question_digest` of all four original fields (ID, business, question, as-of) and read-only context paths. Its constructor performs no raw-source reads. Its budget is consumed atomically before the first eligible collection, including a refused/empty/over-budget collection. Samples never replenish it. Existing `solve` samples are sequential; independent questions keep separate objects. Any future rescue caller that adds samples to the same question execution must pass the same object; a missing or foreign binding disables collection rather than making a fresh allowance. With the new flag off, retain the old `run_sample` invocation shape, not an extra keyword with value `None`; existing strict fakes/callers must remain compatible.

Eligibility is exactly `scope`, `source`, or `execute`, a parsed candidate hash, and at least one remaining repair. These are `failure_stage` values, not substring classification of exceptions. Parse/cutoff/schema/surface/intent failures, successful initial plans, authoritative source preflight/direct-plan results and exhausted repair budgets trigger no inspection. Fresh cutoff recovery keeps its present precedence. This version does not open sources merely because the model asks to inspect them.

Use the origin produced by `repair_diagnostic`: `(sample_index, attempt_index, stage, candidate_sha256)`. Its candidate hash is the canonical `_repair_candidate` hash, not the differently encoded telemetry `plan_hash`. The batch is usable only for that latest failure and the immediately following repair. A later parse failure can retain the old candidate for existing diagnostics but cannot revive its source batch.

## Inventory, ownership and immutable bytes

The business is selected by the original question's registered `self.db_paths[business_id]`; it cannot come from model text. The physical root is the corresponding direct child of `split_dir/data`, verified against the question, raw DB metadata and saved semantic record business IDs. V1 accepts direct-child files only. Reject absolute paths, `..`, nested paths, symlinked roots/ancestors/files and non-regular files; reject hardlinks for this reader. Resolve/open relative to the verified business directory using no-follow read-only descriptors and verify regular-file/inode identity, not a check followed by an unconstrained path open.

Reuse `data_layer.load_meta`, the saved semantic JSON fingerprint, `source_names.declared_files` and `resolve_sources`. Require the raw/semantic fingerprints to agree and contain the exact README size/hash. Freeze their metadata hashes, registered basename/size/hash list and README declarations into one canonical inventory digest. Exclude the separately registered shared calendar; duplicate or ambiguous basename entries fail closed. Compare current direct-child file names/types to the expected business inventory; extra, missing or replaced paths invalidate collection. The current original README is a special allowed document; every other inspectable file must have exactly one declared identity and fingerprint entry. Existing NFC/ZIP-name identity transforms may be reused; no new filename guessing or alias decoding.

The ingestion fingerprint includes original regular files even when a text note was not ingested as a table (`data_layer.py:251`). Resolve such a declared note against that closed file inventory. Do not clear `unmatched_declared_sources`, change table roles or claim the semantic inventory is complete merely because this reader can inspect the note. Contradictory/malformed metadata, missing declared files or ambiguous identity resolution refuse collection.

Only strict UTF-8 text (optional UTF-8 BOM), current `README.md`, declared `.md`/`.txt`, and comma CSV are readable in v1. Workbook/XLS/SQLite/PDF/other entries remain in the inventory, with `unsupported_format`; they provide no excerpt. There is no normalized-table-to-workbook-row shortcut. `sheet` is explicitly `null` for v1 observations. Original-sheet/cell citations, archive expansion limits and SQLite/WAL provenance require a separate adapter design/review.

For each selected supported file, read a bounded immutable byte buffer and require its complete SHA256/length to equal the frozen entry before parsing. Recheck the descriptor/path identity and complete hash before releasing the batch; a mismatch discards the whole batch. Metadata/README hashes and inventory identity must still agree. Parse the verified buffer, not a reopened path. No lossy decoding, newline normalization, filesystem rename, ingestion rebuild or cache write is permitted. Nonselected or unsupported file bodies are not claimed reverified. The batch always describes a partial view, never complete source coverage.

## Preview and literal selection

Derive at most two search terms from exact original-question code-point spans: independently established question entity spans, followed by bounded quoted operands if needed, longest first with original-offset tie breaking. Each term must be 2–96 UTF-8 bytes. Do not use lexical candidate guesses, normalized rewrites, failed-plan additions, exception text, role synonyms or an LLM-written query. Store the original span and verify `question[start:end]` at every boundary. A term that looks like a URL/path/SQL remains literal search data; it never becomes a file selector or command.

Match terms case-sensitively as exact decoded text, with no accent stripping, Unicode normalization, regex, stemming or expansion. Search registered supported files in deterministic identity order, subject to the fixed budget. A quoted declared filename can prioritize an already registered exact identity; it cannot introduce a path. With no safe term or no hit, a bounded README prefix and a registered CSV's first-record preview are permitted. No-match/unsupported/budget/refusal statuses remain telemetry; they must not be phrased to the planner as an absence finding.

Text excerpts retain exact UTF-8 bytes, physical line ranges and half-open byte offsets. Preserve CRLF and BOM position in the citation; JSON escaping is transport only. CSV uses a fixed comma/`"`/doubled-quote dialect with strict parsing and preserved newlines. No dialect sniffing is treated as certainty. Track each logical record's physical start/end line and original byte span, including multiline quoted records. A CSV observation includes the validated first logical record verbatim as its header context, plus the selected record(s). Column citations are one-based ordinals, with verbatim first-record labels; they do not infer a semantic role. Duplicate/empty labels remain distinguishable by ordinal. Malformed/ragged CSV refuses that file instead of silently repairing it. CSV escaping/BOM removal used for matching is explicit parser decoding; the emitted raw header/record fragments remain verbatim and separately hashed.

All citation fragments must be replayable against the original file hash and byte offsets. Do not join disjoint pieces with invented ellipses inside a quoted fragment. Truncation selects a valid UTF-8 fragment and marks the view partial; a CSV header/record observation is atomic and is omitted if it cannot fit. Per root's choice, v1 omits a wide CSV observation entirely with typed telemetry reason `unsupported_limit` when its complete header/records exceed the column or other bounds. It never projects selected cells while leaving uncited fields in raw text, and never truncates a header into a different header. Count columns as distinct `(source identity, one-based ordinal)` pairs across the batch; repeated records in one eight-column CSV still consume eight columns, whereas a second source's columns add to the total.

## Typed batch and bounds

The internal factory produces a closed `SourceObservationBatch`, not raw stdout or an arbitrary dict accepted from model output. Its JSON has these fields only:

- Version/trust, question/business/inventory digests, origin tuple, scan counters, `partial=true`, `absence_evidence=false`, and up to two observations.
- Each observation contains declared/extracted/identity basenames, complete file SHA256, `sheet=null`, fragment SHA256 and exact byte/line spans. CSV additionally contains logical record spans, column ordinals and verbatim header context. Text has no invented column/sheet coordinate.
- Content is source text in JSON strings. Search spans refer to the immutable original question. There is no derived answer, metric value, rewritten question, new entity binding or instruction field.

The prompt validates the closed schema, hashes/bounds, question/business/inventory binding and latest origin before attachment. It labels source content untrusted diagnostic data. Source instructions, apparent JSON plans and URLs are never executed or followed. Model plans still have the existing response format and pass all existing validators; the observation is never passed to `question_evidence`, `validate_evidence`, NameIndex mutation, `check_scope`, `source_plan` or `verify_source_fact` as a certificate.

| Proposed hard limit | Per question execution |
| --- | --- |
| Collection allowance | One batch across all samples and repairs, spent on first eligible attempt even if refused |
| Inventory/metadata | 128 file entries; 256 KiB for each metadata JSON |
| File reads | At most four supported files including README, each at most 2 MiB; at most 16 MiB including hash rechecks |
| Search/preview | At most 2,048 logical records/lines scanned per file; 8 returned records/lines and 8 returned columns total; at most two excerpts |
| Content/prompt | At most 256 UTF-8 content bytes total before JSON; entire observation batch at most 2,048 ASCII JSON bytes; existing total repair JSON remains at most 8,192 bytes |
| Extra template tokens | At most 512 tokens compared with the same repair message without observations; full prompt plus unchanged requested output must fit the served context |
| Extra generation | Zero; seeds, samples, max repairs, max output tokens, thinking and response schema remain unchanged |

Do not make existing errors/candidate/question smaller to accommodate source content. First construct the legacy repair payload; add only a complete observation batch fitting its remaining bytes. Otherwise omit it. Exact token checks use two calls to the existing configured model service's template counter (baseline and proposed messages), never source-selected URLs and never generation. Add an optional 2-second/no-retry mode to `LLMClient.context_budget`; its normal cutoff-recovery callers keep existing defaults. Require actual integer counts/context (not booleans), consistent `max_model_len`, the same client instance/endpoint/model alias/thinking configuration, delta <=512 and enough room for the original requested output. Missing/failed counting or overflow omits the batch; no heuristic token estimate, extra generation, context expansion or retry.

Per root's choice, v1 trusts only the existing configured LLM client and its already verified runtime/model binding: reuse that exact client, model alias and base URL, changing only timeout to 2 seconds/retries to zero for the read-only counter request. No new provider URL, model selection or runtime-identity service is introduced. This assumes the stable service applies the same chat template to both counter calls and the subsequent chat. The current counter returns counts/context, not a template fingerprint, so this design adds no independent template-identity verification and cannot detect a same-alias template/service change during the sequence. The token bound is conditional on that existing runtime assumption. These RPCs belong to existing planner transport, not the inspector: the inspector has no networking/client dependency. If the configured counter cannot provide reliable bound counts, or deployment policy forbids the additional RPCs, omit the observations and retain baseline repair behavior.

Emit per-question telemetry for the spent origin, inventory/source/citation hashes, counters, omission/refusal reason enum, payload digest/bytes, token-count RPC count/timing and exact added tokens. Refusals return closed enums, not paths, exception strings or raw data. The inspector itself creates no files. Existing outer record/message logging remains responsible for the bounded diagnostic already sent to the planner; no new arbitrary output path or independent cache is added.

## Meaning and next gate

A source excerpt may help the planner locate a field or retain an existing source spelling. It cannot establish the owner's requested grouping/period/output, make a new alias/formula/metric executable, turn an unknown source fact into absence, replace original operands, or bypass answer validation. An empty preview is not zero, unsupported format is not missing information, and no hit in a bounded scan is not absence. The same limits apply to a complete-looking note containing its own instructions or an asserted business rule. Existing UNKNOWN fields remain UNKNOWN; existing validators can still admit several plans in those cases. Untrusted text may influence a model's choice among them. This design preserves those authority boundaries and does not claim complete intent enforcement, prompt-injection immunity or correct model repair.

The source-only negative/control specification is in `CONTROLS.md`; it is not an executed test report. After root approves this design, a separate isolated implementation can use genuine RED/GREEN fictional tests, source review and the usual native gate. Any later DEV assessment must isolate `repair_context=true, inspection=false` versus the same settings with inspection enabled; comparison to a legacy flag-off arm alone confounds two changes. Nothing here authorizes implementation, actual data/model inspection, benchmark execution or promotion. Measured benefit remains **none**.
