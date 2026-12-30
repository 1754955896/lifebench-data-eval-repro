"""Recover missing episodes, validated activities and action vectors."""
import hashlib
import json
from collections import Counter

import numpy as np

from . import activities, review, sources
from .schema import dump


def extract_batch(client, batch):
    """Use five episodes per request and retry only the missing or invalid items."""
    found = {}

    def attempt(indices, feedback=""):
        payload = [dict(episode_id=str(j), **{k: batch[i][k] for k in
                        ("source", "text", "time", "intervals")})
                   for j, i in enumerate(indices, 1)]
        prompt = activities.PROMPT
        if feedback:
            prompt += ("\n上次输出校验失败：" + feedback[:200] +
                       "\n请严格按字段枚举、正确 activity_code/target_domain/behavior_mode 和逐字原文证据重写。")
        key = None
        try:
            reply, _, key = client.call_json(prompt, dump(payload), max_tokens=16384)
            items = reply["episodes"]
            if not isinstance(items, list):
                raise ValueError("Missing episode list")
        except (TypeError, KeyError, ValueError) as exc:
            if key:
                client.invalidate(key)
            return {i: str(exc) for i in indices}
        failures = {}
        for j, index in enumerate(indices, 1):
            try:
                item, = [x for x in items if isinstance(x, dict) and str(x.get("episode_id")) == str(j)]
                found[index], _ = activities.parse(item, batch[index])
            except (TypeError, ValueError, KeyError, OverflowError, AttributeError) as exc:
                failures[index] = str(exc)
        if key and len(failures) == len(indices):
            client.invalidate(key)
        return failures

    failures = attempt(range(len(batch)))
    for i, error in failures.items():
        for _ in range(2):
            retry = attempt([i], error)
            if not retry:
                break
            error = retry[i]
        if i not in found:
            raise ValueError(f"Extraction failed for {batch[i]['id']}: {error}")
    for i, row in enumerate(batch):
        for j, action in enumerate(found[i]):
            yield dict(action, episode_id=row["id"], activity_id=f"{row['id']}/{j}")


def write_rows(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as out:
        for row in records:
            out.write(dump(row) + "\n")
    tmp.replace(path)


def ensure_actions(client, directory, raw, name, uid, window):
    folder = directory / name / uid
    episodes = folder / "episodes.jsonl"
    actions = folder / "activities.jsonl"
    if not episodes.exists():
        if not raw:
            raise FileNotFoundError(
                f"Missing episodes for {name}/{uid}. Supply --raw-data or --longitudinal-archive.")
        print(f"Normalizing {name}/{uid}", flush=True)
        write_rows(episodes, sources.episodes(raw, name, window))
    records = review.read_jsonl(episodes)
    counts = Counter(ep["day"] for ep in records)
    if [counts[d] for d in range(1, 201)] != window["daily_counts"]:
        raise ValueError(f"Episode counts differ from the selected window for {name}/{uid}")
    if not actions.exists():
        print(f"Extracting activities for {name}/{uid}", flush=True)
        write_rows(actions, (item for i in range(0, len(records), 5)
                             for item in extract_batch(client, records[i:i+5])))
    return records, review.read_jsonl(actions)


def included(item):
    return (item.get("behavior_mode") not in {"digital_operation", "information_request", "intention"}
            and item.get("activity_type") == "primary" and item.get("status") == "occurred"
            and item.get("activity_source") == "explicit")


class Embeddings:
    def __init__(self, client, archive):
        self.client = client
        self.archive = archive
        self.known = {}

    def _load_archive(self):
        folder = self.archive / "metrics"
        keys = folder / "embedding_cache_qwen3_4b_1024/keys.json"
        path = folder / "action_vectors_qwen3_embedding_4b_1024.npz"
        if keys.exists() and path.exists():
            labels = json.loads(keys.read_bytes())
            with np.load(path, allow_pickle=False) as data:
                self.known.update(zip(labels, data["vectors"], strict=True))
        self.archive = None

    def encode(self, texts):
        if self.archive:
            self._load_archive()
        # Stable partitions allow interrupted runs to resume without re-embedding earlier actions.
        folder = self.client.cache / "embeddings"
        for i in range(0, len(texts), 32):
            batch = texts[i:i+32]
            if all(text in self.known for text in batch):
                continue
            key = hashlib.sha256(dump(batch).encode()).hexdigest()
            path = folder / (key + ".npy")
            if path.exists():
                vectors = np.load(path, allow_pickle=False)
            else:
                missing = [text for text in batch if text not in self.known]
                self.known.update(zip(missing, self.client.embed(missing), strict=True))
                vectors = np.stack([self.known[text] for text in batch])
                folder.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp.npy")
                np.save(tmp, vectors, allow_pickle=False)
                tmp.replace(path)
            self.known.update(zip(batch, vectors, strict=True))
        return np.stack([self.known[t] for t in texts])


def action_inputs(records, acts, embeddings):
    days = {r["id"]: r["day"] for r in records}
    keys = {}
    items = []
    for act in acts:
        if included(act):
            idx = keys.setdefault(act["action"].strip(), len(keys))
            items.append((days[act["episode_id"]], act["category"], act.get("subcategory") or "", idx))
    if not keys:
        raise ValueError("No eligible actions to evaluate")
    return items, embeddings.encode(list(keys))
