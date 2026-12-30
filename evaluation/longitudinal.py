"""Activity diversity, novelty, ATUS alignment and report scores."""
from collections import Counter, defaultdict, deque
from pathlib import Path
from statistics import fmean
import math

import numpy as np

from .common import DATA, load, rows, summarize

SHARD_SIZE = 12000

CATEGORIES = ("work", "eating", "shopping", "physical_activity", "leisure")
DIMENSIONS = ("realism", "diversity", "plausibility")


def atus(path=DATA / "longitudinal/atus.csv.gz"):
    weighted = np.zeros(len(CATEGORIES))
    total = n = 0
    for row in rows(path):
        counts = np.array([int(row[k]) for k in CATEGORIES])
        if not counts.sum():
            continue
        weight = float(row["weight"])
        weighted += counts / counts.sum() * weight
        total += weight
        n += 1
    return n, weighted / total


def entropy(p):
    return -sum(x * math.log2(x) for x in p if x > 0)


def category_js(days, ref):
    user = np.mean([[counts[c]/counts.total() for c in CATEGORIES]
                    for counts in days.values()], axis=0)
    return entropy((user + ref)/2) - (entropy(user) + entropy(ref))/2


def activity_stats(actions, daily_counts, vectors, ref):
    types = Counter()
    days = defaultdict(Counter)
    history = defaultdict(deque)
    novelty = 0.
    # Group by day so today's actions never count as their own history.
    blocks = defaultdict(list)
    for day, category, sub, vector in actions:
        if not daily_counts[day-1]:
            raise ValueError("Activity without an observed episode")
        if sub not in ("", "unknown", "other"):
            types[category, sub] += 1
        common = "leisure" if category == "social" else category
        if common in CATEGORIES:
            days[day][common] += 1
        blocks[day, category].append(vector)
    for (day, category), ids in sorted(blocks.items()):
        previous = history[category]
        while previous and previous[0][0] < day-30:
            previous.popleft()
        current = vectors[ids]
        if previous:
            past = np.concatenate([block for _, block in previous])
            similarities = np.einsum("ij,kj->ik", current, past)
            novelty += float((1.0 - similarities.max(axis=1).clip(0, 1)).sum(dtype=float))
        else:
            novelty += len(ids)
        previous.append((day, current))
    observed = sum(n > 0 for n in daily_counts)
    result = {
        "episodes": sum(daily_counts), "activities": len(actions),
        "coverage": 100 * observed / len(daily_counts),
        "effective_types": 2 ** entropy(n / types.total() for n in types.values()),
        "novelty": novelty / observed,
    }
    if ref is not None:
        result["atus_jsd"] = category_js(days, ref)
    return result


def panel(folder, ref=None, pipeline=None):
    metadata = pipeline.members if pipeline else load(folder / "panel.json")
    # Shard suffixes are absolute indices. A missing shard must never shift later rows.
    shards = {}
    for file in sorted(folder.glob("vectors_*.npz")):
        start = int(file.stem.split("_")[-1])
        with np.load(file, allow_pickle=False) as shard:
            shards[start] = shard["vectors"]
    for source, members in metadata.items():
        actions = defaultdict(list)
        path = folder / f"{source}.csv.gz"
        if path.exists():
            for row in rows(path):
                actions[row["user"]].append((int(row["day"]), row["category"],
                                             row["subcategory"], int(row["vector"])))
        if actions.keys() - members.keys():
            raise ValueError(f"Unmatched user in {source}")
        users = {}
        for uid, meta in members.items():
            items = actions[uid]
            indices = sorted({idx for _, _, _, idx in items})
            if items and all(idx // SHARD_SIZE * SHARD_SIZE in shards for idx in indices):
                lookup = {idx: j for j, idx in enumerate(indices)}
                vectors = np.stack([shards[idx // SHARD_SIZE * SHARD_SIZE][idx % SHARD_SIZE] for idx in indices])
                items = [(d, cat, sub, lookup[idx]) for d, cat, sub, idx in items]
            elif pipeline:
                items, vectors = pipeline.action_inputs(source, uid)
            else:
                raise FileNotFoundError(f"Missing actions or vectors for {source}/{uid}")
            users[uid] = activity_stats(items, meta["daily_counts"], vectors, ref)
        yield source, users


def judge_scores(data):
    scores = {}
    for name, users in data["direct"].items():
        enough = sum(row[0] for row in users.values())
        record = scores[name] = {"valid": len(users), "sufficient": enough}
        if enough < 5:
            continue
        direct = {key: fmean(row[j+1] for row in users.values())
                  for j, key in enumerate(DIMENSIONS)}
        record.update(direct=direct, overall=fmean(direct.values()))
        pairwise = record["pairwise"] = {}
        for j, key in enumerate(DIMENSIONS):
            points = []
            for pair in data["pairwise"]:
                if name not in pair["sources"]:
                    continue
                first, second = pair["winners"][j]
                if first == second and first in (*pair["sources"], "tie"):
                    points.append(0.5 if first == "tie" else int(first == name))
            if points:
                pairwise[key] = {"score": 1 + 9 * fmean(points), "n": len(points)}
        if pairwise:
            record["pair_mean"] = fmean(x["score"] for x in pairwise.values())
    return scores


def run(*, inputs=None, output=None, raw=None, archive=None, max_calls=None):
    from .longitudinal_pipeline.pipeline import Pipeline

    folder = Path(inputs) if inputs is not None else DATA / "longitudinal"
    if inputs is not None and not folder.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {folder}")
    pipeline = Pipeline(folder, output or DATA.parent / "output", raw, archive, max_calls)
    n, ref = atus(pipeline.atus_path())
    output = {"diaries": n, "reference": dict(zip(CATEGORIES, ref)), "datasets": {}}
    scores = judge_scores(pipeline.judgments())
    for name, users in panel(folder, ref, pipeline):
        records = list(users.values())
        summary = summarize(records)
        for key in ("episodes", "activities"):
            summary[key] = sum(row[key] for row in records)
        output["datasets"][name] = {"summary": summary, "judgments": scores[name], "users": users}
    print(f"New model requests: {pipeline.client.calls}")
    return output
