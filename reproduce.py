"""Recompute LifeBench data evaluation tables, reusing available model outputs."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path

from evaluation import ablation, geolocation, interest, longitudinal, report, statistics
from evaluation.common import ROOT

TASKS = ("statistics", "interest", "longitudinal", "ablation", "geolocation")


def run(task, drift, args):
    if task == "interest":
        return drift, report.interest(drift)
    if task == "longitudinal":
        data = longitudinal.run(inputs=args.longitudinal_inputs, output=args.output,
                                raw=args.raw_data, archive=args.longitudinal_archive,
                                max_calls=args.max_calls)
        return data, report.longitudinal(data, drift)
    if task == "ablation":
        data = ablation.run(drift)
        return data, report.ablation(data)
    if task == "geolocation":
        data = geolocation.run()
        return data, report.geolocation(data)
    data = statistics.run()
    return data, report.statistics(data)


def check_inputs():
    manifest = (ROOT / "config/inputs.sha256").read_text(encoding="utf8").splitlines()
    checked = 0
    for line in manifest:
        digest, name = line.split("  ", 1)
        path = ROOT / name
        if not path.is_file() and name.startswith("data/longitudinal/") and name.endswith(
                (".csv.gz", ".npz", "judgments.json", "panel.json")):
            print(f"Missing {name}, resolving from the longitudinal pipeline")
            continue
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Missing or changed input: {name}")
        checked += 1
    print(f"PASS  {checked} input files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=TASKS, help="Run one experiment")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument("--check", action="store_true", help="Compare formatted tables with results/")
    group = parser.add_argument_group("Generate missing longitudinal results")
    group.add_argument("--longitudinal-inputs", type=Path, help="Compact input directory (default: data/longitudinal)")
    group.add_argument("--raw-data", type=Path, help="Data root containing lifebench and persona_simulation")
    group.add_argument("--longitudinal-archive", type=Path, help="Read-only four_200 run to reuse")
    group.add_argument("--max-calls", type=int, help="Limit new model requests, including embeddings (0 for offline)")
    args = parser.parse_args()
    if args.max_calls is not None and args.max_calls < 0:
        parser.error("--max-calls must be nonnegative")
    tasks = (args.only,) if args.only else TASKS
    if args.output.resolve().is_relative_to((ROOT / "results").resolve()):
        parser.error("Choose an output directory outside the reference results")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.check and not args.only:
        check_inputs()
    drift = interest.run() if set(tasks) & {"interest", "longitudinal", "ablation"} else None
    failed = []
    for task in tasks:
        print(f"Running {task} ...", flush=True)
        try:
            data, sections = run(task, drift, args)
        except (FileNotFoundError, RuntimeError) as exc:
            raise SystemExit(str(exc)) from exc
        text = "\n\n".join(sections) + "\n"
        (args.output / f"{task}.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8")
        (args.output / f"{task}.md").write_text(text, encoding="utf8")
        if args.check:
            expected = (ROOT / "results" / f"{task}.md").read_text(encoding="utf8")
            if text != expected:
                failed.append(task)
                print("".join(difflib.unified_diff(expected.splitlines(True), text.splitlines(True),
                                                   fromfile="results", tofile="recomputed")))
            else:
                print(f"PASS  {task}")
    if failed:
        raise SystemExit("Different tables: " + ", ".join(failed))
    print(f"Wrote {len(tasks)} report(s) to {args.output}")


if __name__ == "__main__":
    main()
