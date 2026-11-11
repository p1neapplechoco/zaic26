# Native planner export review

The native export is suitable as the pinned input to a controlled base-versus-
adapter experiment. It is an explicit native re-export, not a declaration of
complete CPU/native parity. This saved-artifact review made no model, GPU,
network, notebook, production or test changes.

The count needs correction: **232 of 247 replay records are exact; 15 differ**.
`summary.json.comparison_counts` counts failed comparisons whose names end in
`_exact` (`worker.py:339`). Its value 15 means mismatches, not exact matches.
The underlying per-row booleans and dataset controls are consistent.

| Population | Exact context/tokens | Candidate order only | Candidate membership changed |
| --- | ---: | ---: | ---: |
| All 247 replay records | 232 | 6 | 9 |
| 153 actual training rows | 142 | 4 | 7 |
| 93 actual loss-validation rows | 89 | 2 | 2 |

The 246 retained loss rows were independently compared from their full CPU and
native messages, tokens and schemas. The additional quarantined row has an exact
comparison in its replay receipt; its native encoded loss row is deliberately
not retained. All 15 observed retained-row changes are confined to the **Name
candidates** block. System messages, rendered profiles, examples, established
intent, decoder schemas, target JSON/continuations, labels, attention masks,
selected teacher IDs and retrieval audits match in all 246 retained pairs.
Replacing only the candidate block makes every message pair identical.

The affected businesses are `biz_105` (10 rows), `biz_117` (4), and `biz_107` (1).
The nine membership changes exchange real worksheet names or summary-text labels:
for example, one eight-candidate list replaces `Thang 02 2025` with
`Thang 06 2025`. The six ordering changes reorder the same worksheet labels or
negative quantity strings such as `-2 bao`. No changed product/customer identity,
profile fact, example, requested intent or target value was observed. The 20
common DEV context inventories have equal profile and semantic-JSON hashes;
all 20 physical raw and semantic DuckDB files have different hashes. The native
inventory also contains the six fictional worlds.

The existing grounding path can produce this drift without a source fact
changing: `Grounder.from_db` reads unordered `SELECT DISTINCT` values, and
`EntityMatcher`/`Grounder.find` leave equal-score ties without a final stable
name key. An independent probe with each changed case's identical saved value
universe, changing only insertion order, changes all 15 rankings and nine top-8
memberships. This demonstrates the mechanism's sufficiency. It does not isolate
DuckDB version, cache construction, hash enumeration or scheduling as the unique
historical cause. No generation or accuracy effect was measured here.

An independent target audit also verifies all **247 typed executions** against
the earlier 223 DEV and 24 fictional certificates. Target plans, source/request
gate decisions, splits and accepted/quarantined status agree. The native loss
sets remain **153 train / 93 validation**. All **94** validation questions and
typed references remain in pipeline evaluation. The sole quarantine is the
unchanged fictional non-prescription cohort case: its direct source answer is
920000, but frozen V48 incorrectly certifies an absent item group before the
planner. It stays out of teacher loss without being removed from the pipeline
denominator. An adapter alone cannot repair that deterministic V48 branch.

For the controlled experiment, use this same native manifest, 153-row retrieval
pool, frozen initial messages/schema, source contexts and inference settings in
both arms. Pin the actual initial request hashes rather than independently
rebuilding candidate lists for each arm. Only the adapter should differ. Keep
all 94 pipeline cases, and select only question ID/business/text/as-of fields
from the evaluation asset: its extra plan and expected-execution hash are harness
controls, not model input. Stored training continuations are plan JSON, not raw
answer values; all 246 retained rows pass split/retrieval and contiguous
assistant-mask checks. Validation is excluded from the demonstration pool.

This establishes input-artifact integrity and a usable comparison boundary. It
does not establish finetuning benefit, broad generalization, or GPU/serving
readiness; those belong to separate measured checks. V48's public PA 0.925 and
V45's 0.931 are not adapter controls because they use the original 238-row pool.

Reproducibility pins:

- CPU manifest: `0fd11fec657692d21953a60236f61b65ad7560f0c9c6ddb8b59457235992958c`.
- Native manifest: `4801dd9eda4bfdf3744eaa2dfd83f199a897b49280296f9a22ffbba66268af32`.
- Native archive: `76500307f472ac02ea48c92ae5064d62949e5a784e005acfc7e38dd9573a6106`.
- Comparison proof: `runs/native-export-review/context-comparison.json`, SHA256
  `30a13b2b6a2f5fbe6f54e8eb69f90094ad815333afcf06953f4202b48e547263`.
- Target proof: `runs/native-export-review/target-audit/proof.json`, SHA256
  `a21c6929e86d121769209e1247091e35f930ca0c7fe92a52ec13d5e0a7a88698`.

The two standard-library artifact comparers and insertion-order probe are in
`runs/native-export-review/`; `REVIEW_PINS.json` binds the detailed differences
and probe outputs. Source execution was audited from pinned saved receipts,
not rerun by this review. No full-suite result or training optimizer step is
claimed here.
