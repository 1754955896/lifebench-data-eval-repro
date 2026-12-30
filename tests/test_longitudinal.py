"""Offline integration tests. No external model credentials or datasets are needed."""
from collections import Counter
from contextlib import redirect_stdout
from datetime import date, timedelta
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from evaluation import longitudinal
from evaluation.common import DATA, load
from evaluation.longitudinal_pipeline import activities, prompts, review, sources
from evaluation.longitudinal_pipeline.client import Client
from evaluation.longitudinal_pipeline.pipeline import Pipeline


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf8")


def fixture(root):
    members = {}
    dates = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(200)]
    logs = {}
    for i in range(5):
        uid = f"p{i+1:02d}"
        members[uid] = dict(person=uid, start=dates[0], daily_counts=[1]*200)
        events = [dict(date=[day + " 07:00:00至" + day + " 07:30:00"],
                       name="run", description=f"Morning run {uid}") for day in dates]
        write(root / "lifebench/lifebench_10people" / uid / "daily_event.json", events)
        logs[uid] = {"history": [{"logs": [dict(timestamp=day + " 07:00:00",
                                              content=f"Morning run {uid}") for day in dates]}]}
    write(root / "persona_simulation/mempal/data_synthesis_v2/data/input.json", logs)
    write(root / "panel.json", {"LifeBench": members, "Mem-PAL": members})


def mock_chat(system, user, max_tokens):
    if system == activities.PROMPT:
        act = dict(action="Morning run", activity_code="running", raw_subcategory="running",
                   behavior_mode="direct_behavior", target_domain="physical_activity",
                   activity_type="primary", concurrent_with=None, status="occurred",
                   activity_source="explicit", location_type="park", social_context="alone",
                   participants=[], start_time=None, end_time=None, start_source="unknown",
                   end_source="unknown", duration_min=None, duration_source="unknown",
                   time_bucket="morning", evidence_spans=["Morning run"])
        obj = dict(episodes=[dict(episode_id=r["episode_id"], activities=[act],
                                  local_evaluation={}) for r in json.loads(user)])
    elif system in (prompts._WEEK_SYSTEM, prompts._MONTH_SYSTEM, prompts._YEAR_SYSTEM):
        obj = dict(overview="Running", strengths=[], problems=[], representative_cases=[],
                   realism_indicators={}, plot_summary={"main_events": "Morning run"})
    elif system == prompts._SCORE_SYSTEM:
        scores = {dim: dict(score=8, reason="Evidence", evidence_months=["M01"])
                  for dim in review.SCORE_DIMENSIONS}
        scores["realism"]["indicators"] = {k: {"score": 8, "reason": "Evidence"}
                                             for k in review.REALISM_INDICATORS}
        obj = dict(annual_scoring=scores, confidence="high", evidence_sufficient=True,
                   summary="Consistent")
    elif system == prompts._SOURCE_SUMMARY_SYSTEM:
        obj = {"overview": "A cohort"}
    elif system == prompts._SOURCE_COMPARE_SYSTEM:
        obj = {"dimensions": {dim: {"winner": "tie", "reason": "Similar", "supporting_cases": []}
                              for dim in review.SCORE_DIMENSIONS}}
    else:
        raise AssertionError("Unexpected prompt")
    return obj, "ok", "fixture"


class PipelineTests(unittest.TestCase):
    def test_bundled_judgments_require_no_raw_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            inputs = DATA / "longitudinal"
            pipe = Pipeline(inputs, Path(tmp), max_calls=0)
            self.assertEqual(pipe.judgments(), load(inputs / "judgments.json"))
            self.assertFalse(pipe.cache.exists())

    def test_two_other_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stamp = "2025-01-01 10:00:00"
            meta = dict(person="user", start=stamp[:10], daily_counts=[1] + [0]*199)
            ext = root / "persona_simulation"
            write(ext / "DynamicMem/user/app_log_large.json", [
                dict(timestamp=stamp, api_name="SendMessage", request=dict(message="hi", extra="ignore"))])
            write(ext / "RHELM/conversations/user/session.json", {"conversation": [
                dict(timestamp=stamp, user="hi", assistant="hello")]})
            windows = sources.build_windows(root, {"DynamicMem": {"p01": "user"}})
            self.assertEqual(windows["DynamicMem"]["p01"], meta)
            row, = sources.episodes(root, "DynamicMem", meta)
            self.assertEqual(json.loads(row["text"]), {"api": "SendMessage", "message": "hi"})
            self.assertEqual(sources.episodes(root, "RHELM", meta)[0]["text"], "hi")

    def test_cold_run_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            fixture(root)
            with patch.object(Client, "call_json", side_effect=mock_chat) as chat, \
                    patch.object(Client, "embed", return_value=np.eye(1, 1024, dtype=np.float32)):
                data = longitudinal.run(inputs=root, output=root, raw=root)
                calls = Counter(call.args[0] for call in chat.call_args_list)
                self.assertEqual(calls[activities.PROMPT], 400)
                self.assertEqual(calls[prompts._WEEK_SYSTEM], 290)
                self.assertEqual(calls[prompts._MONTH_SYSTEM], 70)
                self.assertEqual(calls[prompts._YEAR_SYSTEM], 10)
                self.assertEqual(calls[prompts._SCORE_SYSTEM], 10)
                self.assertEqual(calls[prompts._SOURCE_SUMMARY_SYSTEM], 2)
                self.assertEqual(calls[prompts._SOURCE_COMPARE_SYSTEM], 2)
            self.assertEqual(data["datasets"]["LifeBench"]["judgments"]["pair_mean"], 5.5)
            cached = longitudinal.run(inputs=root, output=root, max_calls=0)
            self.assertEqual(data, cached)
            pipe = Pipeline(root, root, max_calls=0)
            # Removing a score must not trigger new activity extraction or report generation.
            (pipe.cache / "judgments.json").unlink()
            (pipe.cache / "layers/LifeBench/p01/year/Y01.scoring.json").unlink()
            with patch.object(Client, "call_json", side_effect=mock_chat) as chat:
                self.assertEqual(pipe.judgments()["direct"]["LifeBench"]["p01"][1], 8)
                self.assertEqual(chat.call_count, 1)
                self.assertEqual(chat.call_args.args[0], prompts._SCORE_SYSTEM)

    def test_reuse_weeks_without_raw_data(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            pipe = Pipeline(DATA / "longitudinal", root, max_calls=0)
            folder = pipe.cache / "layers/LifeBench/p01"
            for week in range(1, 30):
                code = f"W{week:02d}"
                write(folder / "week" / f"{code}.json",
                      dict(layer="week", period=code, status="ok", overview="A week",
                           coverage={}, strengths=[], problems=[], plot_summary={}))
            with patch.object(Client, "call_json", side_effect=mock_chat) as chat:
                pipe.year("LifeBench", "p01")
                calls = Counter(call.args[0] for call in chat.call_args_list)
                self.assertEqual(calls, {prompts._MONTH_SYSTEM: 7, prompts._YEAR_SYSTEM: 1})
                pipe.year("LifeBench", "p01")
                self.assertEqual(chat.call_count, 8)

    def test_request_limit_is_enforced_before_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "limit reached"):
                Client(Path(tmp), max_calls=0).call_json("system", "user")
