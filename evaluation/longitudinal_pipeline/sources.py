"""Read the four original formats and reproduce the paper's 200-day episode IDs."""
from datetime import date
from functools import lru_cache

from ..common import load
from .schema import dump, timing

SAFE = {"activity_type", "duration_minutes", "distance_km", "intensity", "travel_mode",
        "query", "message", "initial_message", "title", "cuisine_type", "search_query",
        "database_name", "rating", "note"}


@lru_cache(maxsize=1)
def mempal(path):
    return load(path)


def source(root, name, person):
    ext = root / "persona_simulation"
    if name == "LifeBench":
        for item in load(root / "lifebench/lifebench_10people" / person / "daily_event.json"):
            spans = sorted(item["date"])
            stamp = spans[0][:19]
            parts = spans[0].split("至")
            clock = timing(*parts) if len(spans) == 1 and len(parts) == 2 else timing(observed=stamp)
            yield stamp, item["name"] + "。" + item["description"], clock, spans
    elif name == "Mem-PAL":
        for sample in mempal(ext / "mempal/data_synthesis_v2/data/input.json")[person]["history"]:
            for log in sample["logs"]:
                if log["content"].strip():
                    yield log["timestamp"], log["content"], timing(observed=log["timestamp"]), []
    elif name == "DynamicMem":
        for item in load(ext / name / person / "app_log_large.json"):
            fields = {k: v for k, v in (item.get("request") or {}).items()
                      if k in SAFE and isinstance(v, (str, float, int))}
            text = dump({"api": item["api_name"], **fields})
            yield item["timestamp"], text, timing(observed=item["timestamp"]), []
    elif name == "RHELM":
        for path in sorted((ext / name / "conversations" / person).glob("*.json")):
            for turn in load(path)["conversation"]:
                if turn["user"].strip():
                    yield turn["timestamp"], turn["user"], timing(observed=turn["timestamp"]), []
    else:
        raise ValueError(f"Unsupported dataset: {name}")


def build_windows(root, users):
    """Start each selected user's 200 calendar days at the first observed date."""
    panel = {}
    for name, people in users.items():
        panel[name] = {}
        for uid, person in people.items():
            days = [date.fromisoformat(stamp[:10]) for stamp, *_ in source(root, name, person)]
            if not days:
                raise ValueError(f"No dated records for {name}/{person}")
            start = min(days)
            counts = [0] * 200
            for day in days:
                offset = (day - start).days
                if offset < len(counts):
                    counts[offset] += 1
            panel[name][uid] = dict(person=person, start=start.isoformat(), daily_counts=counts)
    return panel


def episodes(root, name, window):
    person = window["person"]
    start = date.fromisoformat(window["start"])
    counts = [0] * 200
    records = []
    for stamp, text, clock, spans in sorted(source(root, name, person), key=lambda row: row[0]):
        offset = (date.fromisoformat(stamp[:10]) - start).days
        if 0 <= offset < 200:
            counts[offset] += 1
            records.append(dict(id=f"D{offset+1:03}E{counts[offset]:03}", day=offset+1,
                                date=stamp[:10], source=name, text=text, time=clock, intervals=spans))
    if counts != window["daily_counts"]:
        raise ValueError(f"Daily counts for {name}/{person} differ from panel.json. Check raw files.")
    return records
