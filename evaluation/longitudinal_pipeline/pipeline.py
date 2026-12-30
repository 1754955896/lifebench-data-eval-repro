"""Resolve the smallest missing inputs for the longitudinal tables."""
import hashlib
from itertools import combinations
from pathlib import Path
import shutil
from types import SimpleNamespace

from ..common import ROOT, load
from . import review, sources
from .client import Client
from .extract import action_inputs, Embeddings, ensure_actions
from .schema import dump

DIMENSIONS = ("realism", "richness", "reasonableness")
OPTIONS = SimpleNamespace(max_week_records=32, seed=42, max_tokens=8192,
                          score_max_tokens=2048, retries=2)


def log(event, **details):
    print(event, details, flush=True)


def result(response, field):
    if response["status"] not in ("ok", "existing", "ok_partial", "cached"):
        raise RuntimeError(f"Could not generate {field}: {response.get('error', response['status'])}")
    return response[field]


def coverage(meta):
    """Determine eligibility without reading raw text or invoking a model."""
    observed = [{"day": i} for i, count in enumerate(meta["daily_counts"], 1) if count]
    return review.plan_person(observed)


class Pipeline:
    def __init__(self, inputs, output, raw=None, archive=None, max_calls=None):
        self.inputs = Path(inputs)
        self.raw = Path(raw) if raw is not None else None
        archive = Path(archive) if archive is not None else None
        self.archive = archive
        if archive and (archive / "data/manifest.json").exists():
            self.archive = archive / "data"
        if self.archive and not (self.archive / "manifest.json").exists():
            raise FileNotFoundError("Expected an original four_200 archive or its data directory")
        metadata = self.inputs / "panel.json"
        users = load(ROOT / "config/longitudinal_users.json")
        self.client = Client(output, max_calls)
        identity = [str(self.inputs.resolve()), load(metadata) if metadata.exists() else users,
                    self.client.model, self.client.base, self.client.vector_model, self.client.vector_base]
        key = hashlib.sha256(dump(identity).encode()).hexdigest()[:16]
        self.cache = Path(output) / "longitudinal_cache" / key
        self.client.cache = self.cache
        if metadata.exists():
            self.members = load(metadata)
        elif (self.cache / "panel.json").exists():
            self.members = load(self.cache / "panel.json")
        elif self.archive:
            groups = load(self.archive / "manifest.json")["groups"]
            self.members = {name: {uid: {k: row[k] for k in ("person", "start", "daily_counts")}
                                   for uid, row in zip(people, groups[name], strict=True)}
                            for name, people in users.items()}
            if any(row["person"] != users[name][uid] for name, group in self.members.items()
                   for uid, row in group.items()):
                raise ValueError("The archived users differ from the selected paper cohort")
            review.save_json(self.cache / "panel.json", self.members)
        elif raw:
            self.members = sources.build_windows(raw, users)
            review.save_json(self.cache / "panel.json", self.members)
        else:
            raise FileNotFoundError("Missing panel.json. Supply --raw-data or --longitudinal-archive.")
        self.vectors = Embeddings(self.client, self.archive)
        for name, people in self.members.items():
            if name not in users:
                raise ValueError(f"Unknown source: {name}")
            for uid, meta in people.items():
                if uid not in users[name] or Path(meta["person"]).name != meta["person"] or meta["person"] in ("", "..", "."):
                    raise ValueError(f"Invalid sample in {name}/{uid}")
        self.eligible = {name: [uid for uid, meta in group.items() if coverage(meta)["valid"]["year"]]
                         for name, group in self.members.items()}

    def atus_path(self):
        target = self.cache / "atus.csv.gz"
        for path in (self.inputs / "atus.csv.gz", ROOT / "data/longitudinal/atus.csv.gz", target):
            if path.is_file():
                return path
        if not self.raw:
            raise FileNotFoundError("Missing atus.csv.gz. Supply --raw-data including the ATUS archive.")
        from tools.prepare_atus import extract
        tmp = self.cache / "atus.tmp.gz"
        extract(self.raw / "persona_simulation/ATUS/american-time-use-survey.zip", tmp)
        tmp.replace(target)
        return target

    def restore(self, relative):
        """Copy only requested archive files. All writes stay inside the run cache."""
        path = self.cache / relative
        if not path.resolve().is_relative_to(self.cache.resolve()):
            raise ValueError(f"Invalid cache path: {relative}")
        if not path.exists() and self.archive:
            source = self.archive / relative
            if source.is_file():
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".tmp")
                shutil.copyfile(source, tmp)
                tmp.replace(path)
        return path

    def records(self, name, uid):
        for filename in ("episodes.jsonl", "activities.jsonl"):
            self.restore(Path(name) / uid / filename)
        return ensure_actions(self.client, self.cache, self.raw, name, uid, self.members[name][uid])

    def action_inputs(self, name, uid):
        return action_inputs(*self.records(name, uid), self.vectors)

    def year(self, name, uid):
        base = Path("layers") / name / uid
        path = self.restore(base / "year/Y01.json")
        if review.existing_report(path, "year", "Y01"):
            return
        counts = self.members[name][uid]["daily_counts"]
        records = [{"day": i} for i, count in enumerate(counts, 1) for _ in range(count)]
        plan = review.plan_person(records)
        has_text = False
        for month in plan["valid"]["month"]:
            month_path = self.restore(base / "month" / f"{month}.json")
            if review.existing_report(month_path, "month", month):
                continue
            weeks = [w for w in review.MONTH_WEEKS[month] if w in plan["valid"]["week"]]
            saved = [review.existing_report(self.restore(base / "week" / f"{week}.json"),
                                            "week", week) for week in weeks]
            if not has_text and not all(saved):
                self.records(name, uid)
                plan = review.plan_person(review.load_records(self.cache / name / uid))
                has_text = True
            if not has_text:
                # A later layer can be rebuilt from weekly evidence alone.
                capabilities = [r["coverage"].get("data_capabilities", {}) for r in saved]
                plan["groups"]["month"][month][0]["child_capabilities"] = capabilities
            for week in weeks:
                result(review.evaluate_week(self.client, self.cache, name, uid, week, plan,
                                            OPTIONS, log), "report")
            result(review.evaluate_month(self.client, self.cache, name, uid, month, plan,
                                         OPTIONS, log), "report")
        result(review.evaluate_year(self.client, self.cache, name, uid, "Y01", plan,
                                    OPTIONS, log), "report")

    def direct(self, name, uid):
        path = self.restore(Path("layers") / name / uid / "year/Y01.scoring.json")
        obj = review.existing_scoring(path, "Y01")
        if not obj:
            print(f"Preparing direct score for {name}/{uid}", flush=True)
            self.year(name, uid)
            plan = coverage(self.members[name][uid])
            obj = result(review.score_year(self.client, self.cache, name, uid, "Y01", plan,
                                           OPTIONS, log), "scoring")
        scores = obj["scoring"]
        values = [scores["dimensions"][k]["score"] for k in DIMENSIONS]
        if any(x is None for x in values):
            raise ValueError(f"Incomplete ratings for {name}/{uid}")
        return [scores["evidence_sufficient"], *values]

    def dossier(self, name):
        path = self.restore(f"layers/source_dossiers/{name}.json")
        if path.exists() and load(path).get("status") in ("ok", "ok_partial"):
            return
        for uid in self.eligible[name]:
            self.year(name, uid)
            self.direct(name, uid)
        result(review.evaluate_source_summary(self.client, self.cache, name,
                                              list(self.members[name]), OPTIONS, log), "dossier")

    def compare(self, left, right):
        path = self.restore(f"layers/source_comparison/pairs/{left}__{right}.json")
        pair = load(path) if path.exists() else {}
        if pair.get("status") != "ok":
            self.dossier(left)
            self.dossier(right)
            response = review.source_compare_pair(self.client, self.cache, f"{left}|{right}",
                                                  left, right, OPTIONS, log)
            if response["status"] not in ("existing", "ok"):
                raise RuntimeError(f"Both presentation orders are required for {left}/{right}")
            pair = response["result"]
        return {"sources": [left, right], "winners": [
            pair["dimensions"][key]["winners_by_order"] for key in DIMENSIONS
        ]}

    def judgments(self):
        path = self.inputs / "judgments.json"
        cache = self.cache / "judgments.json"
        saved = load(path) if path.exists() else {}
        previous = load(cache) if cache.exists() else {}
        direct = {}
        for name, people in self.eligible.items():
            direct[name] = {}
            for uid in people:
                record = (saved.get("direct", {}).get(name, {}).get(uid)
                          or previous.get("direct", {}).get(name, {}).get(uid))
                if not record or len(record) != 4 or None in record:
                    record = self.direct(name, uid)
                direct[name][uid] = record
        pairs = {tuple(p["sources"]): p for data in (previous, saved)
                 for p in data.get("pairwise", [])}
        comparable = [name for name, users in direct.items() if sum(r[0] for r in users.values()) >= 5]
        comparisons = []
        for names in combinations(comparable, 2):
            pair = pairs.get(names)
            if not pair or len(pair.get("winners", [])) != 3 or any(len(w) != 2 for w in pair["winners"]):
                pair = self.compare(*names)
            comparisons.append(pair)
        data = {"direct": direct, "pairwise": comparisons}
        if data != saved and data != previous:
            review.save_json(cache, data)
        return data
