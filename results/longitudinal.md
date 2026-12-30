# Longitudinal behavior

## Main comparison · `tab:longitudinal_summary` (a)

| Dataset | ATUS JSD | Top-5 drift | Novelty/day | Effective types | LLM overall |
| --- | --- | --- | --- | --- | --- |
| LifeBench | 0.068 | 0.587 ± 0.034 | 6.262 | 44.45 | 8.06 |
| Mem-PAL | 0.174 | 0.777 ± 0.030 | 0.651 | 13.98 | 7.87 |
| DynamicMem | 0.458 | 0.585 ± 0.098 | 0.127 | 2.76 | 7.74 |
| RHELM | 0.116 | 0.553 ± 0.048 | 5.235 | 33.89 | — |

## Activity statistics · `tab:activity_detail`

Ten users per dataset over 200 days. ATUS reference from 33,840 mapped diaries.

| Dataset | Episodes | Activities | Coverage (%) | Effective types | ATUS JSD | Novelty/day |
| --- | --- | --- | --- | --- | --- | --- |
| LifeBench | 31647 | 67736 | 99.7 ± 0.5 | 44.45 ± 4.94 | 0.068 ± 0.016 | 6.262 ± 0.487 |
| Mem-PAL | 6895 | 4211 | 97.2 ± 1.6 | 13.98 ± 2.48 | 0.174 ± 0.016 | 0.651 ± 0.069 |
| DynamicMem | 7910 | 1985 | 97.9 ± 3.5 | 2.76 ± 0.80 | 0.458 ± 0.103 | 0.127 ± 0.034 |
| RHELM | 8374 | 5709 | 22.0 ± 6.7 | 33.89 ± 4.20 | 0.116 ± 0.035 | 5.235 ± 0.963 |

## LLM judgments · `tab:longitudinal_judgments`

Reports show valid / sufficient. Pairwise scores include the number of retained comparisons in parentheses. The mean includes the number of dimensions.

| Dataset | Reports | Realism | Diversity | Plausibility | Pair realism | Pair diversity | Pair plausibility | Pair mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| LifeBench | 10 / 10 | 7.98 | 8.00 | 8.20 | 10 (2) | 10 (2) | 1 (1) | 7.0 (3) |
| Mem-PAL | 10 / 10 | 7.50 | 7.30 | 8.80 | 5.5 (2) | 1 (1) | 10 (1) | 5.5 (3) |
| DynamicMem | 10 / 10 | 7.32 | 7.00 | 8.90 | 1 (2) | 1 (1) | — | 1.0 (2) |
| RHELM | 1 / 0 | — | — | — | — | — | — | — |
