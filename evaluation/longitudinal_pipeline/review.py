"""Original four-source report validation, coverage and scoring rules.
The fourth diagnostic dimension remains in the model schema for prompt fidelity.
Only the three paper dimensions are exported to the final comparison.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import random
import re
import statistics
import time

from .client import Client
from .prompts import (_WEEK_SYSTEM, _MONTH_SYSTEM, _YEAR_SYSTEM, _SCORE_SYSTEM,
                      _SOURCE_SUMMARY_SYSTEM, _SOURCE_COMPARE_SYSTEM)

LAYERS = ("week", "month", "year")
THRESHOLDS = {"week": 4, "month": 14, "year": 60}
MONTH_MIN_WEEKS = 2
MAX_DAYS = 200
MAX_TEXT_CHARS = 600
SEED = 42

STRENGTH_TYPES = ("realism", "richness", "reasonableness", "continuity_progression")
CONSISTENCY_PROBLEM_TYPES = ("contradiction", "temporal_issue")
OTHER_PROBLEM_TYPES = ("template", "repetition", "missing_detail", "other")
MIN_COMPARABLE_PERSONS = 5
MIN_EVIDENCE_SUFFICIENT_PERSONS = 5
SEVERITY_RANK = {"major": 0, "moderate": 1, "minor": 2}
STRENGTH_LIMIT = 4
PROBLEM_LIMIT = 5
CASE_LIMIT = 4
KEY_EVENT_LIMIT = 8
SCORE_DIMENSIONS = ("realism", "richness", "reasonableness", "continuity_progression")
ALL_DIMENSIONS = ("realism", "richness", "reasonableness", "continuity_progression")
REALISM_INDICATORS = (
    "parallel_coupling",
    "routine_exploration",
    "contingency_development",
    "social_context",
    "natural_detail",
)

def week_index(day: int) -> int:
    return min(29, (int(day) - 1) // 7 + 1)


def month_index_for_week(week: int) -> int:
    return 7 if week >= 25 else (week - 1) // 4 + 1


def period_code_for_day(day: int, layer: str) -> str:
    day = max(1, min(MAX_DAYS, int(day)))
    if layer == "week":
        return f"W{week_index(day):02d}"
    if layer == "month":
        return f"M{month_index_for_week(week_index(day)):02d}"
    if layer == "year":
        return "Y01"
    raise ValueError(layer)


def period_bounds(code: str, layer: str) -> tuple[int, int]:
    if layer == "week":
        idx = int(code[1:])
        return 7 * (idx - 1) + 1, min(MAX_DAYS, 7 * idx)
    if layer == "month":
        idx = int(code[1:])
        if idx == 7:
            return 169, MAX_DAYS
        return 28 * (idx - 1) + 1, 28 * idx
    if layer == "year":
        return 1, MAX_DAYS
    raise ValueError(layer)


MONTH_WEEKS = {
    f"M{m:02d}": [f"W{w:02d}" for w in
                  (range(25, 30) if m == 7 else range((m - 1) * 4 + 1, m * 4 + 1))]
    for m in range(1, 8)
}
YEAR_MONTHS = [f"M{m:02d}" for m in range(1, 8)]


def read_jsonl(path: Path):
    rows = []
    with path.open(encoding="utf8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def save_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")
    tmp.replace(path)

def _compact_activity(a: dict) -> dict:
    out = {}
    if a.get("action"):
        out["action"] = str(a["action"])[:160]
    if a.get("category") is not None:
        out["category"] = str(a.get("category"))
    for key in ("status", "activity_type", "location_type", "social_context",
                "start_time", "end_time", "duration_min"):
        value = a.get(key)
        if value not in (None, ""):
            out[key] = value
    return out


def load_records(folder: Path) -> list[dict]:
    episodes = read_jsonl(folder / "episodes.jsonl")
    activities = read_jsonl(folder / "activities.jsonl")
    by_episode = defaultdict(list)
    for a in activities:
        by_episode[a.get("episode_id")].append(a)
    records = []
    for ep in episodes:
        try:
            day = int(ep["day"])
        except (KeyError, TypeError, ValueError):
            continue
        t = ep.get("time") or {}
        acts = [_compact_activity(a) for a in by_episode.get(ep["id"], [])]
        records.append({
            "id": str(ep.get("id")),
            "day": day,
            "date": str(ep.get("date") or ""),
            "text": str(ep.get("text") or ""),
            "time": t,
            "activities": acts,
        })
    records.sort(key=lambda r: (r["day"], r["id"]))
    return records


def capabilities(records: list[dict]) -> dict:
    if records and "child_capabilities" in records[0]:
        flags = records[0]["child_capabilities"]
        return {key: any(row.get(key, False) for row in flags)
                for key in ("has_clock_or_interval", "has_duration", "has_location",
                            "missing_fields_not_contradiction")}
    sample = records[:300]
    has_clock = False
    has_duration = False
    has_location = False
    for r in sample:
        t = r.get("time") or {}
        if t.get("start") or t.get("end"):
            has_clock = True
        for a in r.get("activities") or []:
            if a.get("start_time") and a.get("end_time"):
                has_clock = True
            if a.get("duration_min"):
                has_duration = True
            if a.get("location_type"):
                has_location = True
    return {
        "has_clock_or_interval": has_clock,
        "has_duration": has_duration,
        "has_location": has_location,
        "missing_fields_not_contradiction": True,
    }


def sample_records(records: list[dict], max_records: int, seed: int) -> list[dict]:
    if len(records) <= max_records:
        return list(records)
    rng = random.Random(seed)
    by_day = defaultdict(list)
    for r in records:
        by_day[r["day"]].append(r)
    queues = {}
    for day, rows in sorted(by_day.items()):
        rows = list(rows)
        rng.shuffle(rows)
        queues[day] = rows
    selected = []
    days = list(queues)
    pos = {d: 0 for d in days}
    while len(selected) < max_records and any(pos[d] < len(queues[d]) for d in days):
        for d in days:
            if len(selected) >= max_records:
                break
            if pos[d] < len(queues[d]):
                selected.append(queues[d][pos[d]])
                pos[d] += 1
    selected.sort(key=lambda r: (r["day"], r["id"]))
    return selected


def compact_record(r: dict, max_text_chars: int = MAX_TEXT_CHARS) -> dict:
    text = r["text"]
    if len(text) > max_text_chars:
        text = text[:max_text_chars] + "…[截断]"
    out = {"id": r["id"], "day": r["day"], "date": r["date"], "text": text}
    t = r.get("time") or {}
    stamp = t.get("start") or t.get("observed_at")
    if stamp:
        out["time"] = str(stamp)
    acts = r.get("activities") or []
    if acts:
        out["activities"] = [a for a in acts[:5] if a]
    return out


# ---------------------------------------------------------------------------
# Normalisation / validation
# ---------------------------------------------------------------------------

def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    return ""


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _refs(value, allowed_ids: set[str]) -> list[str]:
    items = _as_list(value)
    out = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("id") or item.get("ref") or item.get("record_id")
        s = str(item) if item is not None else ""
        if s in allowed_ids and s not in out:
            out.append(s)
    return out


_TYPE_ALIASES = {
    "realism": "realism", "real": "realism", "真实": "realism", "真实感": "realism",
    "真实性": "realism", "真实自然": "realism",
    "richness": "richness", "rich": "richness", "丰富": "richness",
    "丰富度": "richness", "丰富性": "richness",
    "reasonableness": "reasonableness", "reasonable": "reasonableness",
    "合理": "reasonableness", "合理性": "reasonableness",
    "合理性与一致性": "reasonableness", "consistency": "reasonableness",
    "一致性": "reasonableness", "coherence": "reasonableness",
    "continuity_progression": "continuity_progression", "continuity": "continuity_progression",
    "progression": "continuity_progression", "长期连贯与发展": "continuity_progression",
    "长期连贯": "continuity_progression", "发展": "continuity_progression",
}
_PROBLEM_ALIASES = {
    "contradiction": "contradiction", "矛盾": "contradiction", "冲突": "contradiction",
    "template": "template", "模板": "template", "模板化": "template",
    "repetition": "repetition", "重复": "repetition",
    "missing_detail": "missing_detail", "细节缺失": "missing_detail",
    "temporal_issue": "temporal_issue", "时间问题": "temporal_issue",
    "other": "other", "其他": "other", "其他问题": "other",
}
_SEVERITY_ALIASES = {
    "major": "major", "high": "major", "severe": "major", "critical": "major",
    "严重": "major", "高": "major", "重要": "major",
    "moderate": "moderate", "medium": "moderate", "mid": "moderate",
    "中等": "moderate", "中": "moderate",
    "minor": "minor", "low": "minor", "mild": "minor",
    "轻微": "minor", "低": "minor", "次要": "minor",
}


def _clip(value, limit: int) -> str:
    text = _text(value)
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def _norm_severity(value) -> str:
    raw = _text(value).lower()
    return _SEVERITY_ALIASES.get(raw, _SEVERITY_ALIASES.get(_text(value), "moderate"))


def _dedupe_key(text: str) -> str:
    return re.sub(r"[\s，。；：、,.!?！？;:]", "", text.lower())[:120]


def _cap_sorted(items: list[dict], limit: int, severity_key: str | None = None) -> list[dict]:
    if severity_key:
        indexed = list(enumerate(items))
        indexed.sort(key=lambda pair: (SEVERITY_RANK.get(pair[1].get(severity_key), 9), pair[0]))
        items = [item for _, item in indexed]
    return items[:limit]


def normalize_strengths(raw, allowed_ids: set[str]) -> tuple[list[dict], list[str]]:
    out, errors, seen = [], [], set()
    for i, item in enumerate(_as_list(raw)):
        if isinstance(item, str):
            item = {"type": "realism", "summary": item, "reason": item}
        if not isinstance(item, dict):
            errors.append(f"strengths[{i}] not object")
            continue
        raw_type = _text(item.get("type") or item.get("dimension"))
        typ = _TYPE_ALIASES.get(raw_type.lower(), _TYPE_ALIASES.get(raw_type, ""))
        if typ not in STRENGTH_TYPES:
            errors.append(f"strengths[{i}] invalid type {raw_type!r}")
            continue
        summary = _clip(item.get("summary") or item.get("text") or item.get("title"), 240)
        reason = _clip(item.get("reason") or item.get("explanation") or item.get("detail"), 600)
        refs = _refs(item.get("evidence_refs", item.get("evidence_ids", item.get("support_ids"))), allowed_ids)[:12]
        if not summary and not reason:
            errors.append(f"strengths[{i}] empty content")
            continue
        key = (typ, _dedupe_key(summary or reason))
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "type": typ,
            "summary": summary or reason[:120],
            "reason": reason or summary,
            "evidence_refs": refs,
        })
    return _cap_sorted(out, STRENGTH_LIMIT), errors


def normalize_problems(raw, allowed_ids: set[str]) -> tuple[list[dict], list[str]]:
    out, errors, seen = [], [], set()
    for i, item in enumerate(_as_list(raw)):
        if isinstance(item, str):
            item = {"type": "other", "description": item, "evidence_refs": []}
        if not isinstance(item, dict):
            errors.append(f"problems[{i}] not object")
            continue
        raw_type = _text(item.get("type") or item.get("kind"))
        typ = _PROBLEM_ALIASES.get(raw_type.lower(), _PROBLEM_ALIASES.get(raw_type, "other"))
        severity = _norm_severity(item.get("severity") or item.get("level") or item.get("priority"))
        desc = _clip(item.get("description") or item.get("text") or item.get("summary")
                     or item.get("problem"), 600)
        refs = _refs(item.get("evidence_refs", item.get("evidence_ids", item.get("support_ids"))), allowed_ids)[:12]
        if not desc:
            errors.append(f"problems[{i}] empty description")
            continue
        key = _dedupe_key(desc)
        if key in seen:
            continue
        seen.add(key)
        out.append({"type": typ, "severity": severity, "description": desc, "evidence_refs": refs})
    return _cap_sorted(out, PROBLEM_LIMIT, "severity"), errors


def normalize_key_events(raw, allowed_ids: set[str], layer: str, period: str) -> tuple[list[dict], list[str]]:
    out, errors, seen = [], [], set()
    for i, item in enumerate(_as_list(raw)):
        if isinstance(item, str):
            item = {"summary": item}
        if not isinstance(item, dict):
            errors.append(f"key_events[{i}] not object")
            continue
        summary = _clip(item.get("summary") or item.get("event") or item.get("description"), 300)
        if not summary:
            errors.append(f"key_events[{i}] empty summary")
            continue
        key = _dedupe_key(summary)
        if key in seen:
            continue
        seen.add(key)
        kid = _text(item.get("id")) or f"{period}-K{i + 1:02d}"
        refs = _refs(item.get("evidence_refs", item.get("evidence_ids", item.get("support_ids"))), allowed_ids)[:12]
        out.append({
            "id": kid,
            "summary": summary,
            "introduced_when": _clip(item.get("introduced_when") or item.get("when")
                                     or item.get("day") or item.get("week"), 120),
            "why_important": _clip(item.get("why_important") or item.get("importance")
                                   or item.get("reason"), 400),
            "follow_up": _clip(item.get("follow_up") or item.get("impact")
                               or item.get("followup"), 400),
            "evidence_refs": refs,
        })
    return out[:KEY_EVENT_LIMIT], errors


def normalize_representative_cases(raw, allowed_ids: set[str], period: str) -> tuple[list[dict], list[str]]:
    out, errors, seen = [], [], set()
    allowed_dims = set(ALL_DIMENSIONS) | set(STRENGTH_TYPES)
    for i, item in enumerate(_as_list(raw)):
        if isinstance(item, str):
            item = {"description": item}
        if not isinstance(item, dict):
            errors.append(f"representative_cases[{i}] not object")
            continue
        description = _clip(item.get("description") or item.get("summary")
                            or item.get("case"), 600)
        if not description:
            errors.append(f"representative_cases[{i}] empty description")
            continue
        key = _dedupe_key(description)
        if key in seen:
            continue
        seen.add(key)
        raw_dim = _text(item.get("dimension") or item.get("type"))
        dim = _TYPE_ALIASES.get(raw_dim.lower(), _TYPE_ALIASES.get(raw_dim, raw_dim if raw_dim in allowed_dims else "richness"))
        if dim not in allowed_dims:
            dim = "richness"
        refs = _refs(item.get("evidence_refs", item.get("evidence_ids", item.get("support_ids"))), allowed_ids)[:12]
        out.append({
            "id": _text(item.get("id")) or f"{period}-C{i + 1:02d}",
            "dimension": dim,
            "description": description,
            "why_representative": _clip(item.get("why_representative") or item.get("why")
                                        or item.get("reason"), 400),
            "evidence_refs": refs,
        })
    return out[:CASE_LIMIT], errors


def normalize_plot(raw, allowed_ids: set[str], layer: str, period: str) -> tuple[dict, list[str]]:
    errors = []
    if not isinstance(raw, dict):
        raw = {}
        errors.append("plot_summary missing or not object")
    main_events = _clip(raw.get("main_events") or raw.get("events"), 1600)
    state_changes = _clip(raw.get("state_changes") or raw.get("changes")
                          or raw.get("development"), 1200)
    follow_up_tracking = _clip(raw.get("follow_up_tracking") or raw.get("follow_up")
                               or raw.get("followups"), 1000)
    key_events, ke_errors = normalize_key_events(raw.get("key_events") or raw.get("key_event")
                                                 or raw.get("events"), allowed_ids, layer, period)
    errors.extend(ke_errors)
    if not main_events and not key_events:
        errors.append("plot_summary has neither main_events nor key_events")
    return {
        "main_events": main_events,
        "state_changes": state_changes,
        "follow_up_tracking": follow_up_tracking,
        "key_events": key_events,
    }, errors


def normalize_report(raw, layer: str, allowed_ids: set[str], period: str) -> tuple[dict | None, list[str]]:
    if not isinstance(raw, dict):
        return None, ["response is not a JSON object"]
    errors = []
    overview = _clip(raw.get("overview") or raw.get("summary"), 1200)
    if not overview:
        errors.append("missing/empty overview")
    strengths_raw = raw.get("strengths")
    problems_raw = raw.get("problems")
    if strengths_raw is None:
        errors.append("missing strengths")
        strengths_raw = []
    if problems_raw is None:
        errors.append("missing problems")
        problems_raw = []
    strengths, s_err = normalize_strengths(strengths_raw, allowed_ids)
    problems, p_err = normalize_problems(problems_raw, allowed_ids)
    errors.extend(s_err)
    errors.extend(p_err)
    plot, plot_err = normalize_plot(raw.get("plot_summary"), allowed_ids, layer, period)
    errors.extend(plot_err)
    cases, c_err = normalize_representative_cases(
        raw.get("representative_cases") or raw.get("cases") or [], allowed_ids, period)
    errors.extend(c_err)
    ri_raw = raw.get("realism_indicators")
    if not isinstance(ri_raw, dict):
        errors.append("missing realism_indicators object")
        realism_indicators = {k: "" for k in REALISM_INDICATORS}
    else:
        realism_indicators = {
            k: _clip(ri_raw.get(k) or "", 400) for k in REALISM_INDICATORS
        }
    report = {
        "layer": layer,
        "period": period,
        "overview": overview,
        "strengths": strengths,
        "problems": problems,
        "representative_cases": cases,
        "realism_indicators": realism_indicators,
        "plot_summary": plot,
    }
    return report, errors


def _parse_score(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        m = re.search(r"(?:10|[1-9])(?:\.\d+)?", value)
        if not m:
            return None
        num = float(m.group(0))
    else:
        return None
    if not (1.0 <= num <= 10.0):
        return None
    return int(num) if num.is_integer() else round(num, 2)


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        s = value.strip().lower()
        if s in ("true", "yes", "是", "1"):
            return True
        if s in ("false", "no", "否", "0"):
            return False
    return bool(value)


def normalize_scoring(raw, allowed_months: set[str]) -> tuple[dict | None, list[str]]:
    if not isinstance(raw, dict):
        return None, ["response is not a JSON object"]
    obj = raw.get("annual_scoring") if isinstance(raw.get("annual_scoring"), dict) else raw
    errors = []
    dims = {}
    for dim in SCORE_DIMENSIONS:
        item = obj.get(dim)
        if dim == "realism":
            if not isinstance(item, dict):
                errors.append("realism: missing object with indicators")
                dims[dim] = {"score": None, "reason": "", "evidence_months": [],
                             "indicators": {}}
                continue
            indicators_raw = item.get("indicators")
            if not isinstance(indicators_raw, dict):
                errors.append("realism: missing indicators object")
                indicators_raw = {}
            indicators = {}
            ind_scores = []
            for ind in REALISM_INDICATORS:
                ind_item = indicators_raw.get(ind)
                if not isinstance(ind_item, dict):
                    errors.append(f"realism.indicators.{ind}: missing object")
                    indicators[ind] = {"score": None, "reason": ""}
                    continue
                ind_score = _parse_score(ind_item.get("score", ind_item.get("value")))
                ind_reason = _text(ind_item.get("reason") or ind_item.get("justification")
                                   or ind_item.get("explanation"))
                if ind_score is None:
                    errors.append(f"realism.indicators.{ind}: missing/invalid score")
                if not ind_reason:
                    errors.append(f"realism.indicators.{ind}: missing reason")
                indicators[ind] = {"score": ind_score, "reason": ind_reason}
                if ind_score is not None:
                    ind_scores.append(float(ind_score))
            reason = _text(item.get("reason") or item.get("justification")
                           or item.get("explanation"))
            refs = _refs(item.get("evidence_months", item.get("evidence_refs",
                         item.get("months"))), allowed_months)
            if not reason:
                errors.append("realism: missing overall reason")
            dimension_score = (round(sum(ind_scores) / len(ind_scores), 2)
                               if len(ind_scores) == len(REALISM_INDICATORS) else None)
            dims[dim] = {
                "score": dimension_score,
                "reason": reason,
                "evidence_months": refs,
                "indicators": indicators,
            }
            continue
        if isinstance(item, (int, float, str)) and not isinstance(item, bool):
            score = _parse_score(item)
            reason, refs = "", []
        elif isinstance(item, dict):
            score = _parse_score(item.get("score", item.get("value")))
            reason = _text(item.get("reason") or item.get("justification")
                           or item.get("explanation"))
            refs = _refs(item.get("evidence_months", item.get("evidence_refs",
                         item.get("months"))), allowed_months)
        else:
            score, reason, refs = None, "", []
        if score is None:
            errors.append(f"{dim}: missing/invalid score")
        if not reason:
            errors.append(f"{dim}: missing reason")
        dims[dim] = {"score": score, "reason": reason, "evidence_months": refs}
    confidence = _text(raw.get("confidence") or obj.get("confidence")).lower()
    if confidence not in ("high", "medium", "low"):
        confidence = "low" if confidence else "medium"
    summary = _text(raw.get("summary") or obj.get("summary"))
    evidence_flag = _parse_bool(raw.get("evidence_sufficient",
                                         obj.get("evidence_sufficient", True)))
    if errors:
        return None, errors
    scores = [dims[d]["score"] for d in SCORE_DIMENSIONS]
    overall = round(sum(float(s) for s in scores) / len(scores), 4)
    return {
        "dimensions": dims,
        "overall": overall,
        "confidence": confidence,
        "evidence_sufficient": evidence_flag,
        "summary": summary,
    }, []


# ---------------------------------------------------------------------------
# Deterministic child-report overview fields
# ---------------------------------------------------------------------------

def _key_event_rows(report: dict) -> list[dict]:
    return (report.get("plot_summary") or {}).get("key_events") or []


def weekly_report_overviews(week_reports: list[dict]) -> list[dict]:
    out = []
    for rep in week_reports:
        ps = rep.get("plot_summary") or {}
        events = []
        follow_ups = []
        for ke in _key_event_rows(rep):
            events.append({
                "id": ke.get("id"),
                "summary": ke.get("summary", ""),
                "why_important": ke.get("why_important", ""),
                "follow_up": ke.get("follow_up", ""),
            })
            if ke.get("follow_up"):
                follow_ups.append(ke.get("follow_up"))
        out.append({
            "week": rep.get("period"),
            "overview": rep.get("overview", ""),
            "main_events": ps.get("main_events", ""),
            "state_changes": ps.get("state_changes", ""),
            "follow_up_tracking": ps.get("follow_up_tracking", ""),
            "key_events": events,
            "follow_ups": follow_ups,
            "problems": [p.get("description", "") for p in rep.get("problems") or []],
            "representative_cases": rep.get("representative_cases") or [],
        })
    return out


def monthly_report_overviews(month_reports: list[dict]) -> list[dict]:
    out = []
    for rep in month_reports:
        ps = rep.get("plot_summary") or {}
        events = []
        follow_ups = []
        for ke in _key_event_rows(rep):
            events.append({
                "id": ke.get("id"),
                "summary": ke.get("summary", ""),
                "why_important": ke.get("why_important", ""),
                "follow_up": ke.get("follow_up", ""),
            })
            if ke.get("follow_up"):
                follow_ups.append(ke.get("follow_up"))
        out.append({
            "month": rep.get("period"),
            "overview": rep.get("overview", ""),
            "main_events": ps.get("main_events", ""),
            "state_changes": ps.get("state_changes", ""),
            "follow_up_tracking": ps.get("follow_up_tracking", ""),
            "key_events": events,
            "follow_ups": follow_ups,
            "problems": [p.get("description", "") for p in rep.get("problems") or []],
            "representative_cases": rep.get("representative_cases") or [],
        })
    return out


# ---------------------------------------------------------------------------
# Prompt payloads
# ---------------------------------------------------------------------------

def _dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def week_payload(records: list[dict], source: str, person: str, period: str,
                 max_records: int, seed: int = SEED) -> tuple[dict, list[dict]]:
    start, end = period_bounds(period, "week")
    seed_value = int(hashlib.sha256(f"{seed}:{source}:{person}:{period}".encode()).hexdigest()[:8], 16)
    sampled = sample_records(records, max_records, seed_value)
    coverage = {
        "layer": "week",
        "period": period,
        "day_start": start,
        "day_end": end,
        "observed_days": len({r["day"] for r in records}),
        "total_records": len(records),
        "sampled_records": len(sampled),
        "sample_note": ("全部记录" if len(sampled) == len(records)
                        else "按日分层抽样；未抽样部分不代表不存在"),
        "data_capabilities": capabilities(records),
    }
    payload = {
        "period": period,
        "coverage": coverage,
        "records": [compact_record(r) for r in sampled],
    }
    return payload, sampled


def _compact_child_for_upstream(rep: dict, identity_key: str, *,
                                overview_chars: int, strength_limit: int,
                                reason_chars: int, problem_limit: int,
                                problem_chars: int, case_limit: int,
                                case_chars: int, why_chars: int,
                                main_chars: int, state_chars: int,
                                follow_chars: int, event_limit: int,
                                event_chars: int, include_cases: bool = False,
                                exclude_problem_types: tuple[str, ...] = ()) -> dict:
    """Bound each child report handed to the next layer.

    Full reports stay on disk for audit/readability; higher-layer prompts get a
    compact, deterministically truncated view so context cannot grow without
    bound as week -> month -> year.
    """
    ps = rep.get("plot_summary") or {}
    strengths = [{
        "type": s.get("type"),
        "summary": _clip(s.get("summary"), 120),
        "reason": _clip(s.get("reason"), reason_chars),
    } for s in (rep.get("strengths") or [])[:strength_limit]]
    problems = [{
        "type": p.get("type"),
        "severity": p.get("severity"),
        "description": _clip(p.get("description"), problem_chars),
    } for p in (rep.get("problems") or [])
        if p.get("type") not in set(exclude_problem_types)][:problem_limit]
    cases = [{
        "id": c.get("id"),
        "dimension": c.get("dimension"),
        "description": _clip(c.get("description"), case_chars),
        "why_representative": _clip(c.get("why_representative"), why_chars),
    } for c in (rep.get("representative_cases") or [])[:case_limit]]
    events = [{
        "id": ke.get("id"),
        "summary": _clip(ke.get("summary"), event_chars),
        "why_important": _clip(ke.get("why_important"), 90),
        "follow_up": _clip(ke.get("follow_up"), 110),
    } for ke in (ps.get("key_events") or [])[:event_limit]]
    item = {
        identity_key: rep.get("period"),
        "overview": _clip(rep.get("overview"), overview_chars),
        "strengths": strengths,
        "problems": problems,
        "realism_indicators": {
            k: _clip((rep.get("realism_indicators") or {}).get(k) or "", 220)
            for k in REALISM_INDICATORS
        },
        "plot_summary": {
            "main_events": _clip(ps.get("main_events"), main_chars),
            "state_changes": _clip(ps.get("state_changes"), state_chars),
            "follow_up_tracking": _clip(ps.get("follow_up_tracking"), follow_chars),
            "key_events": events,
        },
    }
    if include_cases:
        item["representative_cases"] = cases
    return item


def month_payload(week_reports: list[dict], records: list[dict], period: str) -> tuple[dict, list[dict]]:
    start, end = period_bounds(period, "month")
    weeks = [
        _compact_child_for_upstream(
            rep, "week",
            overview_chars=450, strength_limit=3, reason_chars=220,
            problem_limit=4, problem_chars=220, case_limit=2, case_chars=240,
            why_chars=100, main_chars=450, state_chars=350, follow_chars=350,
            event_limit=6, event_chars=150,
            # Week-level contradiction/temporal signals are local candidates;
            # month re-derives cross-week conflicts from week facts instead of
            # inheriting small weekly errors directly.
            exclude_problem_types=("contradiction", "temporal_issue"),
        )
        for rep in week_reports
    ]
    coverage = {
        "layer": "month",
        "period": period,
        "day_start": start,
        "day_end": end,
        "observed_days": len({r["day"] for r in records}),
        "total_records": len(records),
        "valid_week_count": len(weeks),
        "valid_weeks": [r["period"] for r in week_reports],
        "data_capabilities": capabilities(records),
    }
    return {"period": period, "coverage": coverage, "weekly_reports": weeks}, week_reports


def year_payload(month_reports: list[dict], records: list[dict]) -> tuple[dict, list[dict]]:
    months = [
        _compact_child_for_upstream(
            rep, "month",
            overview_chars=500, strength_limit=3, reason_chars=240,
            problem_limit=4, problem_chars=240, case_limit=2, case_chars=260,
            why_chars=110, main_chars=500, state_chars=400, follow_chars=400,
            event_limit=6, event_chars=160,
        )
        for rep in month_reports
    ]
    total_days = max((int(r.get("day") or 0) for r in records), default=MAX_DAYS)
    expected_months = [
        m for m in YEAR_MONTHS
        if period_bounds(m, "month")[0] <= total_days and (m != "M07" or total_days >= 169)
    ]
    coverage = {
        "layer": "year",
        "period": "Y01",
        "day_start": 1,
        "day_end": MAX_DAYS,
        "observed_days": len({r["day"] for r in records}),
        "total_records": len(records),
        "valid_month_count": len(months),
        "valid_months": [r["period"] for r in month_reports],
        "expected_months": expected_months,
        "coverage_note": (f"覆盖全部 {len(expected_months)} 个月" if len(months) == len(expected_months) else
                          f"仅包含 {len(months)}/{len(expected_months)} 个有足够证据的月报告；缺失月份不可见"),
    }
    return {"period": "Y01", "coverage": coverage, "monthly_reports": months}, month_reports


def scoring_payload(year_report: dict) -> dict:
    problems = year_report.get("problems", [])
    consistency = [p for p in problems if p.get("type") in CONSISTENCY_PROBLEM_TYPES]
    other = [p for p in problems if p.get("type") not in CONSISTENCY_PROBLEM_TYPES]
    return {
        "period": year_report.get("period", "Y01"),
        "coverage": year_report.get("coverage", {}),
        "year_report": {
            "overview": year_report.get("overview", ""),
            "strengths": year_report.get("strengths", []),
            "consistency_problems": consistency,
            "other_problems": other,
            "representative_cases": year_report.get("representative_cases", []),
            "realism_indicators": year_report.get("realism_indicators", {}),
            "plot_summary": year_report.get("plot_summary", {}),
        },
    }


# ---------------------------------------------------------------------------
# LLM invocation with validation feedback and retry
# ---------------------------------------------------------------------------

def _call_validated(client: Client, system: str, user: str, validator,
                    max_tokens: int, retries: int) -> tuple[dict | None, str, dict]:
    """Call client, validate the JSON, retry with short feedback if needed.

    validator(answer) -> (normalized_or_None, errors)
    Returns (normalized, status, meta) where status is ok/ok_partial/cached/
    budget/error.
    """
    errors: list[str] = []
    last_meta = {"attempts": 0, "cache_keys": []}
    for attempt in range(max(0, retries) + 1):
        prompt_system = system
        if attempt > 0 and errors:
            prompt_system = system + (
                "\n\n上次输出未通过结构校验，问题："
                + "；".join(errors[:5])
                + "。请重新完整输出符合字段要求的 JSON 对象，不要省略字段。"
            )
        try:
            answer, call_status, cache_key = client.call_json(
                prompt_system, user, max_tokens=max_tokens)
        except json.JSONDecodeError as exc:  # truncated or malformed JSON
            last_meta["attempts"] += 1
            last_meta["last_error"] = f"{type(exc).__name__}: {exc}"
            errors = ["输出 JSON 不完整或不可解析：" + str(exc)[:160]]
            if "Unterminated" in str(exc) or "Expecting" in str(exc) or "Extra data" in str(exc):
                max_tokens = min(8192, max(4096, max_tokens * 2))
            if attempt < retries:
                time.sleep(min(10, 2 ** attempt))
                continue
            return None, "error", last_meta
        except RuntimeError:
            raise
        except Exception as exc:  # network errors
            last_meta["attempts"] += 1
            last_meta["last_error"] = f"{type(exc).__name__}: {exc}"
            errors = ["请求失败：" + str(exc)[:160]]
            if attempt < retries:
                time.sleep(min(10, 2 ** attempt))
                continue
            return None, "error", last_meta
        last_meta["attempts"] += 1
        if cache_key:
            last_meta["cache_keys"].append(cache_key)
        if answer is None:
            return None, call_status, last_meta
        normalized, errs = validator(answer)
        if not errs and normalized is not None:
            status = "cached" if call_status == "cached" else "ok"
            last_meta["cache_key"] = cache_key
            last_meta["validation_errors"] = []
            return normalized, status, last_meta
        if cache_key:
            client.invalidate(cache_key)
        errors = errs or ["invalid response"]
        last_meta["validation_errors"] = errors
        last_meta["cache_key"] = cache_key
        if attempt >= retries:
            return normalized, ("ok_partial" if normalized is not None else "invalid"), last_meta
    return None, "error", last_meta

def existing_report(path: Path, layer: str, period: str) -> dict | None:
    if not path.exists():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf8"))
    except (OSError, json.JSONDecodeError):
        return None
    if obj.get("layer") == layer and obj.get("period") == period and obj.get("status") in ("ok", "ok_partial"):
        return obj
    return None


def existing_scoring(path: Path, period: str) -> dict | None:
    if not path.exists():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (obj.get("period") == period and obj.get("status") in ("ok", "ok_partial")
            and obj.get("scoring", {}).get("overall") is not None):
        return obj
    return None




def plan_person(records: list[dict]) -> dict:
    groups = {layer: defaultdict(list) for layer in LAYERS}
    for r in records:
        day = r["day"]
        for layer in LAYERS:
            groups[layer][period_code_for_day(day, layer)].append(r)
    observed = {layer: {code: len({r["day"] for r in rows}) for code, rows in groups[layer].items()}
                for layer in LAYERS}
    valid_week = sorted(code for code, n in observed["week"].items() if n >= THRESHOLDS["week"])
    valid_month = []
    for code in sorted(observed["month"]):
        if observed["month"][code] < THRESHOLDS["month"]:
            continue
        children = [w for w in MONTH_WEEKS[code] if w in valid_week]
        if len(children) >= MONTH_MIN_WEEKS:
            valid_month.append(code)
    valid_year = []
    if observed["year"].get("Y01", 0) >= THRESHOLDS["year"] and len(valid_month) >= 1:
        valid_year = ["Y01"]
    skipped = {}
    for layer in LAYERS:
        valid = {"week": valid_week, "month": valid_month, "year": valid_year}[layer]
        skipped[layer] = {
            code: n for code, n in sorted(observed[layer].items()) if code not in valid
        }
    return {
        "records": records,
        "groups": {k: dict(v) for k, v in groups.items()},
        "observed_days": observed,
        "valid": {"week": valid_week, "month": valid_month, "year": valid_year},
        "skipped": skipped,
    }


def _meta(client, status: str, call_meta: dict) -> dict:
    return {
        "model": getattr(client, "model", None),
        "cache_key": call_meta.get("cache_key"),
        "attempts": call_meta.get("attempts"),
        "verified_at": datetime.now().isoformat(timespec="seconds"),
        "response_status": status,
    }


def evaluate_week(client: Client, run_dir: Path, source: str, person: str,
                  period: str, plan: dict, args, log) -> dict:
    out_path = run_dir / "layers" / source / person / "week" / f"{period}.json"
    existing = existing_report(out_path, "week", period)
    if existing:
        return {"status": "existing", "report": existing}
    records = plan["groups"]["week"].get(period, [])
    payload, sampled = week_payload(records, source, person, period,
                                    args.max_week_records, args.seed)
    allowed = {r["id"] for r in sampled}
    user = _dumps(payload)
    validator = lambda raw: normalize_report(raw, "week", allowed, period)
    normalized, status, call_meta = _call_validated(
        client, _WEEK_SYSTEM, user, validator, args.max_tokens, args.retries)
    if normalized is None or status in ("budget", "error", "invalid"):
        if status in ("budget", "error", "invalid"):
            log("week_failed", source=source, person=person, period=period,
                status=status, error=call_meta.get("last_error") or call_meta.get("validation_errors"))
        return {"status": status, "error": call_meta}
    report = {
        "layer": "week", "source": source, "person": person, "period": period,
        "status": "ok_partial" if status == "ok_partial" else "ok",
        "coverage": payload["coverage"],
        "overview": normalized["overview"],
        "strengths": normalized["strengths"],
        "problems": normalized["problems"],
        "representative_cases": normalized["representative_cases"],
        "realism_indicators": normalized["realism_indicators"],
        "plot_summary": normalized["plot_summary"],
        "validation_errors": call_meta.get("validation_errors", []),
        "meta": _meta(client, status, call_meta),
    }
    save_json(out_path, report)
    return {"status": status, "report": report}


def _load_week_reports(run_dir: Path, source: str, person: str, codes: list[str]):
    out = []
    for code in codes:
        path = run_dir / "layers" / source / person / "week" / f"{code}.json"
        if path.exists():
            try:
                rep = json.loads(path.read_text(encoding="utf8"))
                if rep.get("status") in ("ok", "ok_partial"):
                    out.append(rep)
            except (OSError, json.JSONDecodeError):
                pass
    return out


def evaluate_month(client: Client, run_dir: Path, source: str, person: str,
                   period: str, plan: dict, args, log) -> dict:
    out_path = run_dir / "layers" / source / person / "month" / f"{period}.json"
    existing = existing_report(out_path, "month", period)
    if existing:
        return {"status": "existing", "report": existing}
    week_codes = [w for w in MONTH_WEEKS[period] if w in set(plan["valid"]["week"])]
    week_reports = _load_week_reports(run_dir, source, person, week_codes)
    if len(week_reports) < MONTH_MIN_WEEKS:
        return {"status": "missing_children",
                "error": f"need {MONTH_MIN_WEEKS} valid week reports, found {len(week_reports)}"}
    records = plan["groups"]["month"].get(period, [])
    payload, children = month_payload(week_reports, records, period)
    allowed = {r["period"] for r in week_reports}
    user = _dumps(payload)
    validator = lambda raw: normalize_report(raw, "month", allowed, period)
    normalized, status, call_meta = _call_validated(
        client, _MONTH_SYSTEM, user, validator, args.max_tokens, args.retries)
    if normalized is None or status in ("budget", "error", "invalid"):
        if status in ("budget", "error", "invalid"):
            log("month_failed", source=source, person=person, period=period,
                status=status, error=call_meta.get("last_error") or call_meta.get("validation_errors"))
        return {"status": status, "error": call_meta}
    report = {
        "layer": "month", "source": source, "person": person, "period": period,
        "status": "ok_partial" if status == "ok_partial" else "ok",
        "coverage": payload["coverage"],
        "overview": normalized["overview"],
        "strengths": normalized["strengths"],
        "problems": normalized["problems"],
        "representative_cases": normalized["representative_cases"],
        "realism_indicators": normalized["realism_indicators"],
        "plot_summary": normalized["plot_summary"],
        "weekly_report_overviews": weekly_report_overviews(children),
        "validation_errors": call_meta.get("validation_errors", []),
        "meta": _meta(client, status, call_meta),
    }
    save_json(out_path, report)
    return {"status": status, "report": report}


def _load_month_reports(run_dir: Path, source: str, person: str, codes: list[str]):
    out = []
    for code in codes:
        path = run_dir / "layers" / source / person / "month" / f"{code}.json"
        if path.exists():
            try:
                rep = json.loads(path.read_text(encoding="utf8"))
                if rep.get("status") in ("ok", "ok_partial"):
                    out.append(rep)
            except (OSError, json.JSONDecodeError):
                pass
    return out


def evaluate_year(client: Client, run_dir: Path, source: str, person: str,
                  period: str, plan: dict, args, log) -> dict:
    out_path = run_dir / "layers" / source / person / "year" / f"{period}.json"
    existing = existing_report(out_path, "year", period)
    if existing:
        return {"status": "existing", "report": existing}
    month_codes = [m for m in YEAR_MONTHS if m in set(plan["valid"]["month"])]
    month_reports = _load_month_reports(run_dir, source, person, month_codes)
    if not month_reports:
        return {"status": "missing_children", "error": "no valid month reports"}
    records = plan["groups"]["year"].get(period, [])
    payload, children = year_payload(month_reports, records)
    allowed = {r["period"] for r in month_reports}
    user = _dumps(payload)
    validator = lambda raw: normalize_report(raw, "year", allowed, period)
    normalized, status, call_meta = _call_validated(
        client, _YEAR_SYSTEM, user, validator, args.max_tokens, args.retries)
    if normalized is None or status in ("budget", "error", "invalid"):
        if status in ("budget", "error", "invalid"):
            log("year_failed", source=source, person=person, period=period,
                status=status, error=call_meta.get("last_error") or call_meta.get("validation_errors"))
        return {"status": status, "error": call_meta}
    report = {
        "layer": "year", "source": source, "person": person, "period": period,
        "status": "ok_partial" if status == "ok_partial" else "ok",
        "coverage": payload["coverage"],
        "overview": normalized["overview"],
        "strengths": normalized["strengths"],
        "problems": normalized["problems"],
        "representative_cases": normalized["representative_cases"],
        "realism_indicators": normalized["realism_indicators"],
        "plot_summary": normalized["plot_summary"],
        "monthly_report_overviews": monthly_report_overviews(children),
        "validation_errors": call_meta.get("validation_errors", []),
        "meta": _meta(client, status, call_meta),
    }
    save_json(out_path, report)
    return {"status": status, "report": report}


def score_year(client: Client, run_dir: Path, source: str, person: str,
               period: str, plan: dict, args, log) -> dict:
    out_path = run_dir / "layers" / source / person / "year" / f"{period}.scoring.json"
    existing = existing_scoring(out_path, period)
    if existing:
        return {"status": "existing", "scoring": existing}
    year_path = run_dir / "layers" / source / person / "year" / f"{period}.json"
    if not year_path.exists():
        return {"status": "missing_year_report", "error": str(year_path)}
    year_report = json.loads(year_path.read_text(encoding="utf8"))
    allowed = set((year_report.get("coverage") or {}).get("valid_months") or [])
    payload = scoring_payload(year_report)
    user = _dumps(payload)
    validator = lambda raw: normalize_scoring(raw, allowed)
    normalized, status, call_meta = _call_validated(
        client, _SCORE_SYSTEM, user, validator, args.score_max_tokens, args.retries)
    if normalized is None or status in ("budget", "error", "invalid"):
        if status in ("budget", "error", "invalid"):
            log("score_failed", source=source, person=person, period=period,
                status=status, error=call_meta.get("last_error") or call_meta.get("validation_errors"))
        return {"status": status, "error": call_meta}
    cov = year_report.get("coverage") or {}
    total_days = max((int(r.get("day") or 0) for r in plan.get("records", [])), default=MAX_DAYS)
    # Deterministic evidence sufficiency: require both LLM flag and enough observed coverage.
    if total_days >= 200:
        required_days, required_months = 100, 4
    else:
        required_days = min(60, total_days)
        required_months = max(1, total_days // 28)
    coverage_ok = (int(cov.get("observed_days") or 0) >= required_days and
                   len(cov.get("valid_months") or []) >= required_months)
    llm_flag = bool(normalized.get("evidence_sufficient"))
    evidence_sufficient = bool(llm_flag and coverage_ok)
    confidence = normalized.get("confidence", "medium")
    if not evidence_sufficient and confidence == "high":
        confidence = "medium"
    if not coverage_ok:
        confidence = "low"
    dims = {}
    for dim in SCORE_DIMENSIONS:
        item = (normalized.get("dimensions") or {}).get(dim) or {}
        dim_entry = {
            "score": item.get("score"),
            "reason": item.get("reason", ""),
            "evidence_months": item.get("evidence_months", []),
        }
        if dim == "realism" and item.get("indicators"):
            dim_entry["indicators"] = item.get("indicators")
        dims[dim] = dim_entry
    scoring = {
        "layer": "year", "source": source, "person": person, "period": period,
        "status": "ok_partial" if status == "ok_partial" else "ok",
        "coverage": {"observed_days": cov.get("observed_days"),
                     "valid_month_count": cov.get("valid_month_count"),
                     "valid_months": cov.get("valid_months")},
        "scoring": {
            "dimensions": dims,
            "overall": normalized.get("overall"),
            "confidence": confidence,
            "evidence_sufficient": evidence_sufficient,
            "summary": normalized.get("summary", ""),
        },
        "validation_errors": call_meta.get("validation_errors", []),
        "meta": _meta(client, status, call_meta),
    }
    save_json(out_path, scoring)
    return {"status": status, "scoring": scoring}

def _load_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, json.JSONDecodeError):
        return None


def _person_cases(year_report: dict, person: str) -> list[dict]:
    out = []
    for i, case in enumerate(year_report.get("representative_cases") or []):
        if not isinstance(case, dict):
            continue
        desc = _clip(case.get("description") or case.get("summary"), 300)
        if not desc:
            continue
        cid = _text(case.get("id")) or f"Y01-C{i + 1:02d}"
        out.append({
            "case_id": f"{person}:{cid}",
            "person": person,
            "dimension": case.get("dimension") or "richness",
            "description": desc,
            "why_representative": _clip(case.get("why_representative") or case.get("why"), 200),
            "evidence_refs": case.get("evidence_refs") or [],
        })
    if not out:
        for i, ke in enumerate(_key_event_rows(year_report)[:2]):
            summary = _clip(ke.get("summary"), 240)
            if not summary:
                continue
            out.append({
                "case_id": f"{person}:Y01-K{i + 1:02d}",
                "person": person,
                "dimension": "continuity_progression",
                "description": summary,
                "why_representative": _clip(ke.get("why_important"), 200),
                "evidence_refs": ke.get("evidence_refs") or [],
            })
    return out[:3]


def build_source_payload(run_dir: Path, source: str, people: list[str]) -> dict | None:
    cards, all_cases, scoring_rows, coverage_days, coverage_months = [], [], [], [], []
    coverage_records, coverage_rates = [], []
    for person in people:
        base = run_dir / "layers" / source / person / "year"
        year_report = _load_json(base / "Y01.json")
        scoring_obj = _load_json(base / "Y01.scoring.json")
        if not year_report or not scoring_obj:
            continue
        sc = scoring_obj.get("scoring") or {}
        dims = sc.get("dimensions") or {}
        scores = {d: (dims.get(d) or {}).get("score") for d in SCORE_DIMENSIONS}
        if sc.get("overall") is None:
            continue
        realism_inds = {
            ind: ((dims.get("realism") or {}).get("indicators") or {}).get(ind, {}).get("score")
            for ind in REALISM_INDICATORS
        }
        year_problems = year_report.get("problems") or []
        consistency_problems = [{
            "severity": p.get("severity"), "type": p.get("type"),
            "description": _clip(p.get("description"), 240),
        } for p in year_problems if p.get("type") in CONSISTENCY_PROBLEM_TYPES][:3]
        other_problems = [{
            "severity": p.get("severity"), "type": p.get("type"),
            "description": _clip(p.get("description"), 240),
        } for p in year_problems if p.get("type") not in CONSISTENCY_PROBLEM_TYPES][:3]
        cases = _person_cases(year_report, person)
        all_cases.extend(cases)
        cov = scoring_obj.get("coverage") or year_report.get("coverage") or {}
        if cov.get("observed_days") is not None:
            coverage_days.append(cov.get("observed_days"))
        if cov.get("valid_month_count") is not None:
            coverage_months.append(cov.get("valid_month_count"))
        total_records = year_report.get("coverage", {}).get("total_records")
        if total_records is not None:
            coverage_records.append(total_records)
            if cov.get("observed_days"):
                coverage_rates.append(total_records / max(1, cov["observed_days"]))
        card = {
            "person": person,
            "annual_overview": _clip(year_report.get("overview"), 700),
            "scores": scores,
            "realism_indicator_scores": realism_inds,
            "realism_indicators": {
                k: _clip((year_report.get("realism_indicators") or {}).get(k) or "", 160)
                for k in REALISM_INDICATORS
            },
            "overall": sc.get("overall"),
            "confidence": sc.get("confidence"),
            "evidence_sufficient": bool(sc.get("evidence_sufficient")),
            "coverage": {
                "observed_days": cov.get("observed_days"),
                "valid_month_count": cov.get("valid_month_count"),
                "total_records": total_records,
            },
            "strengths": [{
                "type": s.get("type"), "summary": _clip(s.get("summary"), 120),
                "reason": _clip(s.get("reason"), 240),
            } for s in (year_report.get("strengths") or [])[:3]],
            "consistency_problems": consistency_problems,
            "other_problems": other_problems,
            "representative_cases": [{
                "case_id": c["case_id"], "dimension": c["dimension"],
                "description": c["description"], "why_representative": c["why_representative"],
                "evidence_refs": c.get("evidence_refs", []),
            } for c in cases[:3]],
        }
        cards.append(card)
        scoring_rows.append(card)
    if not cards:
        return None
    evidence_sufficient_count = sum(1 for c in cards if c["evidence_sufficient"])
    stats = {
        "persons_total": len(people),
        "persons_scored": len(cards),
        "evidence_sufficient_count": evidence_sufficient_count,
        "comparable": (len(cards) >= MIN_COMPARABLE_PERSONS and
                       evidence_sufficient_count >= MIN_EVIDENCE_SUFFICIENT_PERSONS),
        "comparability_rule": {
            "min_persons_scored": MIN_COMPARABLE_PERSONS,
            "min_evidence_sufficient": MIN_EVIDENCE_SUFFICIENT_PERSONS,
        },
        "mean_observed_days": round(statistics.fmean(coverage_days), 2) if coverage_days else None,
        "mean_valid_months": round(statistics.fmean(coverage_months), 2) if coverage_months else None,
        "mean_total_records": round(statistics.fmean(coverage_records), 2) if coverage_records else None,
        "mean_records_per_observed_day": round(statistics.fmean(coverage_rates), 2) if coverage_rates else None,
        "score_means": {
            d: round(statistics.fmean([c["scores"][d] for c in cards
                                       if isinstance(c["scores"].get(d), (int, float))]), 4)
            if any(isinstance(c["scores"].get(d), (int, float)) for c in cards) else None
            for d in SCORE_DIMENSIONS
        },
        "realism_indicator_means": {
            ind: round(statistics.fmean([
                c["realism_indicator_scores"][ind] for c in cards
                if isinstance(c["realism_indicator_scores"].get(ind), (int, float))
            ]), 4) if any(isinstance(c["realism_indicator_scores"].get(ind), (int, float))
                          for c in cards) else None
            for ind in REALISM_INDICATORS
        },
        "overall_mean": round(statistics.fmean([c["overall"] for c in cards
                                                if isinstance(c.get("overall"), (int, float))]), 4)
        if any(isinstance(c.get("overall"), (int, float)) for c in cards) else None,
    }
    return {
        "stats": stats,
        "persons": cards,
        "allowed_case_ids": {c["case_id"] for c in all_cases},
        "allowed_persons": {c["person"] for c in cards},
        "all_cases": all_cases,
    }


def _normalize_source_cases(raw, allowed_case_ids: set[str], allowed_persons: set[str],
                            fallback_cases: list[dict]) -> list[dict]:
    out, seen = [], set()
    for i, item in enumerate(_as_list(raw)):
        if not isinstance(item, dict):
            continue
        cid = _text(item.get("case_id") or item.get("id"))
        if cid not in allowed_case_ids:
            # Allow a case id without person prefix only when it uniquely maps.
            matches = [c for c in fallback_cases if c["case_id"] == cid
                       or c["case_id"].endswith(":" + cid)]
            if len(matches) == 1:
                cid = matches[0]["case_id"]
            else:
                continue
        if cid in seen:
            continue
        seen.add(cid)
        person = cid.split(":", 1)[0]
        desc = _clip(item.get("description"), 360)
        if not desc:
            continue
        raw_dim = _text(item.get("dimension") or item.get("type"))
        dim = _TYPE_ALIASES.get(raw_dim.lower(), _TYPE_ALIASES.get(raw_dim, "richness"))
        if dim not in ALL_DIMENSIONS:
            dim = "richness"
        out.append({
            "case_id": cid,
            "person": person,
            "dimension": dim,
            "description": desc,
            "why_representative": _clip(item.get("why_representative") or item.get("why"), 220),
            "evidence_refs": item.get("evidence_refs") or [],
        })
        if len(out) >= 5:
            break
    if not out:
        for c in fallback_cases[:5]:
            out.append(dict(c))
    return out


def _normalize_source_problem_list(raw, allowed_persons: set[str],
                                   allowed_types: tuple[str, ...], label: str,
                                   errors: list[str]) -> list[dict]:
    out, seen = [], set()
    for i, item in enumerate(_as_list(raw)):
        if not isinstance(item, dict):
            errors.append(f"{label}[{i}] not object")
            continue
        desc = _clip(item.get("description") or item.get("text"), 600)
        if not desc:
            errors.append(f"{label}[{i}] empty description")
            continue
        raw_type = _text(item.get("type"))
        typ = _PROBLEM_ALIASES.get(raw_type.lower(),
                                   _PROBLEM_ALIASES.get(raw_type, "other"))
        if typ not in allowed_types:
            errors.append(f"{label}[{i}] invalid type {raw_type!r} for this category")
            continue
        key = _dedupe_key(desc)
        if key in seen:
            continue
        seen.add(key)
        persons = [str(x) for x in _as_list(item.get("affected_persons"))
                   if str(x) in allowed_persons]
        out.append({
            "severity": _norm_severity(item.get("severity") or item.get("level")),
            "type": typ,
            "description": desc,
            "affected_persons": persons,
        })
    return _cap_sorted(out, 5, "severity")


def normalize_source_dossier(raw, allowed_case_ids: set[str], allowed_persons: set[str],
                             fallback_cases: list[dict]) -> tuple[dict | None, list[str]]:
    if not isinstance(raw, dict):
        return None, ["response is not a JSON object"]
    errors = []
    overview = _clip(raw.get("overview"), 1200)
    if not overview:
        errors.append("missing/empty overview")
    strengths, seen_s = [], set()
    allowed_dims = set(ALL_DIMENSIONS)
    for i, item in enumerate(_as_list(raw.get("signature_strengths"))):
        if not isinstance(item, dict):
            errors.append(f"signature_strengths[{i}] not object")
            continue
        raw_dim = _text(item.get("dimension") or item.get("type"))
        dim = _TYPE_ALIASES.get(raw_dim.lower(), _TYPE_ALIASES.get(raw_dim, ""))
        if dim not in allowed_dims:
            errors.append(f"signature_strengths[{i}] invalid dimension {raw_dim!r}")
            continue
        summary = _clip(item.get("summary"), 240)
        detail = _clip(item.get("detail") or item.get("reason"), 600)
        if not summary and not detail:
            errors.append(f"signature_strengths[{i}] empty")
            continue
        key = (dim, _dedupe_key(summary or detail))
        if key in seen_s:
            continue
        seen_s.add(key)
        case_ids = []
        for x in _as_list(item.get("case_ids")):
            cid = str(x)
            if cid in allowed_case_ids and cid not in case_ids:
                case_ids.append(cid)
        strengths.append({"dimension": dim, "summary": summary or detail[:120],
                          "detail": detail or summary, "case_ids": case_ids})
    strengths = strengths[:4]

    consistency_raw = raw.get("consistency_problems")
    other_raw = raw.get("other_problems")
    if consistency_raw is None and other_raw is None and raw.get("key_problems") is not None:
        legacy = _as_list(raw.get("key_problems"))
        consistency_raw = [p for p in legacy if isinstance(p, dict)
                           and _PROBLEM_ALIASES.get(_text(p.get("type")).lower(),
                           _PROBLEM_ALIASES.get(_text(p.get("type")), "other"))
                           in CONSISTENCY_PROBLEM_TYPES]
        other_raw = [p for p in legacy if isinstance(p, dict)
                     and p not in consistency_raw]
    consistency_problems = _normalize_source_problem_list(
        consistency_raw or [], allowed_persons, CONSISTENCY_PROBLEM_TYPES,
        "consistency_problems", errors)
    other_problems = _normalize_source_problem_list(
        other_raw or [], allowed_persons, OTHER_PROBLEM_TYPES,
        "other_problems", errors)
    cases = _normalize_source_cases(raw.get("representative_cases"),
                                    allowed_case_ids, allowed_persons, fallback_cases)
    dossier = {
        "overview": overview,
        "signature_strengths": strengths,
        "consistency_problems": consistency_problems,
        "other_problems": other_problems,
        "representative_cases": cases,
        "notable_patterns": _clip(raw.get("notable_patterns"), 800),
    }
    return dossier, errors

def evaluate_source_summary(client: Client, run_dir: Path, source: str,
                            people: list[str], args, log) -> dict:
    out_path = run_dir / "layers" / "source_dossiers" / f"{source}.json"
    if out_path.exists():
        obj = _load_json(out_path)
        if obj and obj.get("status") in ("ok", "ok_partial"):
            return {"status": "existing", "dossier": obj}
    payload = build_source_payload(run_dir, source, people)
    if payload is None:
        return {"status": "missing_year_reports",
                "error": "no scored year reports for source"}
    user_payload = {
        "source_profile": payload["stats"],
        "persons": payload["persons"],
    }
    user = _dumps(user_payload)
    allowed_cases = payload["allowed_case_ids"]
    allowed_persons = payload["allowed_persons"]
    fallback_cases = payload["all_cases"]
    validator = lambda raw: normalize_source_dossier(raw, allowed_cases, allowed_persons,
                                                       fallback_cases)
    normalized, status, call_meta = _call_validated(
        client, _SOURCE_SUMMARY_SYSTEM, user, validator, args.max_tokens, args.retries)
    if normalized is None or status in ("budget", "error", "invalid"):
        if status in ("budget", "error", "invalid"):
            log("source_summary_failed", source=source, status=status,
                error=call_meta.get("last_error") or call_meta.get("validation_errors"))
        return {"status": status, "error": call_meta}
    dossier = {
        "layer": "source",
        "source": source,
        "status": "ok_partial" if status == "ok_partial" else "ok",
        "stats": payload["stats"],
        "overview": normalized["overview"],
        "signature_strengths": normalized["signature_strengths"],
        "consistency_problems": normalized["consistency_problems"],
        "other_problems": normalized["other_problems"],
        "representative_cases": normalized["representative_cases"],
        "notable_patterns": normalized["notable_patterns"],
        "validation_errors": call_meta.get("validation_errors", []),
        "meta": _meta(client, status, call_meta),
    }
    save_json(out_path, dossier)
    return {"status": status, "dossier": dossier}


def _anonymized_dossier(dossier: dict, side: str) -> tuple[dict, set[str]]:
    allowed = set()
    def prefixed(cid: str) -> str:
        out = f"{side}:{cid}"
        allowed.add(out)
        return out
    cases = []
    for c in dossier.get("representative_cases") or []:
        cc = dict(c)
        cc["case_id"] = prefixed(c.get("case_id", ""))
        cases.append(cc)
    strengths = []
    for s in dossier.get("signature_strengths") or []:
        ss = dict(s)
        ss["case_ids"] = [prefixed(x) for x in s.get("case_ids") or []]
        strengths.append(ss)
    def clean_problems(key):
        out = []
        for p in dossier.get(key) or []:
            pp = dict(p)
            pp.pop("case_ids", None)
            out.append(pp)
        return out
    stats = {k: v for k, v in (dossier.get("stats") or {}).items()
             if k in ("persons_scored", "persons_total", "evidence_sufficient_count",
                      "comparable", "mean_observed_days", "mean_valid_months",
                      "mean_total_records", "mean_records_per_observed_day",
                      "realism_indicator_means")}
    return {
        "profile": stats,
        "overview": dossier.get("overview", ""),
        "signature_strengths": strengths,
        "consistency_problems": clean_problems("consistency_problems"),
        "other_problems": clean_problems("other_problems"),
        "representative_cases": cases,
        "notable_patterns": dossier.get("notable_patterns", ""),
    }, allowed


def build_source_compare_prompt(left: dict, right: dict) -> tuple[str, set[str]]:
    payload_a, allowed_a = _anonymized_dossier(left, "A")
    payload_b, allowed_b = _anonymized_dossier(right, "B")
    payload = {"A": payload_a, "B": payload_b}
    return _dumps(payload), allowed_a | allowed_b


def normalize_source_compare(raw, allowed_case_ids: set[str]) -> tuple[dict | None, list[str]]:
    if not isinstance(raw, dict) or not isinstance(raw.get("dimensions"), dict):
        return None, ["missing dimensions object"]
    errors = []
    dims = {}
    for dim in SCORE_DIMENSIONS:
        item = raw["dimensions"].get(dim)
        if not isinstance(item, dict):
            errors.append(f"missing dimension {dim}")
            dims[dim] = {"winner": "insufficient", "reason": "", "supporting_cases": []}
            continue
        winner = str(item.get("winner") or "").strip()
        if winner not in ("A", "B", "tie", "insufficient"):
            errors.append(f"{dim}: invalid winner {winner!r}")
            winner = "insufficient"
        reason = _clip(item.get("reason"), 700)
        support = []
        for x in _as_list(item.get("supporting_cases")):
            s = str(x)
            if s in allowed_case_ids and s not in support:
                support.append(s)
        if winner in ("A", "B"):
            if not any(s.startswith(winner + ":") for s in support):
                errors.append(f"{dim}: {winner} needs own-side case evidence")
                winner = "insufficient"
            if not reason:
                errors.append(f"{dim}: winner needs reason")
                winner = "insufficient"
        dims[dim] = {"winner": winner, "reason": reason, "supporting_cases": support}
    def str_list(name):
        return [_clip(x, 500) for x in _as_list(raw.get(name)) if _text(x)]
    return {
        "dimensions": dims,
        "a_advantages": str_list("a_advantages"),
        "b_advantages": str_list("b_advantages"),
        "case_comparisons": str_list("case_comparisons"),
        "summary": _clip(raw.get("summary"), 900),
    }, errors


def _dossier_comparable(dossier: dict) -> bool:
    stats = dossier.get("stats") or {}
    if isinstance(stats.get("comparable"), bool):
        return stats["comparable"]
    return (int(stats.get("persons_scored") or 0) >= MIN_COMPARABLE_PERSONS and
            int(stats.get("evidence_sufficient_count") or 0) >= MIN_EVIDENCE_SUFFICIENT_PERSONS)


def source_compare_pair(client: Client, run_dir: Path, pair_key: str,
                        left: str, right: str, args, log) -> dict:
    out_dir = run_dir / "layers" / "source_comparison" / "pairs"
    out_path = out_dir / f"{left}__{right}.json"
    d_left = _load_json(run_dir / "layers" / "source_dossiers" / f"{left}.json")
    d_right = _load_json(run_dir / "layers" / "source_dossiers" / f"{right}.json")
    if not d_left or not d_right:
        return {"status": "missing_source_dossier", "error": f"{left}/{right}"}
    left_ok, right_ok = _dossier_comparable(d_left), _dossier_comparable(d_right)
    if not (left_ok and right_ok):
        reason = (f"证据不足，不进入正式两两对比/BT：{left} comparable={left_ok}，"
                  f"{right} comparable={right_ok}；"
                  f"规则：至少 {MIN_COMPARABLE_PERSONS} 份有效年报告且至少 "
                  f"{MIN_EVIDENCE_SUFFICIENT_PERSONS} 份证据充分")
        dims = {dim: {
            "winners_by_order": [], "order_agreement": False, "canonical_winner": None,
            "reasons": [reason], "supporting_cases": [],
        } for dim in SCORE_DIMENSIONS}
        result = {
            "pair": pair_key, "sources": [left, right],
            "status": "excluded_insufficient", "dimensions": dims, "orders": [],
            "reason": reason,
        }
        save_json(out_path, result)
        log("source_compare_excluded", pair=pair_key, reason=reason)
        return {"status": "excluded_insufficient", "result": result}
    if out_path.exists():
        old = _load_json(out_path)
        if old and old.get("status") == "ok":
            return {"status": "existing", "result": old}
    orders = []
    for a, b, da, db in ((left, right, d_left, d_right), (right, left, d_right, d_left)):
        user, allowed = build_source_compare_prompt(da, db)
        validator = lambda raw: normalize_source_compare(raw, allowed)
        normalized, status, call_meta = _call_validated(
            client, _SOURCE_COMPARE_SYSTEM, user, validator,
            args.score_max_tokens, args.retries)
        orders.append({
            "order": [a, b],
            "status": status,
            "result": normalized,
            "validation_errors": call_meta.get("validation_errors", []),
            "meta": _meta(client, status, call_meta),
        })
        if normalized is None or status in ("budget", "error", "invalid"):
            log("source_compare_order_failed", pair=pair_key, order=[a, b],
                status=status, error=call_meta.get("last_error"))
            # Continue with the other order if possible; both are useful but
            # aggregation only counts agreement between two valid orders.
    valid = [o for o in orders if o["status"] in ("ok", "ok_partial") and o["result"]]
    dims = {}
    canonical_orders = []
    for o in valid:
        a, b = o["order"]
        mapping = {"A": a, "B": b, "tie": "tie", "insufficient": "insufficient"}
        canonical_orders.append({dim: mapping.get(o["result"]["dimensions"][dim]["winner"], "insufficient")
                                 for dim in SCORE_DIMENSIONS})
    for dim in SCORE_DIMENSIONS:
        winners = [co[dim] for co in canonical_orders]
        agree = len(winners) == 2 and winners[0] == winners[1] and winners[0] in (left, right, "tie")
        dims[dim] = {
            "winners_by_order": winners,
            "order_agreement": agree,
            "canonical_winner": winners[0] if agree else None,
            "reasons": [o["result"]["dimensions"][dim]["reason"] for o in valid],
            "supporting_cases": [o["result"]["dimensions"][dim]["supporting_cases"] for o in valid],
        }
    status = "ok" if len(valid) == 2 else ("ok_partial" if valid else "error")
    result = {
        "pair": pair_key,
        "sources": [left, right],
        "status": status,
        "dimensions": dims,
        "orders": orders,
    }
    save_json(out_path, result)
    return {"status": status, "result": result}
