"""Dataset statistics."""
from collections import Counter
from statistics import fmean

from .common import DATA, load, rows

BASE = DATA / "statistics"
DAYS_PER_PERSON = 365
QA = {
    "Single_hop": "SH", "Temporal": "TR", "Multi_hop": "MH",
    "Pattern_recognition(Non-declarative)": "ND", "Unanswerable": "UA",
    "Causal": "CR", "Hidden_info": "HI", "Conflict": "CD", "Knowledge_update": "KU",
}


def general():
    users = load(BASE / "profiles.json")
    tokens = load(BASE / "tokens.json")
    dated_users = set()
    phone, labels, counts = Counter(), Counter(), Counter()
    for row in rows(BASE / "counts.csv.gz"):
        user, day = row["person"], row["day"]
        kind, count, category = row["kind"], int(row["count"]), row["category"]
        counts[kind] += count
        if day:
            dated_users.add(user)
        if kind == "phone":
            phone[category] += count
        if kind == "qa":
            for label in category.split("|"):
                labels[QA[label]] += count
    if dated_users != users.keys() or tokens.keys() != users.keys():
        raise ValueError("Mismatched persona, token and day inputs")
    # Multi-day events can extend past the fixed simulation year.
    days = len(users) * DAYS_PER_PERSON
    return {
        "people": len(users), "days": days, "events": counts["event"],
        "events_per_person": counts["event"] / len(users), "events_per_day": counts["event"] / days,
        "phone": phone.total(), "phone_per_day": phone.total() / days, "phone_categories": phone,
        "questions": counts["qa"], "labels": labels.total(), "qa_categories": labels,
        "relationships": fmean(p["relationships"] for p in users.values()),
        "persona_tokens": fmean(row["persona"] for row in tokens.values()),
        "phone_tokens": fmean(sum(row["phone"].values()) for row in tokens.values()),
    }


def run():
    external = load(BASE / "external.json")
    profiles = load(BASE / "beijing.json")
    stops = {row["name"]: set(row["stop_ids"]) for row in profiles.values()}
    return {
        "general": general(),
        "beijing": {
            "places": {name: len(ids) for name, ids in stops.items()},
            "sum": sum(map(len, stops.values())),
            "union": len(set.union(*stops.values())),
        },
        "external": {k: {"items": sum(row[0] for row in data),
                         "tokens_per_person": fmean(row[1] for row in data)}
                     for k, data in external.items()},
    }
