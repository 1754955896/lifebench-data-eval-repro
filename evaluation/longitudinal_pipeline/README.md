# Longitudinal evaluation from raw records

Run commands from the repository root. The same entry point loads the packaged results, resumes an incomplete run or generates missing results. The original inputs and paper snapshots stay unchanged.

## 1. Reproduce the paper offline

```bash
python reproduce.py --only longitudinal --check --max-calls 0
```

The packaged action tables, vectors and judgments suffice. A complete run prints `New model requests: 0`. Setting `--max-calls 0` blocks all new chat and embedding requests. No credentials are needed. `--check` compares the resulting table with [the reference](../../results/longitudinal.md).

## 2. Reuse an original run

If the packaged inputs are incomplete, pass the original `four_200` run. For example, in a workspace with the two repositories side by side, run

```bash
python reproduce.py --only longitudinal --longitudinal-archive ../lifebench_data_eval/evaluation/longitudinal/runs/four_200 --max-calls 0 --check
```

The archive can also point directly at `four_200/data`. Only missing artifacts are read from it. To test the archive independently, create an empty input directory and pass its path as `--longitudinal-inputs`. Use a separate `--output` directory for each experiment.

## 3. Generate missing results from raw data

Passing `--raw-data` enables the raw adapters. Existing packaged results still take priority. To start without saved longitudinal results, use a new, empty input directory and output directory. Keep the rest of the repository in place.

```bash
mkdir output/empty
python reproduce.py --only longitudinal --longitudinal-inputs output/empty --raw-data ../lifebench_data_eval/data --output output/from_raw --max-calls 10
```

The example stops at ten new requests during a fresh run. Repeat with the same paths to resume. Raise the per-invocation limit or remove it to finish. **Without a limit a fresh run can issue thousands of billable requests.** The program sends selected event texts, reports and action descriptions to the configured services. Use data you can send to those services. No API keys belong in Git.

Set environment variables through the shell or IDE before running.

| Variable | Purpose |
| --- | --- |
| `LLM_API_KEY` or `DEEPSEEK_API_KEY` | Chat API credential |
| `LLM_BASE_URL` | OpenAI-compatible API base, default `https://api.deepseek.com`. The client appends `/chat/completions`. |
| `LLM_DEFAULT_MODEL` | Chat model, default `deepseek-v4-flash` |
| `VECTORIZE_BASE_URL` | Embedding API base, including any version prefix. The client appends `/embeddings`. |
| `VECTORIZE_API_KEY` | Embedding API credential |
| `VECTORIZE_MODEL` | Model with 1,024-dimensional output, default `Qwen/Qwen3-Embedding-4B` |

The example data root contains the following files. Other directory names are fine above the root.

| Dataset | Path relative to `--raw-data` | Records |
| --- | --- | --- |
| LifeBench | `lifebench/lifebench_10people/<person>/daily_event.json` | Event name, description and time intervals |
| Mem-PAL | `persona_simulation/mempal/data_synthesis_v2/data/input.json` | Nonempty history logs |
| DynamicMem | `persona_simulation/DynamicMem/<person>/app_log_large.json` | API names and selected request fields |
| RHELM | `persona_simulation/RHELM/conversations/<person>/*.json` | Nonempty user turns |
| ATUS | `persona_simulation/ATUS/american-time-use-survey.zip` | Needed only if the supplied diary counts are unavailable |

The [user list](../../config/longitudinal_users.json) fixes the paper cohort. When `panel.json` is absent, each window starts on that user's earliest observed day. The comparison table still uses [the separately evaluated interest assignments](../../data/README.md#interest-assignments). A new LLM run can differ from the paper even at zero temperature. Use `--check` only if you want differences to result in a nonzero exit code.

## What gets reused

[The pipeline](pipeline.py) checks the requested compact input directory, the run cache and any supplied original archive before generating a missing result.

- [Source adapters](sources.py) sort and number episodes. [Extraction](extract.py) uses batches of five with up to two retries for invalid items. [The taxonomy and prompt](activities.py) and [validation rules](contract.py) preserve the panel-v3 extraction convention.
- [Reports](review.py) sample up to 32 episodes per eligible week, combine weeks into four-week blocks with weeks 25–29 in the last block, and produce a final report over 200 days. Original filenames use `year/Y01.json` for that final report. A saved downstream report skips upstream generation. When only weekly reports remain, monthly availability flags are combined from their coverage metadata.
- [Scoring prompts](prompts.py) retain the original four-field response schema. The published overall score uses only realism, richness (diversity) and reasonableness (plausibility). Source summaries feed anonymous pairwise comparisons in both orders. Only agreement on a winner or tie counts.
- Missing action vectors use the [embedding client](client.py). A compact activity CSV has indices but no text, so missing vector shards may require original activities or re-extraction for the affected users.

Generated reports, normalized inputs, model responses, vectors and judgments are stored in `<output>/longitudinal_cache/<run-id>/`. The ID uses the compact input location, selected panel or cohort, and model endpoints and names. The cache can contain source text. Keep it local. Use a new output directory if raw records, archive contents or prompts change. The final `longitudinal.json` and `longitudinal.md` are written directly to the selected output directory.

## 中文说明

有现成结果时直接离线复算。第一条命令中的 `--max-calls 0` 可以确保不发起模型请求。需要从头生成时，按第 3 节设置环境变量，指定原始数据根目录和空的精简输入目录。示例限制为 10 次新请求，达到上限后会停止，使用相同目录可继续。完整重跑会产生费用，模型输出可能与论文快照不同。
