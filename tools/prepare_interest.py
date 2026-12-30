"""Remove free text and cache metadata from the selected event classifications."""
import argparse
import csv
import gzip
from datetime import date
from pathlib import Path

from prepare_runs import load, VARIANTS


def prepare(root, target):
    original = root / "evaluation/interest_stats"
    reports = root / "output/interest_stats"
    other = reports / "persona_simulation_selected5_90d/reports"
    coarse = original / "selected5_coarse/coarse_reports"
    groups = {
        "LifeBench": (reports / "lifebench_phone_selected5_90d/reports/lifebench_phone", "2025-01-01"),
        "Mem-PAL": (coarse / "mempal", "2024-08-11"),
        "DynamicMem": (other / "dynamicmem", "2024-08-16"),
        "RHELM": (other / "rhelm", "2024-03-31"),
        "OmniBehavior": (coarse / "omni", "2025-09-01"),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(target, "wt", encoding="utf8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["dataset", "user", "start", "day", "category"])

        def add(name, user, start, path):
            events = load(path)["event_extractions"]
            for row in events:
                stamp = row.get("date") or row["timestamp"][:10]
                day = (date.fromisoformat(stamp) - date.fromisoformat(start)).days + 1
                if not 1 <= day <= 90:
                    raise ValueError((path, stamp))
                cat = row["category"] if row["interest_signal"] else ""
                writer.writerow([name, user, start, day, "" if cat == "None" else cat])

        for name, (folder, start) in groups.items():
            paths = sorted(p for p in folder.glob("*.json") if not p.name.endswith(".cache.json"))
            assert len(paths) == 5
            for pos, path in enumerate(paths):
                user = f"p{pos+1:02d}" if name == "OmniBehavior" else path.stem
                add(name, user, start, path)
        for name in VARIANTS:
            subdir = "original" if name == "full_model" else name
            add(name, "fenghaoran", "2025-09-10",
                original / "results" / subdir / "interest_drift.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="lifebench_data_eval")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.target)
