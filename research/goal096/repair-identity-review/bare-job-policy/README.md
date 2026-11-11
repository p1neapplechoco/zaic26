# Explicit bare-job policy prototype

Prototype only. Source changes are confined to this copied tree. The main normalization path and independent TRAIN policies remain unchanged.

The parent approved a bounded experiment for two source encodings explicitly defined by the public repair-action rulebook row: bare `Nhớt` means engine oil, and bare `ruột` means a new inner tube. The exact full row and source/hash receipt are in `../approved-policy-row.json`; other public-source job fragments are not an alias authority.

The copied builder accepts these two encodings only when the caller supplies `readme['repair_job_policy']` with the exact approved full rulebook SHA256, row SHA256, and row text whose bytes match the row hash. Without that context, the alias table is identical to the frozen baseline. The policy's `authorized_bare_actions` explanatory field is never used as executable input. No public question, answer, or source-derived synonym list is consulted.

The authorization field is an isolated harness input. Production `build_semantic` does not supply it; no policy plumbing or cache-version change is promoted here. A future integration must explicitly select the correct rulebook and include the authorization in preparation identity. Supplying the policy during source preparation changes source keys, so stale semantic caches must never be reused.

The fixture uses fictional 2049 repair tickets and exercises actual normalization, name resolution, and native job counts. Controls retain negated actions, separate gearbox/patch/unknown actions, require per-ticket canonical deduplication, exclude warranty visits, and reject absent/modified/negated/independent-policy authorization.

Run from this directory:

```sh
/home/pineapple/Desktop/projects/zaic26/.venv/bin/python -m pytest -c pytest.ini --basetemp=pytest-tmp -q --tb=short
```

`red-final-inventory.txt`, `green.txt`, `prototype.patch`, and `verification.json` retain the final reproduction and portable source change. Source-only before/after grain counts are in `../source-job-grain.json`. No saved V45 residual recovery or PA gain is credited.

Final inventory: baseline **9 failed /8 passed**, policy-authorized prototype **17 passed**. Eleven separate model identity counterexamples/controls pass in the parent directory; no model-merge patch is proposed.
