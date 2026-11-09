# Independent review of decoder-order prompt alignment

Reviewed the patch after core `32b95f4`: `decoder_ordered_plan`, structured worked-example encoding, structured compact-card encoding, and the compact key-order instruction. No production or test files were edited by this reviewer. No model calls were launched.

**No blocking findings.** The helper changes presentation order while preserving content. Its traversal covers ordered/nested plans, filters, arguments, periods, pick/having objects, comparison scopes, explicit comparison periods, trend periods, and numeric `other` leaves. It uses per-measure argument order from the same catalogues as the decoder, including the distinct core argument order. Unknown keys survive as deep-copied values.

The default/nonstructured branches still use their previous serializers. Structured compact mode receives the order cue and ordered tool examples; both legacy and compact structured modes receive ordered worked examples. This patch retains the schema and procedural validation requirements.

## Independent molab verification

All Python execution ran through marimo code mode in fresh subprocesses against `/marimo/zaic26-v5`; candidate modules were not imported into the live kernel.

```text
python -m pytest -q -p no:cacheprovider \
  tests/test_plan_decoder_prompt_order.py \
  tests/test_plan_tool_contracts.py \
  tests/test_plan_prompt.py \
  tests/test_plan_json_schema.py \
  tests/test_plan_decoder_schema.py
```

Observed: **exit 0; 101 passed in 31.16s**.

These checks exercise all **45 extended tool-card examples** against the actual installed xgrammar grammar, with facts off and on. They also verify nested worked examples in both documentation modes, native rejection of wrong property order/missing required fields/duplicate keys, semantic equality before and after ordering, and frozen byte hashes for both nonstructured prompt modes.

Additional independent assertion probes observed **exit 0**:

- Unknown fields at root, leaf, filter, argument, period, comparison, and comparison-other levels remain unchanged.
- Mutating nested dictionaries/lists in the returned copy leaves the input unchanged.
- All **21 core tool-card examples** are accepted by the native decoder grammar.
- A core `status_count` example orders its arguments as `status, sold_before, per_day` and is accepted. This catches the core order's difference from extended alphabetical arguments.
- Extended card count is exactly 45.

`git diff --check` also passed. Local and molab files matched:

| File | SHA-256 |
| --- | --- |
| `src/plan/json_schema.py` | `b084b419a7cf9c6b07985e0ed3d11fa73f13908384c47e02c88835924e331cb7` |
| `src/plan/prompt.py` | `8ed07db00f1c33394a67a15b9dc0bdc290c1923423bf5b158082f115c124b464` |
| `src/plan/tool_contracts.py` | `449ddb1fbaa094f5bf082a18bc1c4f37fd22e45fe267678620f9c0c46b374fa5` |
| `tests/test_plan_decoder_prompt_order.py` | `6b59dd22efa98fce7f29f8a9f1fbcf98c56526cdbc72637902a282a3d7d9a85b` |

This verifies compatibility of the patch's examples and copy semantics. It does not establish model accuracy or replace the coordinator's full-suite and fresh paired-model checks. Original-matrix results remain documented separately in `research/v5-behavior/model-diagnosis.md`.
