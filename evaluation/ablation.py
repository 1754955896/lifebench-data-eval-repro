"""Feng Haoran, 10 September to 8 December 2025."""
import csv
import re
from collections import Counter
from datetime import date, timedelta
from statistics import fmean

from .common import DATA, load, rows
from .interest import VARIANTS
from .longitudinal import panel

TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?|\d+|[一-鿿]")


def bigrams(text):
    words = TOKEN.findall(text.lower())
    return set(zip(words, words[1:])) if len(words) >= 2 else set(words)


def template_rate(events):
    history = []
    matches = eligible = 0
    for event in events:
        day = int(event["day"])
        current = bigrams(event["text"])
        history = [(d, previous) for d, previous in history if day-d <= 30]
        if history:
            eligible += 1
            for _, previous in history:
                # |A intersection B| / |A union B| >= 4/5.
                if 5 * min(len(current), len(previous)) < 4 * max(len(current), len(previous)):
                    continue
                if 9 * len(current & previous) >= 4 * (len(current) + len(previous)):
                    matches += 1
                    break
        history.append((day, current))
    return 100 * matches / eligible


def terms(topic):
    tokens = TOKEN.findall(topic.lower())
    return ({word for word in tokens if len(word) > 3 and not word.isnumeric()} |
            {a+b for a, b in zip(tokens, tokens[1:]) if re.fullmatch("[一-鿿]{2}", a+b)})


def same_topic(a, b):
    left, right = terms(a), terms(b)
    return a == b or bool(left and right and len(left & right) >= .6 * min(len(left), len(right)))


def chain_spans(groups, events):
    """Validate saved evidence, merge related segments, then suppress duplicate chains."""
    days = {ep["id"]: int(ep["day"]) for ep in events}
    text = {ep["id"]: ep["text"] for ep in events}
    merged = []
    for row in groups:
        group = row["group"]
        if len(group) != 6 or len({days[k] for k in group}) != 6:
            raise ValueError(f"Invalid candidate group {group}")
        if "evidence" not in row:
            continue
        evidence = row["evidence"]
        ids = set(evidence)
        if (len(ids) < 2 or group[0] not in ids or not ids.issubset(group) or
                any(quote not in text[key] for key, quote in evidence.items())):
            raise ValueError(f"Invalid chain evidence for {group[0]}")
        for chain in merged:
            if (chain["type"] == row["type"] and chain["ids"] & ids
                    and same_topic(chain["topic"], row["topic"])):
                chain["ids"].update(ids)
                break
        else:
            merged.append(dict(row, ids=ids))

    def span(chain):
        dates = [days[k] for k in chain["ids"]]
        return max(dates) - min(dates)

    kept = []
    for chain in sorted(merged, key=lambda c: (-len(c["ids"]), -span(c))):
        if chain["type"] == "habit" and (
                chain["progression"] != "pass" or
                re.search("不构成|而非|同类日常|稳定就寝习惯", chain["reason"])):
            continue
        if not any(len(chain["ids"] & other["ids"]) >= 2 for other in kept):
            kept.append(chain)
    return [span(chain) for chain in kept]


def consistency(counts):
    """Pool judgments within each dimension before giving the two rates equal weight."""
    rates = {}
    for kind in ("event", "person"):
        correct = counts[f"{kind}_correct"]
        denominator = correct + counts[f"{kind}_wrong"]
        if not denominator:
            raise ValueError(f"No definitive {kind} judgments")
        rates[kind] = correct / denominator
    return {
        "consistency_percent": 100 * fmean(rates.values()),
        "event_consistency_rate": rates["event"],
        "person_consistency_rate": rates["person"],
        "judgment_counts": dict(counts),
    }


def daily_counts(path):
    totals = {name: Counter() for name in VARIANTS}
    missing = {(name, (date(2025, 9, 10) + timedelta(days=i)).isoformat())
               for name in VARIANTS for i in range(90)}
    with path.open(encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            name, day = row.pop("variant"), row.pop("date")
            if (name, day) not in missing:
                raise ValueError(f"Unexpected or duplicate day for {name} on {day}")
            missing.remove((name, day))
            counts = {key: int(value) for key, value in row.items()}
            if min(counts.values()) < 0:
                raise ValueError(f"Negative judgment count for {name} on {day}")
            totals[name].update(counts)
    if missing:
        raise ValueError(f"Missing {len(missing)} daily consistency records")
    return totals


def run(interest):
    folder = DATA / "ablation"
    results = {}
    counts = daily_counts(folder / "consistency.csv")
    for name, users in panel(folder):
        stats = users["p01"]
        events = list(rows(folder / f"{name}_events.csv.gz"))
        days = {ep["id"]: int(ep["day"]) for ep in events}
        chains = load(folder / f"{name}_chains.json")
        spans = chain_spans(chains, events)
        if len(chains) != 80 or min(spans) <= 0 or len(days) != stats["episodes"]:
            raise ValueError(f"Inconsistent events in {name}")
        results[name] = {
            "effective_types": stats["effective_types"], "novelty": stats["novelty"],
            "activities_per_day": stats["activities"] / 90,
            "drift": interest[name]["summary"]["top5"]["mean"],
            "template_percent": template_rate(events),
            "chains": len(spans), "mean_span": fmean(spans),
            **consistency(counts[name]),
        }
    return results
