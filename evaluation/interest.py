"""Daily Top-5 interest drift for the paper cohorts and four ablations."""
from collections import Counter, defaultdict
from statistics import fmean

from .common import DATA, rows, summarize

COHORTS = ("LifeBench", "Mem-PAL", "DynamicMem", "RHELM", "OmniBehavior")
# The observation coverage paragraph reports valid pairs and signal rates for these cohorts.
COVERAGE_COHORTS = ("LifeBench", "DynamicMem", "RHELM")
VARIANTS = ("full_model", "objective_only", "subjective_only", "no_planning")


def drift(days, *, nonempty=False):
    sets = {}
    for day, counts in days.items():
        ranked = sorted(counts, key=lambda k: (-counts[k], k))
        sets[day] = set(ranked[:5])
    distances = []
    for day, right in sets.items():
        if day-1 not in sets:
            continue
        left = sets[day-1]
        union = left | right
        if not union or (nonempty and not (left and right)):
            continue
        distances.append(1 - len(left & right) / len(union))
    return distances


def run():
    daily = defaultdict(lambda: defaultdict(Counter))
    totals = Counter()
    starts = {}
    for row in rows(DATA / "interest.csv.gz"):
        name, user = row["dataset"], row["user"]
        key = name, user
        counts = daily[key][int(row["day"])]
        if row["category"]:
            counts[row["category"]] += 1
        if name in COVERAGE_COHORTS:
            totals[key] += 1
        starts[name] = row["start"]
    output = {}
    for name in COHORTS + VARIANTS:
        users = {}
        for (group, user), days in daily.items():
            if group != name:
                continue
            base = drift(days)
            users[user] = {"top5": fmean(base)}
            if group in VARIANTS:
                users[user]["pairs"] = len(base)
                continue
            users[user].update(top5_nonempty=fmean(drift(days, nonempty=True)),
                               missing=90 - len(days))
            if group in COVERAGE_COHORTS:
                signals = sum(c.total() for c in days.values())
                users[user].update(pairs=len(base), signal_rate=signals / totals[group, user])
        if len(users) != (5 if name in COHORTS else 1):
            raise ValueError(f"Unexpected cohort size for {name}")
        output[name] = {"start": starts[name], "summary": summarize(list(users.values())),
                        "users": users}
    return output
