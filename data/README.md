# Evaluation inputs

The package is self-contained for the five reports. The [preparation scripts](../tools/README.md) document how to obtain these smaller inputs from the full evaluation archives.

## Longitudinal and ablation panels

The [longitudinal generation guide](../evaluation/longitudinal_pipeline/README.md) lists the raw inputs for rebuilding missing 200-day results.

| Input | Unit and fields |
| --- | --- |
| [longitudinal/panel.json](longitudinal/panel.json) | Four datasets × ten users × 200 days. Each user has a source sample name, start date and daily episode counts. |
| [ablation/panel.json](ablation/panel.json) | Four variants of Feng Haoran over 90 days starting 2025-09-10. |
| `<dataset>.csv.gz` in each panel directory | One retained action per row, with user, one-based calendar day, category, subcategory and vector index. |
| `vectors_*.npz` | L2-normalized, 1,024-dimensional float32 Qwen3-Embedding-4B vectors. Indices start at zero within each panel. Concatenate the shards in filename order. |
| `longitudinal/atus.csv.gz` | One row per 2013–2015 ATUS diary, with survey weight and counts in five mapped categories. 33,840 of 33,882 diaries have a mapped activity. |
| [longitudinal/judgments.json](longitudinal/judgments.json) | Direct entries contain the evidence flag, realism, diversity and plausibility. Pairwise entries list both orders' winners for the same three dimensions. |
| `ablation/*_events.csv.gz` | Synthetic event IDs, days and descriptions for template detection and evidence checks. |
| `ablation/*_chains.json` | Candidate event IDs, validated excerpts and fields used in topic merging and routine filtering. Groups without accepted evidence contain only IDs. |

DeepSeek-V4-Flash extraction retains explicit, occurred, primary activities, excluding digital operations, information requests and intentions. The panels contain 59,882 and 10,468 unique action vectors respectively. The embeddings account for most of the package size and let readers rerun the closest-match search offline.

[ablation/consistency.csv](ablation/consistency.csv) stores daily counts from `evaluation/logic_consistency/results/legacy_90d` for the same four variants. The source name `baseline` maps to `full_model`. Each of the 360 rows reports the number of correct, wrong and suspected event judgments and correct and wrong person judgments. Only definitive judgments enter the [two rates](../evaluation/README.md#consistency).

## Interest assignments

`interest.csv.gz` has one row per event. A blank category represents an observed event with no interest signal. Days without records have no rows. Each group uses a 90-day window and a one-based day index. The model assignments use the archived `lifebench-interest-v1` runs and the selected coarse-category reports.

| Dataset | First day | Input |
| --- | --- | --- |
| LifeBench | 2025-01-01 | Five users' timestamped phone records, excluding contacts |
| Mem-PAL | 2024-08-11 | Five selected histories |
| DynamicMem | 2024-08-16 | Five selected users |
| RHELM | 2024-03-31 | Five selected users |
| OmniBehavior | 2025-09-01 | Five users with local sample IDs |
| Each ablation variant | 2025-09-10 | One synthetic event history |

## Dataset statistics

[statistics/](statistics/) contains date and type counts, selected persona fields, per-file token counts and external history counts. A QA category cell joins simultaneous labels with `|`. The input retains dates covered by multi-day events. Daily averages use the fixed 365-day simulation period per persona. Contact records can have a blank date.

`tokens.json` uses cl100k_base on each reserialized UTF-8 persona and phone category. `external.json` stores pairs of item and o200k_base token counts per user for DynamicMem and RHELM. These two context length protocols follow the original scripts.

## Beijing mobility

The Places column uses distinct stops from the five personas' trajectory traces. Each stop is keyed by `location_id`, falling back to its name if needed. [beijing.json](statistics/beijing.json) stores a shared integer mapping so the cross-person union preserves overlapping stops. These counts are independent of the half-hour grid used for JSD.

[mobility/](mobility/) contains a common 82 × 155 grid of longitude and latitude centers in `coords.npy` and six compressed matrices. Each `traj` row contains 48 signed integer grid indices. A value of -1 marks a missing location. Original row keys, user IDs, raw GPS points and source metadata are omitted. Row order is retained for seeded sampling.

The real-reference matrices are derived from ChinaMobile, Tencent POI and GeoLife. The synthetic datasets are LifeBench-Beijing, WorldMove and CoPB. Check the source datasets' distribution terms before publishing derived data. The package does not grant rights to third-party datasets.
