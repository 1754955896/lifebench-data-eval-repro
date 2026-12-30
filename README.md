# LifeBench data evaluation

This repository reproduces the data evaluation in the LifeBench paper. It covers dataset statistics, longitudinal behavior, interest drift, component ablations and Beijing mobility. Memory-system runs are outside its scope.

**[Browse the paper results](results/README.md)** · [Data sources](data/README.md) · [Metric definitions](evaluation/README.md)

## Reproduce the tables

Use Python 3.10 or later. From the repository root, run

```bash
python -m pip install -r requirements.txt
python reproduce.py --check --max-calls 0
```

The run needs only NumPy and the files in this repository. It works offline after installation, without API keys, model downloads or a GPU. Tested with Python 3.10.15 and NumPy 1.26.4.

A full check verifies the input files, rebuilds five Markdown reports and full-precision JSON results under `output/`, then compares each report with its reference in [results/](results/README.md). A mismatch prints a diff and returns a nonzero exit code. Reruns replace generated files under `output/`, which Git ignores.

For a short first run, try `python reproduce.py --only interest --check`. See [evaluation/](evaluation/README.md) for individual commands.

## Generate missing longitudinal results

[Longitudinal generation guide](evaluation/longitudinal_pipeline/README.md) · [Selected users](config/longitudinal_users.json)

The default inputs reproduce the paper without model calls. If a longitudinal result is missing, the runner looks for cached artifacts and can read an original run with `--longitudinal-archive` or regenerate from `--raw-data`. This includes activity extraction, weekly, monthly and final reports, direct scoring and both comparison orders. Use `--max-calls 0` to enforce offline operation. A full generation run requires external source data and configured model services.

## Reproduction boundary

The offline calculations start from saved model outputs and reduced data. The repository includes activity labels, original action embeddings, interest assignments, event-chain evidence, reviewer-model decisions, survey diary counts and standardized trajectories. It recomputes the metrics without generating new model responses. The two figure files are the images used in the paper.

| Directory | Contents |
| --- | --- |
| [results/](results/README.md) | Paper tables, coverage and figures |
| [data/](data/README.md) | Inputs used by the calculations |
| [evaluation/](evaluation/README.md) | Metrics and report formatting |
| [tools/](tools/README.md) | Optional scripts for rebuilding inputs from the authors' archives |
| [config/](config/) | Cohort selection and SHA-256 checksums for the inputs and original figures |
| [tests/](tests/test_metrics.py) | Focused tests for metric conventions |

## 中文快速入门

在仓库根目录执行上面两条命令，即可离线复算并校验五组结果。论文表格及原图见 [results/](results/README.md)，逐人数据和未四舍五入的结果会写入 `output/`。离线复算使用已保存的模型抽取、向量和判定结果。纵向实验支持[自动补跑缺失阶段](evaluation/longitudinal_pipeline/README.md)，包括活动抽取、分层报告、绝对评分及双向配对评判。
