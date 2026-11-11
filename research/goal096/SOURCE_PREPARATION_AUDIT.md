# V44 source preparation audit

Offline normalization audit using raw source files, READMEs, calendar, verified database caches, and existing source metadata only. No questions, answers, labels, model calls, network access, plan execution, or scoring. The result establishes preparation integrity and source capabilities, not public PA.

Public preparation uses fresh SEM35 output and no metadata cards. Public SEM34 files are read only as baselines; none are copied into the new cache.

| Business | SEM34 → SEM35 | Orders | Lines | Role changes | Row changes | Capability changes | Source errors |
|---|---|---:|---:|---:|---:|---:|---:|
| dev_001 | ok → ok | 35564 | 90297 | 0 | 0 | 0 | 0 |
| dev_002 | ok → ok | 53164 | 85241 | 0 | 0 | 0 | 0 |
| dev_003 | ok → ok | 62839 | 100210 | 2 | 1 | 0 | 0 |
| dev_004 | ok → ok | 14681 | 32869 | 0 | 0 | 0 | 0 |
| dev_005 | ok → ok | 40330 | 75970 | 0 | 0 | 0 | 0 |
| dev_006 | ok → ok | 37833 | 71061 | 0 | 0 | 0 | 0 |
| dev_007 | ok → ok | 32022 | 119070 | 0 | 0 | 0 | 0 |
| dev_008 | ok → ok | 40154 | 151392 | 0 | 0 | 0 | 0 |
| dev_009 | ok → ok | 22490 | 22490 | 0 | 0 | 0 | 0 |
| dev_010 | ok → ok | 25191 | 43935 | 0 | 0 | 0 | 0 |
| dev_011 | ok → ok | 3819 | 6043 | 0 | 0 | 0 | 0 |
| dev_012 | ok → ok | 6060 | 6060 | 0 | 0 | 0 | 0 |
| dev_013 | ok → ok | 11834 | 20643 | 0 | 0 | 0 | 0 |
| dev_014 | ok → ok | 6334 | 10107 | 0 | 0 | 0 | 0 |

Integrity checks: {'public_raw_pairs_match_frozen': 28, 'public_sem35_builds': 14, 'normalization_source_unchanged': True, 'seed_unchanged': True, 'forbidden_modules_imported': [], 'model_calls': 0, 'network_calls': 0}.

## Optional train source witness

biz_124: ok → ok; 51044 orders, 95845 lines; 34 role changes, 5 relation row changes, 7 capability changes. Existing metadata card reused unchanged. Archived SEM34 comparison files were extracted only to a temporary directory, outside the fresh cache.

Source errors and capability details are preserved in audit.json. No accuracy or PA result is measured.

## Receipt files

- `summary.json`: small result and code-integrity receipt.
- `audit.compact.json`: per-business role maps, capabilities, source errors, source fingerprints, and hash-counted source row keys.
- `audit.json`: complete source row-key receipts; SHA256 recorded in both JSON summaries.
- `compact_report.py`: repeatable report compaction; preparation itself is `../../prepare_v44_audit.py` from this report directory.

All 26 normalization dependency hashes and all 56 public seed-file hashes match before/after; 22 project modules were imported. Rules, intent, and pipeline modules were excluded and never imported.

The train witness preserves 51,044 orders and 95,845 lines. Recorded sale-unit quantity and catalog base cost each become populated on all 95,845 lines. Lots remain blocked because a lot does not resolve to one source-scoped import receipt; sale-lot capabilities therefore remain errors. This audit retains those dependency checks.
