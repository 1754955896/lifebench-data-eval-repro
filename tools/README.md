# Preparing the compact inputs

Readers can run [the offline evaluation](../README.md) directly. The scripts below are for maintainers with the original `lifebench_data_eval` archive, including its local run outputs. They do not issue language model requests.

In the commands below, replace `SOURCE` with the archive root. The target is a fresh staging directory under `output/`. Running these steps is optional.

```bash
python tools/prepare_runs.py SOURCE/evaluation/longitudinal/runs output/staging
python tools/prepare_consistency.py SOURCE/evaluation/logic_consistency/results/legacy_90d output/staging/ablation/consistency.csv
python tools/prepare_atus.py SOURCE/data/persona_simulation/ATUS/american-time-use-survey.zip output/staging/longitudinal/atus.csv.gz
python tools/prepare_interest.py SOURCE output/staging/interest.csv.gz
python tools/prepare_mobility.py SOURCE/evaluation/geolocation output/staging/mobility
python tools/prepare_statistics.py SOURCE output/staging/statistics
```

| Script | Selected sources |
| --- | --- |
| [prepare_runs.py](prepare_runs.py) | `four_200` and `ablation_90d` manifests, activities, source episodes and Qwen3 vectors. Annual direct and pairwise outputs supply only the three paper dimensions. Ablation annotations are mapped back to their candidate groups. |
| [prepare_consistency.py](prepare_consistency.py) | The 90 daily files per variant under `legacy_90d`. Extracts counts from `event_prefixes` and `person_prefixes` and checks counts, denominators and rates against each original `metrics.json`. |
| [prepare_atus.py](prepare_atus.py) | `atussum.csv` and `atusact.csv`, using survey weight `tufnwgtp` and major codes 05, 11, 07, 13 and 12. |
| [prepare_interest.py](prepare_interest.py) | LifeBench phone and persona comparison runs under `output/interest_stats/*_selected5_90d`, Mem-PAL and OmniBehavior under `evaluation/interest_stats/selected5_coarse`, and four event reports under `evaluation/interest_stats/results`. |
| [prepare_mobility.py](prepare_mobility.py) | Standardized matrices under `evaluation/geolocation`, using the missing-slot CoPB export. |
| [prepare_statistics.py](prepare_statistics.py) | `data/lifebench` General and Beijing inputs, plus the Beijing profile export under `evaluation/dataset_statistics/results`. |

## Optional token recount

The two scripts below require `tiktoken` with cl100k_base and o200k_base. The first use may download tokenizer vocabularies. Each script prints a JSON object for comparison against [tokens.json](../data/statistics/tokens.json) or [external.json](../data/statistics/external.json).

```bash
python -m pip install tiktoken==0.12.0
python tools/token_counts.py SOURCE/data/lifebench/lifebench_10people
python tools/table1_stats.py SOURCE/data/persona_simulation
```

The archived PNGs came from the manuscript's `PIC/` directory. The checksums in [config/inputs.sha256](../config/inputs.sha256) identify the distributed inputs and figures. Regenerated compressed files can differ at the byte level because of gzip metadata. Compare the decoded contents and recomputed tables when updating the package.
