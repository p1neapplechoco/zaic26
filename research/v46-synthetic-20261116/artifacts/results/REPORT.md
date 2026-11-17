# Frozen V46 synthetic evaluation

The archive has 668 set-question cases, 230 unique question IDs, and 26 unique business IDs. synth (40) and synth2 (64) partition synall's questions and share its per-business data, but their standalone rulebooks differ. The 564-case aggregate excludes synth/synth2. synf/synh and the held suites reuse question IDs with changed datasets. These cases are not all independent; IDs are scoped by suite, and no independence claim is made.

PA = (correct − wrong) / questions. Abstentions contribute zero. Inference was reference-blind: V46 received no reference answers. The scorer opened references after all suites passed terminal and hash checks. A separate initial inventory had parsed reference rows to inspect IDs and field/type schemas; answer values were not displayed or used to tune V46.

| Set | Questions | Correct | Wrong | Abstain | PA | Source preparation failures | Final infrastructure failures |
|---|---:|---:|---:|---:|---:|---:|---:|
| synall | 104 | 7 | 7 | 90 | 0.000000 | 78 | 0 |
| synf | 104 | 7 | 8 | 89 | -0.009615 | 78 | 0 |
| synh | 104 | 6 | 10 | 88 | -0.038462 | 78 | 0 |
| synth | 40 | 5 | 4 | 31 | 0.025000 | 30 | 0 |
| synth2 | 64 | 2 | 3 | 59 | -0.015625 | 48 | 0 |
| synth3 | 72 | 0 | 0 | 72 | 0.000000 | 72 | 0 |
| synth3_held | 72 | 0 | 0 | 72 | 0.000000 | 72 | 0 |
| synth4 | 54 | 7 | 7 | 40 | 0.000000 | 27 | 0 |
| synth4_held | 54 | 7 | 7 | 40 | 0.000000 | 18 | 0 |
| all_668 | 668 | 41 | 46 | 581 | -0.007485 | 501 | 0 |
| nonduplicated_564 | 564 | 34 | 39 | 491 | -0.008865 | 423 | 0 |

Infrastructure attempts: 0; questions with such attempts: 0; retries: 0; pending questions: 0; runner failures: 0.

Source preparation incompatibilities remain in the denominator as abstentions and are reported separately from infrastructure failures. V46 source, configuration, and retrieval corpus were unchanged.

The frozen official evaluator and an independent aggregation of its individual question scores agree for every suite and answer type. This checks aggregation; it is not a second implementation of answer matching.

Full metrics and artifact hashes are in results.json. Per-question scores, without answer values, are in per-question-scores.jsonl.

## Per-business results

| Set | Group | Questions | Correct | Wrong | Abstain | PA |
|---|---|---:|---:|---:|---:|---:|
| synall | syn_gasnuoc | 8 | 0 | 0 | 8 | 0.000000 |
| synall | syn_giatui | 8 | 0 | 0 | 8 | 0.000000 |
| synall | syn_gym | 10 | 0 | 0 | 10 | 0.000000 |
| synall | syn_hocthem | 8 | 0 | 0 | 8 | 0.000000 |
| synall | syn_homestay | 10 | 0 | 0 | 10 | 0.000000 |
| synall | syn_karaoke | 10 | 5 | 4 | 1 | 0.100000 |
| synall | syn_moto | 8 | 0 | 0 | 8 | 0.000000 |
| synall | syn_nhakhoa | 8 | 0 | 0 | 8 | 0.000000 |
| synall | syn_spa | 10 | 0 | 0 | 10 | 0.000000 |
| synall | syn_thoitrang | 8 | 2 | 3 | 3 | -0.125000 |
| synall | syn_thucung | 8 | 0 | 0 | 8 | 0.000000 |
| synall | syn_tiemvang | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_gasnuoc | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_giatui | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_gym | 10 | 0 | 0 | 10 | 0.000000 |
| synf | syn_hocthem | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_homestay | 10 | 0 | 0 | 10 | 0.000000 |
| synf | syn_karaoke | 10 | 4 | 5 | 1 | -0.100000 |
| synf | syn_moto | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_nhakhoa | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_spa | 10 | 0 | 0 | 10 | 0.000000 |
| synf | syn_thoitrang | 8 | 2 | 3 | 3 | -0.125000 |
| synf | syn_thucung | 8 | 0 | 0 | 8 | 0.000000 |
| synf | syn_tiemvang | 8 | 1 | 0 | 7 | 0.125000 |
| synh | syn_gasnuoc | 8 | 0 | 0 | 8 | 0.000000 |
| synh | syn_giatui | 8 | 0 | 0 | 8 | 0.000000 |
| synh | syn_gym | 10 | 0 | 0 | 10 | 0.000000 |
| synh | syn_hocthem | 8 | 0 | 0 | 8 | 0.000000 |
| synh | syn_homestay | 10 | 0 | 0 | 10 | 0.000000 |
| synh | syn_karaoke | 10 | 4 | 5 | 1 | -0.100000 |
| synh | syn_moto | 8 | 0 | 0 | 8 | 0.000000 |
| synh | syn_nhakhoa | 8 | 0 | 0 | 8 | 0.000000 |
| synh | syn_spa | 10 | 0 | 0 | 10 | 0.000000 |
| synh | syn_thoitrang | 8 | 1 | 4 | 3 | -0.375000 |
| synh | syn_thucung | 8 | 0 | 0 | 8 | 0.000000 |
| synh | syn_tiemvang | 8 | 1 | 1 | 6 | 0.000000 |
| synth | syn_gym | 10 | 0 | 0 | 10 | 0.000000 |
| synth | syn_homestay | 10 | 0 | 0 | 10 | 0.000000 |
| synth | syn_karaoke | 10 | 5 | 4 | 1 | 0.100000 |
| synth | syn_spa | 10 | 0 | 0 | 10 | 0.000000 |
| synth2 | syn_gasnuoc | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | syn_giatui | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | syn_hocthem | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | syn_moto | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | syn_nhakhoa | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | syn_thoitrang | 8 | 2 | 3 | 3 | -0.125000 |
| synth2 | syn_thucung | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | syn_tiemvang | 8 | 0 | 0 | 8 | 0.000000 |
| synth3 | syn3_mamnon | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_nongsan | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_phongtro | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_quanan | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_sanbong | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_tiembanh | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_vexe | 9 | 0 | 0 | 9 | 0.000000 |
| synth3 | syn3_xuongmay | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_mamnon | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_nongsan | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_phongtro | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_quanan | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_sanbong | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_tiembanh | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_vexe | 9 | 0 | 0 | 9 | 0.000000 |
| synth3_held | syn3_xuongmay | 9 | 0 | 0 | 9 | 0.000000 |
| synth4 | syn4_dienmay | 9 | 1 | 2 | 6 | -0.111111 |
| synth4 | syn4_nhaccu | 9 | 0 | 0 | 9 | 0.000000 |
| synth4 | syn4_taphoa | 9 | 3 | 1 | 5 | 0.222222 |
| synth4 | syn4_tiectiec | 9 | 0 | 0 | 9 | 0.000000 |
| synth4 | syn4_trasua | 9 | 3 | 4 | 2 | -0.111111 |
| synth4 | syn4_vuatraicay | 9 | 0 | 0 | 9 | 0.000000 |
| synth4_held | syn4_dienmay | 9 | 1 | 2 | 6 | -0.111111 |
| synth4_held | syn4_nhaccu | 9 | 0 | 0 | 9 | 0.000000 |
| synth4_held | syn4_taphoa | 9 | 3 | 0 | 6 | 0.333333 |
| synth4_held | syn4_tiectiec | 9 | 0 | 0 | 9 | 0.000000 |
| synth4_held | syn4_trasua | 9 | 3 | 4 | 2 | -0.111111 |
| synth4_held | syn4_vuatraicay | 9 | 0 | 1 | 8 | -0.111111 |
| all_668 | syn3_mamnon | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_nongsan | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_phongtro | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_quanan | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_sanbong | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_tiembanh | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_vexe | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn3_xuongmay | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn4_dienmay | 18 | 2 | 4 | 12 | -0.111111 |
| all_668 | syn4_nhaccu | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn4_taphoa | 18 | 6 | 1 | 11 | 0.277778 |
| all_668 | syn4_tiectiec | 18 | 0 | 0 | 18 | 0.000000 |
| all_668 | syn4_trasua | 18 | 6 | 8 | 4 | -0.111111 |
| all_668 | syn4_vuatraicay | 18 | 0 | 1 | 17 | -0.055556 |
| all_668 | syn_gasnuoc | 32 | 0 | 0 | 32 | 0.000000 |
| all_668 | syn_giatui | 32 | 0 | 0 | 32 | 0.000000 |
| all_668 | syn_gym | 40 | 0 | 0 | 40 | 0.000000 |
| all_668 | syn_hocthem | 32 | 0 | 0 | 32 | 0.000000 |
| all_668 | syn_homestay | 40 | 0 | 0 | 40 | 0.000000 |
| all_668 | syn_karaoke | 40 | 18 | 18 | 4 | 0.000000 |
| all_668 | syn_moto | 32 | 0 | 0 | 32 | 0.000000 |
| all_668 | syn_nhakhoa | 32 | 0 | 0 | 32 | 0.000000 |
| all_668 | syn_spa | 40 | 0 | 0 | 40 | 0.000000 |
| all_668 | syn_thoitrang | 32 | 7 | 13 | 12 | -0.187500 |
| all_668 | syn_thucung | 32 | 0 | 0 | 32 | 0.000000 |
| all_668 | syn_tiemvang | 32 | 2 | 1 | 29 | 0.031250 |
| nonduplicated_564 | syn3_mamnon | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_nongsan | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_phongtro | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_quanan | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_sanbong | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_tiembanh | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_vexe | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn3_xuongmay | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn4_dienmay | 18 | 2 | 4 | 12 | -0.111111 |
| nonduplicated_564 | syn4_nhaccu | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn4_taphoa | 18 | 6 | 1 | 11 | 0.277778 |
| nonduplicated_564 | syn4_tiectiec | 18 | 0 | 0 | 18 | 0.000000 |
| nonduplicated_564 | syn4_trasua | 18 | 6 | 8 | 4 | -0.111111 |
| nonduplicated_564 | syn4_vuatraicay | 18 | 0 | 1 | 17 | -0.055556 |
| nonduplicated_564 | syn_gasnuoc | 24 | 0 | 0 | 24 | 0.000000 |
| nonduplicated_564 | syn_giatui | 24 | 0 | 0 | 24 | 0.000000 |
| nonduplicated_564 | syn_gym | 30 | 0 | 0 | 30 | 0.000000 |
| nonduplicated_564 | syn_hocthem | 24 | 0 | 0 | 24 | 0.000000 |
| nonduplicated_564 | syn_homestay | 30 | 0 | 0 | 30 | 0.000000 |
| nonduplicated_564 | syn_karaoke | 30 | 13 | 14 | 3 | -0.033333 |
| nonduplicated_564 | syn_moto | 24 | 0 | 0 | 24 | 0.000000 |
| nonduplicated_564 | syn_nhakhoa | 24 | 0 | 0 | 24 | 0.000000 |
| nonduplicated_564 | syn_spa | 30 | 0 | 0 | 30 | 0.000000 |
| nonduplicated_564 | syn_thoitrang | 24 | 5 | 10 | 9 | -0.208333 |
| nonduplicated_564 | syn_thucung | 24 | 0 | 0 | 24 | 0.000000 |
| nonduplicated_564 | syn_tiemvang | 24 | 2 | 1 | 21 | 0.041667 |

## Per-answer-type results

| Set | Group | Questions | Correct | Wrong | Abstain | PA |
|---|---|---:|---:|---:|---:|---:|
| synall | list | 12 | 1 | 0 | 11 | 0.083333 |
| synall | number | 56 | 4 | 5 | 47 | -0.017857 |
| synall | percent | 12 | 0 | 2 | 10 | -0.166667 |
| synall | string | 12 | 2 | 0 | 10 | 0.166667 |
| synall | unanswerable | 12 | 0 | 0 | 12 | 0.000000 |
| synf | list | 12 | 0 | 1 | 11 | -0.083333 |
| synf | number | 56 | 4 | 5 | 47 | -0.017857 |
| synf | percent | 12 | 0 | 2 | 10 | -0.166667 |
| synf | string | 12 | 3 | 0 | 9 | 0.250000 |
| synf | unanswerable | 12 | 0 | 0 | 12 | 0.000000 |
| synh | list | 12 | 0 | 1 | 11 | -0.083333 |
| synh | number | 56 | 3 | 7 | 46 | -0.071429 |
| synh | percent | 12 | 0 | 2 | 10 | -0.166667 |
| synh | string | 12 | 3 | 0 | 9 | 0.250000 |
| synh | unanswerable | 12 | 0 | 0 | 12 | 0.000000 |
| synth | list | 4 | 1 | 0 | 3 | 0.250000 |
| synth | number | 24 | 3 | 3 | 18 | 0.000000 |
| synth | percent | 4 | 0 | 1 | 3 | -0.250000 |
| synth | string | 4 | 1 | 0 | 3 | 0.250000 |
| synth | unanswerable | 4 | 0 | 0 | 4 | 0.000000 |
| synth2 | list | 8 | 0 | 0 | 8 | 0.000000 |
| synth2 | number | 32 | 1 | 2 | 29 | -0.031250 |
| synth2 | percent | 8 | 0 | 1 | 7 | -0.125000 |
| synth2 | string | 8 | 1 | 0 | 7 | 0.125000 |
| synth2 | unanswerable | 8 | 0 | 0 | 8 | 0.000000 |
| synth3 | list | 8 | 0 | 0 | 8 | 0.000000 |
| synth3 | number | 32 | 0 | 0 | 32 | 0.000000 |
| synth3 | percent | 16 | 0 | 0 | 16 | 0.000000 |
| synth3 | string | 8 | 0 | 0 | 8 | 0.000000 |
| synth3 | unanswerable | 8 | 0 | 0 | 8 | 0.000000 |
| synth3_held | list | 8 | 0 | 0 | 8 | 0.000000 |
| synth3_held | number | 32 | 0 | 0 | 32 | 0.000000 |
| synth3_held | percent | 16 | 0 | 0 | 16 | 0.000000 |
| synth3_held | string | 8 | 0 | 0 | 8 | 0.000000 |
| synth3_held | unanswerable | 8 | 0 | 0 | 8 | 0.000000 |
| synth4 | boolean | 6 | 1 | 1 | 4 | 0.000000 |
| synth4 | date | 6 | 3 | 0 | 3 | 0.500000 |
| synth4 | list | 5 | 0 | 2 | 3 | -0.400000 |
| synth4 | number | 20 | 1 | 3 | 16 | -0.100000 |
| synth4 | percent | 6 | 1 | 1 | 4 | 0.000000 |
| synth4 | string | 5 | 1 | 0 | 4 | 0.200000 |
| synth4 | unanswerable | 6 | 0 | 0 | 6 | 0.000000 |
| synth4_held | boolean | 6 | 1 | 0 | 5 | 0.166667 |
| synth4_held | date | 6 | 3 | 0 | 3 | 0.500000 |
| synth4_held | list | 5 | 0 | 2 | 3 | -0.400000 |
| synth4_held | number | 20 | 1 | 4 | 15 | -0.150000 |
| synth4_held | percent | 6 | 1 | 1 | 4 | 0.000000 |
| synth4_held | string | 5 | 1 | 0 | 4 | 0.200000 |
| synth4_held | unanswerable | 6 | 0 | 0 | 6 | 0.000000 |
| all_668 | boolean | 12 | 2 | 1 | 9 | 0.083333 |
| all_668 | date | 12 | 6 | 0 | 6 | 0.500000 |
| all_668 | list | 74 | 2 | 6 | 66 | -0.054054 |
| all_668 | number | 328 | 17 | 29 | 282 | -0.036585 |
| all_668 | percent | 92 | 2 | 10 | 80 | -0.086957 |
| all_668 | string | 74 | 12 | 0 | 62 | 0.162162 |
| all_668 | unanswerable | 76 | 0 | 0 | 76 | 0.000000 |
| nonduplicated_564 | boolean | 12 | 2 | 1 | 9 | 0.083333 |
| nonduplicated_564 | date | 12 | 6 | 0 | 6 | 0.500000 |
| nonduplicated_564 | list | 62 | 1 | 6 | 55 | -0.080645 |
| nonduplicated_564 | number | 272 | 13 | 24 | 235 | -0.040441 |
| nonduplicated_564 | percent | 80 | 2 | 8 | 70 | -0.075000 |
| nonduplicated_564 | string | 62 | 10 | 0 | 52 | 0.161290 |
| nonduplicated_564 | unanswerable | 64 | 0 | 0 | 64 | 0.000000 |
