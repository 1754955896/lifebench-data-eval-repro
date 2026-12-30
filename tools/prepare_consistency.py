"""Extract daily event and person judgment counts from the 90-day runs."""
import argparse
import csv
from collections import Counter
from pathlib import Path

from prepare_runs import VARIANTS, load

EVENT = ("<事件安排正确>", "<事件安排错误>", "<事件安排疑似错误>")
PERSON = ("<人物正确>", "<人物错误>")


def prepare(source, target):
    dates = load(source / "manifest.json")["sampled_days"]
    if len(dates) != 90 or len(set(dates)) != 90:
        raise ValueError("Expected 90 distinct dates")
    rows = []
    for name in VARIANTS:
        folder = source / ("baseline" if name == "full_model" else name)
        totals = {"event": Counter(), "person": Counter()}
        for day in dates:
            raw = load(folder / "days" / f"{day}.json")
            if raw["source_day"] != day or "error" in raw:
                raise ValueError(f"Incomplete day for {name} on {day}")
            row = [name, day]
            for kind, labels in (("event", EVENT), ("person", PERSON)):
                counts = Counter(raw[f"{kind}_prefixes"])
                if counts.keys() - set(labels):
                    raise ValueError(f"Unexpected {kind} label for {name} on {day}")
                totals[kind].update(counts)
                row.extend(counts[tag] for tag in labels)
            rows.append(row)
        metrics = load(folder / "metrics.json")
        for kind, labels in (("event", EVENT), ("person", PERSON)):
            counts = totals[kind]
            correct, wrong = (counts[label] for label in labels[:2])
            if (counts != metrics[f"{kind}_counts"] or
                    correct + wrong != metrics[f"{kind}_denominator"] or
                    correct / (correct + wrong) != metrics[f"{kind}_consistency_rate"]):
                raise ValueError(f"Daily {kind} counts disagree with {folder.name}/metrics.json")

    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["variant", "date", "event_correct", "event_wrong", "event_suspected",
                         "person_correct", "person_wrong"])
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Path to the legacy_90d result directory")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.target)
