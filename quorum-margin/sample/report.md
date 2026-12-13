# Network quorum margin

Collected 2026-12-13T01:34:52Z at ledger 8856442. UNL: 25 validators (list sequence 33). Live quorum from `server_info`: **17**. Negative UNL entries: 0.

**8 of 25 validators can fail and ledgers still validate. The network stops at 9.**

For comparison, an 80% quorum would be 20 of 25. The live value is what this report uses.

## How close has it come?

50 days with complete data (2026-10-24 to 2026-12-12); 260 other days are INSUFFICIENT_DATA.

- Highest daily average missing: 0.03447 validators per ledger (2026-11-05), average margin 7.96553.
- Ledgers that *must* have been below quorum (lower bound): 0 over all days.
- Ledgers that *could* have been below quorum if all misses lined up (upper bound): at most 2 on any day, 2 over all days.
- Daily totals do not show which ledgers were missed, so the min/max columns are bounds, not measurements.

## What if validators go offline?

| Offline | Still validating | Margin over quorum | Ledgers validate? |
| --- | --- | --- | --- |
| 0 | 25 | 8 | yes |
| 1 | 24 | 7 | yes |
| 2 | 23 | 6 | yes |
| 3 | 22 | 5 | yes |
| 4 | 21 | 4 | yes |
| 5 | 20 | 3 | yes |
| 6 | 19 | 2 | yes |
| 7 | 18 | 1 | yes |
| 8 | 17 | 0 | yes |
| 9 | 16 | -1 | NO |
| 10 | 15 | -2 | NO |

Assumes the quorum stays at 17. The negative UNL can lower it after long outages; that is not modelled.

## Concentration

**Server version** - 1 group(s), 1 with more than one validator.

| Group | Validators | Margin if all fail |
| --- | --- | --- |
| 1.0.9 | 25 | -17 |

**Declared domain** - 25 group(s), 0 with more than one validator.

**Parent domain (shared web hosting shown by name; says nothing about where the validator runs)** - 22 group(s), 1 with more than one validator.

| Group | Validators | Margin if all fail |
| --- | --- | --- |
| github.io | 4 | 4 |

## Days with complete data

| Day | Ledgers | Missed | Avg missing | Avg margin | Peak missing (min-max bound) | Below quorum (min-max bound) | 2+ down together (max bound) | Most missed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-10-24 | 27383 | 0 | 0.0 | 8.0 | 0-0 | 0-0 | 0 | - |
| 2026-10-25 | 27383 | 14 | 0.00051 | 7.99949 | 1-1 | 0-0 | 0 | v_7b50688be6: 14 |
| 2026-10-26 | 27375 | 0 | 0.0 | 8.0 | 0-0 | 0-0 | 0 | - |
| 2026-10-27 | 27373 | 0 | 0.0 | 8.0 | 0-0 | 0-0 | 0 | - |
| 2026-10-28 | 27366 | 5 | 0.00018 | 7.99982 | 1-1 | 0-0 | 0 | v_b0952fda29: 5 |
| 2026-10-29 | 27372 | 56 | 0.00205 | 7.99795 | 1-2 | 0-0 | 5 | v_82e2a5e8a1: 51 |
| 2026-10-30 | 27356 | 271 | 0.00991 | 7.99009 | 1-3 | 0-0 | 70 | v_bd0971d6c7: 201 |
| 2026-10-31 | 27338 | 0 | 0.0 | 8.0 | 0-0 | 0-0 | 0 | - |
| 2026-11-01 | 27370 | 14 | 0.00051 | 7.99949 | 1-1 | 0-0 | 0 | v_7b50688be6: 14 |
| 2026-11-02 | 27376 | 35 | 0.00128 | 7.99872 | 1-1 | 0-0 | 0 | v_b35f4f9d02: 35 |
| 2026-11-03 | 27341 | 9 | 0.00033 | 7.99967 | 1-1 | 0-0 | 0 | v_ff6bb1372b: 9 |
| 2026-11-04 | 27371 | 10 | 0.00037 | 7.99963 | 1-1 | 0-0 | 0 | v_0fdd311032: 10 |
| 2026-11-05 | 27359 | 943 | 0.03447 | 7.96553 | 1-2 | 0-0 | 33 | v_b854af8585: 910 |
| 2026-11-06 | 27362 | 27 | 0.00099 | 7.99901 | 1-1 | 0-0 | 0 | v_abd72a715d: 27 |
| 2026-11-07 | 27362 | 14 | 0.00051 | 7.99949 | 1-1 | 0-0 | 0 | v_263da4ea6b: 14 |
| 2026-11-08 | 27367 | 23 | 0.00084 | 7.99916 | 1-2 | 0-0 | 10 | v_7b50688be6: 13 |
| 2026-11-09 | 27363 | 8 | 0.00029 | 7.99971 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 8 |
| 2026-11-10 | 27346 | 16 | 0.00059 | 7.99941 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 16 |
| 2026-11-11 | 27374 | 58 | 0.00212 | 7.99788 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 58 |
| 2026-11-12 | 27363 | 4 | 0.00015 | 7.99985 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 4 |
| 2026-11-13 | 27359 | 18 | 0.00066 | 7.99934 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 18 |
| 2026-11-14 | 27360 | 10 | 0.00037 | 7.99963 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 10 |
| 2026-11-15 | 27357 | 65 | 0.00238 | 7.99762 | 1-3 | 0-0 | 30 | v_a6a4e3cc51: 35 |
| 2026-11-16 | 27357 | 6 | 0.00022 | 7.99978 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 6 |
| 2026-11-17 | 27330 | 82 | 0.003 | 7.997 | 1-3 | 0-0 | 41 | v_a6a4e3cc51: 39 |
| 2026-11-18 | 27351 | 10 | 0.00037 | 7.99963 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 10 |
| 2026-11-19 | 27349 | 743 | 0.02717 | 7.97283 | 1-2 | 0-0 | 18 | v_2deaa1c120: 725 |
| 2026-11-20 | 27360 | 8 | 0.00029 | 7.99971 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 8 |
| 2026-11-21 | 27352 | 69 | 0.00252 | 7.99748 | 1-5 | 0-0 | 34 | v_ff6bb1372b: 27 |
| 2026-11-22 | 27364 | 346 | 0.01264 | 7.98736 | 1-3 | 0-0 | 24 | v_68bca8719c: 322 |
| 2026-11-23 | 27361 | 17 | 0.00062 | 7.99938 | 1-2 | 0-0 | 7 | v_a6a4e3cc51: 10 |
| 2026-11-24 | 27355 | 627 | 0.02292 | 7.97708 | 1-4 | 0-0 | 278 | v_b35f4f9d02: 349 |
| 2026-11-25 | 27374 | 17 | 0.00062 | 7.99938 | 1-3 | 0-0 | 7 | v_82e2a5e8a1: 10 |
| 2026-11-26 | 27372 | 16 | 0.00058 | 7.99942 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 16 |
| 2026-11-27 | 27356 | 911 | 0.0333 | 7.9667 | 1-2 | 0-0 | 54 | v_7b50688be6: 857 |
| 2026-11-28 | 27361 | 10 | 0.00037 | 7.99963 | 1-1 | 0-0 | 0 | v_82e2a5e8a1: 10 |
| 2026-11-29 | 27355 | 13 | 0.00048 | 7.99952 | 1-2 | 0-0 | 3 | v_82e2a5e8a1: 10 |
| 2026-11-30 | 27360 | 36 | 0.00132 | 7.99868 | 1-4 | 0-0 | 18 | v_8dff9d3999: 18 |
| 2026-12-01 | 27352 | 14 | 0.00051 | 7.99949 | 1-2 | 0-0 | 2 | v_82e2a5e8a1: 12 |
| 2026-12-02 | 27351 | 20 | 0.00073 | 7.99927 | 1-2 | 0-0 | 4 | v_82e2a5e8a1: 16 |
| 2026-12-03 | 27362 | 37 | 0.00135 | 7.99865 | 1-3 | 0-0 | 16 | v_7b50688be6: 21 |
| 2026-12-04 | 27356 | 122 | 0.00446 | 7.99554 | 1-3 | 0-0 | 7 | v_209d5356f0: 115 |
| 2026-12-05 | 27347 | 33 | 0.00121 | 7.99879 | 1-3 | 0-0 | 7 | v_a6a4e3cc51: 26 |
| 2026-12-06 | 27369 | 49 | 0.00179 | 7.99821 | 1-3 | 0-0 | 14 | v_209d5356f0: 35 |
| 2026-12-07 | 27376 | 6 | 0.00022 | 7.99978 | 1-3 | 0-0 | 3 | v_ff6bb1372b: 2 |
| 2026-12-08 | 27353 | 85 | 0.00311 | 7.99689 | 1-19 | 0-2 | 36 | v_82e2a5e8a1: 49 |
| 2026-12-09 | 27356 | 8 | 0.00029 | 7.99971 | 1-2 | 0-0 | 2 | v_ff6bb1372b: 6 |
| 2026-12-10 | 27347 | 591 | 0.02161 | 7.97839 | 1-2 | 0-0 | 2 | v_8201da2e15: 589 |
| 2026-12-11 | 27369 | 75 | 0.00274 | 7.99726 | 1-2 | 0-0 | 2 | v_8201da2e15: 73 |
| 2026-12-12 | 27348 | 369 | 0.01349 | 7.98651 | 1-2 | 0-0 | 2 | v_8201da2e15: 367 |

## INSUFFICIENT_DATA days

No margin is given for these days. Neighbouring days with the same reason share a row.

| First day | Last day | Days | Status | Reason (number of validators) |
| --- | --- | --- | --- | --- |
| 2026-02-07 | 2026-02-08 | 2 | INSUFFICIENT_DATA | no_report:24 |
| 2026-02-09 | 2026-02-09 | 1 | INSUFFICIENT_DATA | no_report:24,incomplete:1 |
| 2026-02-10 | 2026-02-10 | 1 | INSUFFICIENT_DATA | no_report:24 |
| 2026-02-11 | 2026-02-11 | 1 | INSUFFICIENT_DATA | no_report:21,incomplete:2,unequal_totals:2 |
| 2026-02-12 | 2026-02-12 | 1 | INSUFFICIENT_DATA | no_report:19,unequal_totals:2 |
| 2026-02-13 | 2026-02-13 | 1 | INSUFFICIENT_DATA | no_report:17,unequal_totals:2 |
| 2026-02-14 | 2026-02-15 | 2 | INSUFFICIENT_DATA | no_report:17 |
| 2026-02-16 | 2026-02-17 | 2 | INSUFFICIENT_DATA | no_report:17,incomplete:8 |
| 2026-02-18 | 2026-02-18 | 1 | INSUFFICIENT_DATA | no_report:16,incomplete:9,unequal_totals:1 |
| 2026-02-19 | 2026-02-23 | 5 | INSUFFICIENT_DATA | no_report:16 |
| 2026-02-24 | 2026-02-24 | 1 | INSUFFICIENT_DATA | no_report:15,unequal_totals:1 |
| 2026-02-25 | 2026-02-25 | 1 | INSUFFICIENT_DATA | no_report:14,incomplete:10,unequal_totals:1 |
| 2026-02-26 | 2026-02-28 | 3 | INSUFFICIENT_DATA | no_report:14 |
| 2026-03-01 | 2026-03-01 | 1 | INSUFFICIENT_DATA | no_report:13,unequal_totals:1 |
| 2026-03-02 | 2026-03-05 | 4 | INSUFFICIENT_DATA | no_report:13 |
| 2026-03-06 | 2026-03-06 | 1 | INSUFFICIENT_DATA | no_report:12,unequal_totals:1 |
| 2026-03-07 | 2026-03-07 | 1 | INSUFFICIENT_DATA | no_report:12 |
| 2026-03-08 | 2026-03-08 | 1 | INSUFFICIENT_DATA | no_report:11,unequal_totals:1 |
| 2026-03-09 | 2026-03-11 | 3 | INSUFFICIENT_DATA | no_report:11 |
| 2026-03-12 | 2026-03-12 | 1 | INSUFFICIENT_DATA | no_report:10,unequal_totals:1 |
| 2026-03-13 | 2026-03-14 | 2 | INSUFFICIENT_DATA | no_report:10 |
| 2026-03-15 | 2026-03-18 | 4 | INSUFFICIENT_DATA | not_in_vhs |
| 2026-03-19 | 2026-03-20 | 2 | INSUFFICIENT_DATA | no_report:10,incomplete:15 |
| 2026-03-21 | 2026-03-24 | 4 | INSUFFICIENT_DATA | no_report:10 |
| 2026-03-25 | 2026-03-25 | 1 | INSUFFICIENT_DATA | no_report:10,incomplete:14 |
| 2026-03-26 | 2026-03-30 | 5 | INSUFFICIENT_DATA | no_report:10 |
| 2026-03-31 | 2026-03-31 | 1 | INSUFFICIENT_DATA | no_report:10,incomplete:15 |
| 2026-04-01 | 2026-04-12 | 12 | INSUFFICIENT_DATA | no_report:10 |
| 2026-04-13 | 2026-04-13 | 1 | INSUFFICIENT_DATA | no_report:10,incomplete:15 |
| 2026-04-14 | 2026-04-21 | 8 | INSUFFICIENT_DATA | no_report:10 |
| 2026-04-22 | 2026-04-22 | 1 | INSUFFICIENT_DATA | no_report:9,unequal_totals:1 |
| 2026-04-23 | 2026-04-29 | 7 | INSUFFICIENT_DATA | no_report:9 |
| 2026-04-30 | 2026-04-30 | 1 | INSUFFICIENT_DATA | no_report:9,incomplete:16 |
| 2026-05-01 | 2026-05-04 | 4 | INSUFFICIENT_DATA | no_report:9 |
| 2026-05-05 | 2026-05-05 | 1 | INSUFFICIENT_DATA | no_report:9,incomplete:16 |
| 2026-05-06 | 2026-05-08 | 3 | INSUFFICIENT_DATA | no_report:9 |
| 2026-05-09 | 2026-05-09 | 1 | INSUFFICIENT_DATA | no_report:8,unequal_totals:1 |
| 2026-05-10 | 2026-05-20 | 11 | INSUFFICIENT_DATA | no_report:8 |
| 2026-05-21 | 2026-06-02 | 13 | INSUFFICIENT_DATA | no_report:7 |
| 2026-06-03 | 2026-06-03 | 1 | INSUFFICIENT_DATA | no_report:7,incomplete:18 |
| 2026-06-04 | 2026-06-10 | 7 | INSUFFICIENT_DATA | no_report:7 |
| 2026-06-11 | 2026-06-11 | 1 | INSUFFICIENT_DATA | no_report:7,incomplete:1,unequal_totals:1 |
| 2026-06-12 | 2026-06-14 | 3 | INSUFFICIENT_DATA | no_report:8 |
| 2026-06-15 | 2026-06-15 | 1 | INSUFFICIENT_DATA | no_report:7,incomplete:1,unequal_totals:1 |
| 2026-06-16 | 2026-07-04 | 19 | INSUFFICIENT_DATA | no_report:7 |
| 2026-07-05 | 2026-07-05 | 1 | INSUFFICIENT_DATA | no_report:7,incomplete:18 |
| 2026-07-06 | 2026-07-20 | 15 | INSUFFICIENT_DATA | no_report:7 |
| 2026-07-21 | 2026-07-21 | 1 | INSUFFICIENT_DATA | no_report:6,incomplete:1,unequal_totals:1 |
| 2026-07-22 | 2026-07-28 | 7 | INSUFFICIENT_DATA | no_report:6 |
| 2026-07-29 | 2026-07-29 | 1 | INSUFFICIENT_DATA | no_report:5,incomplete:1,unequal_totals:1 |
| 2026-07-30 | 2026-08-09 | 11 | INSUFFICIENT_DATA | no_report:5 |
| 2026-08-10 | 2026-08-10 | 1 | INSUFFICIENT_DATA | no_report:5,unequal_totals:1 |
| 2026-08-11 | 2026-08-19 | 9 | INSUFFICIENT_DATA | no_report:5 |
| 2026-08-20 | 2026-08-20 | 1 | INSUFFICIENT_DATA | no_report:4,incomplete:1,unequal_totals:1 |
| 2026-08-21 | 2026-08-31 | 11 | INSUFFICIENT_DATA | no_report:4 |
| 2026-09-01 | 2026-09-01 | 1 | INSUFFICIENT_DATA | no_report:3,incomplete:1,unequal_totals:1 |
| 2026-09-02 | 2026-09-10 | 9 | INSUFFICIENT_DATA | no_report:3 |
| 2026-09-11 | 2026-09-11 | 1 | INSUFFICIENT_DATA | no_report:3,unequal_totals:1 |
| 2026-09-12 | 2026-09-12 | 1 | INSUFFICIENT_DATA | no_report:3,incomplete:1,unequal_totals:1 |
| 2026-09-13 | 2026-09-15 | 3 | INSUFFICIENT_DATA | no_report:3,incomplete:2,unequal_totals:2 |
| 2026-09-16 | 2026-09-16 | 1 | INSUFFICIENT_DATA | no_report:3 |
| 2026-09-17 | 2026-09-17 | 1 | INSUFFICIENT_DATA | no_report:3,incomplete:1,unequal_totals:2 |
| 2026-09-18 | 2026-09-18 | 1 | INSUFFICIENT_DATA | no_report:3,incomplete:2,unequal_totals:3 |
| 2026-09-19 | 2026-09-19 | 1 | INSUFFICIENT_DATA | no_report:3,incomplete:1,unequal_totals:2 |
| 2026-09-20 | 2026-09-20 | 1 | INSUFFICIENT_DATA | no_report:3,unequal_totals:1 |
| 2026-09-21 | 2026-10-05 | 15 | INSUFFICIENT_DATA | no_report:3 |
| 2026-10-06 | 2026-10-06 | 1 | INSUFFICIENT_DATA | no_report:2,incomplete:1,unequal_totals:1 |
| 2026-10-07 | 2026-10-18 | 12 | INSUFFICIENT_DATA | no_report:2 |
| 2026-10-19 | 2026-10-19 | 1 | INSUFFICIENT_DATA | no_report:1,incomplete:1,unequal_totals:1 |
| 2026-10-20 | 2026-10-22 | 3 | INSUFFICIENT_DATA | no_report:1 |
| 2026-10-23 | 2026-10-23 | 1 | INSUFFICIENT_DATA | incomplete:1,unequal_totals:1 |
| 2026-12-13 | 2026-12-13 | 1 | INSUFFICIENT_DATA | incomplete:25,day_not_over,zero_ledgers |
