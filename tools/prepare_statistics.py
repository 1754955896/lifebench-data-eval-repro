"""Extract only counts, dates, QA labels and published profile fields."""
import argparse
import csv
import gzip
import re
from collections import Counter
from pathlib import Path

from prepare_runs import load, rows, save

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
PROFILE = ("name", "gender", "age", "education", "job", "hobbies", "salary", "family")


def general(root, target):
    profiles = {}
    with gzip.open(target / "counts.csv.gz", "wt", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["person", "day", "kind", "category", "count"])
        for path in sorted(root.glob("*/persona.json")):
            person = path.parent.name
            profile = load(path)
            data = {key: profile[key] for key in PROFILE}
            data["family"] = data["family"].split("在上海")[0]
            data["relationships"] = len(profile["relation"])
            profiles[person] = data
            counts = Counter()
            for event in load(path.parent / "daily_event.json"):
                dates = sorted(set(DATE.findall(str(event["date"]))))
                counts[dates[0], "event", ""] += 1
                for day in dates[1:]:
                    counts[day, "event", ""] += 0
            for file in sorted((path.parent / "phone_data").glob("*.json")):
                for item in load(file):
                    stamp = item.get("datetime") or item.get("start_time") or item.get("created_at")
                    counts[str(stamp)[:10] if stamp else "", "phone", file.stem] += 1
            for question in load(path.parent / "QA_all/QA.json"):
                types = question["question_type"]
                labels = types if isinstance(types, list) else [types]
                counts[str(question.get("ask_time") or "")[:10], "qa", "|".join(labels)] += 1
            writer.writerows([person, *key, count] for key, count in sorted(counts.items()))
    save(target / "profiles.json", profiles)


def beijing(source, root, target):
    people = load(source / "evaluation/dataset_statistics/results/beijing_5p_profiles.json")
    manifest = load(root / "trajectory_maps_en/manifest.json")
    dates = {p["folder"]: p["date"] for p in manifest["people"]}
    result = {}
    # One shared mapping preserves cross-person overlap without exposing location IDs.
    places = {}
    for item in people["persons"]:
        key = item["person"]
        facts = {k: item[k] for k in ("name", "gender", "age", "home_district",
                                      "work_district", "job", "family")}
        visited = set()
        for trace in sorted((root / "data_new" / key / "sim").glob("trajectory_trace_*.jsonl")):
            for entry in rows(trace):
                for stop in entry.get("stops", []):
                    location = str(stop.get("location_id") or stop.get("name") or "").strip()
                    if location:
                        visited.add(places.setdefault(location, len(places)))
        if not visited:
            raise ValueError(f"No stop IDs found for {key}")
        result[key] = dict(**facts, map_date=dates[key], stop_ids=sorted(visited))
    save(target / "beijing.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="lifebench_data_eval")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    inputs = args.source / "data/lifebench"
    args.target.mkdir(parents=True, exist_ok=True)
    general(inputs / "lifebench_10people", args.target)
    beijing(args.source, inputs / "lifebench_5p_beijing", args.target)
