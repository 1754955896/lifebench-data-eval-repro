"""Reduce archived extraction runs to the inputs of the paper metrics."""
import argparse
import csv
import gzip
import json
from collections import Counter
from pathlib import Path

import numpy as np

DIMENSIONS = ("realism", "richness", "reasonableness")
VARIANTS = ("full_model", "objective_only", "subjective_only", "no_planning")


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf8") as file:
        for line in file:
            if line.strip():
                yield json.loads(line)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def judgments(metrics, target):
    annual = load(metrics / "layered_absolute/annual_scores.json")["sources"]
    direct = {}
    for source, group in annual.items():
        direct[source] = {
            person: [row["evidence_sufficient"], *(row["scores"][k] for k in DIMENSIONS)]
            for person, row in group["persons"].items()
        }
    pairwise = []
    for pair in load(metrics / "layered_pairwise/source_comparison.json")["pairs"]:
        scores = pair["result"]["dimensions"]
        if scores["realism"]["winners_by_order"]:
            pairwise.append({"sources": pair["sources"], "winners": [
                scores[key]["winners_by_order"] for key in DIMENSIONS
            ]})
    save(target / "judgments.json", {"direct": direct, "pairwise": pairwise})


def included(item):
    return (item.get("behavior_mode") not in {"digital_operation", "information_request", "intention"}
            and item.get("activity_type") == "primary" and item.get("status") == "occurred"
            and item.get("activity_source") == "explicit")


def candidate_data(folder):
    dependency = load(folder / "dependency.json")
    merged = dependency["chains"] + [item["chain"] for item in dependency["excluded"]]
    groups = list(rows(folder / "candidates.jsonl"))
    annotations = [{"group": ids} for ids in groups]
    for chain in merged:
        for segment in chain["segments"]:
            evidence = {node["id"]: node["quote"] for node in segment["nodes"]}
            pos, = [j for j, group in enumerate(groups)
                    if group[0] == next(iter(evidence)) and evidence.keys() <= set(group)]
            assert "evidence" not in annotations[pos]
            note = annotations[pos]
            note.update(evidence=evidence, type=segment["type"], topic=segment["topic"])
            if segment["type"] == "habit":
                note.update(progression=segment["checks"]["progression"], reason=segment["reason"])
    return annotations


def prepare(run, target, ablation):
    data = run / "data"
    metrics = run / "eval/metrics"
    target.mkdir(parents=True, exist_ok=True)
    manifest = load(data / "manifest.json")
    keys = load(data / "metrics/embedding_cache_qwen3_4b_1024/keys.json")
    vectors = np.load(data / "metrics/action_vectors_qwen3_embedding_4b_1024.npz")["vectors"]
    assert vectors.shape == (len(keys), 1024)
    index = {text: n for n, text in enumerate(keys)}
    used = {}
    panel = {}
    for source, people in manifest["groups"].items():
        panel[source] = {}
        with gzip.open(target / f"{source}.csv.gz", "wt", encoding="utf8", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["user", "day", "category", "subcategory", "vector"])
            for pos, person in enumerate(people, 1):
                uid = f"p{pos:02d}"
                folder = data / source / uid
                eps = sorted(rows(folder / "episodes.jsonl"), key=lambda x: (x["day"], x["id"]))
                days = {ep["id"]: ep["day"] for ep in eps}
                counts = Counter(days.values())
                assert [counts[n+1] for n in range(manifest["days"])] == person["daily_counts"]
                panel[source][uid] = {k: person[k] for k in ("person", "start", "daily_counts")}
                for act in rows(folder / "activities.jsonl"):
                    if included(act):
                        key = index[act["action"].strip()]
                        writer.writerow([uid, days[act["episode_id"]], act["category"],
                                         act.get("subcategory"), used.setdefault(key, len(used))])
                if ablation:
                    save(target / f"{source}_chains.json", candidate_data(folder))
                    with gzip.open(target / f"{source}_events.csv.gz", "wt",
                                   encoding="utf8", newline="") as events:
                        w = csv.writer(events)
                        w.writerow(["id", "day", "text"])
                        w.writerows((ep["id"], ep["day"], ep["text"].strip()) for ep in eps)
        print(source, len(people), len(used), flush=True)
    save(target / "panel.json", panel)
    if not ablation:
        judgments(metrics, target)
    # Keep original float32 values. Each shard stays below GitHub's file limit.
    ids = list(used)
    for start in range(0, len(ids), 12000):
        np.savez_compressed(target / f"vectors_{start:05d}.npz",
                            vectors=vectors[ids[start:start+12000]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="evaluation/longitudinal/runs")
    parser.add_argument("target", type=Path, help="destination data directory")
    args = parser.parse_args()
    prepare(args.source / "four_200", args.target / "longitudinal", False)
    prepare(args.source / "ablation_90d", args.target / "ablation", True)
