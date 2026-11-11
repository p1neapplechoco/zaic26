# V50 month-to-date comparison contract

The pipeline now binds an explicit revenue month-to-date comparison to the equivalent prefix of the previous month. It rejects a different denominator, invented filters or changed grain, while accepting equivalent explicit date ranges and calendar clamping. Negation, ambiguous direction, additional scope and source-name collisions withhold the new proof. The change validates and repairs plans; it creates no automatic answer and changes no engine/calendar calculations.

The real production regression tests failed25/passed23 before the patch, then all48 passed. The complete suite passed **4022**, with8 skips and1 deselected. `V50_SOURCE_VERIFICATION.json` pins all58 source files,128 test files, the fixture and configuration. Independent review passed52 additional fictional controls;405 neighboring isolated tests passed.

A fictional ledger on Molab DuckDB1.5.4 exposes the old accepted **-70%** answer versus the requested **+200%**. With the reviewed intent module, the native pipeline rejects the wrong plan and a scripted planner repairs to+200% in four calls. This proves the repair path, not real model behavior. Engine code and values remain unchanged.

Fresh native SEM37 preparation succeeded for all14 public businesses, with no source errors reported, no QA parsing or model calls, and the original V48 seed unchanged. The separate26-context replay independently executes all94 unchanged certified targets:94 typed matches,94 valid plans, zero intent contradictions or scope rejections. The earlier passive-cohort fix also removes the false missing-item-group gate on the quarantined fictional nonprescription case. These are source/tool checks, not model PA.

The public candidate uses the base12B model, unchanged R0-238 demonstrations and configuration29f198. The rejected LoRA adapter is excluded. V45 remains the selected public baseline at0.931 until a fresh full1000 run and independent scoring establish a better candidate. No V50 public or full TRAIN metric is claimed here.
