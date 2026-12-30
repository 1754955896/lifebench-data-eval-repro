"""Lazy OpenAI-compatible transport for chat and embeddings."""
import hashlib
import json
import os
from urllib.request import Request, urlopen

import numpy as np

from .schema import dump


class Client:
    def __init__(self, cache, max_calls=None):
        self.cache = cache
        self.model = os.getenv("LLM_DEFAULT_MODEL", "deepseek-v4-flash")
        self.base = os.getenv("LLM_BASE_URL", "https://api.deepseek.com").rstrip("/")
        self.vector_model = os.getenv("VECTORIZE_MODEL", "Qwen/Qwen3-Embedding-4B")
        self.vector_base = os.getenv("VECTORIZE_BASE_URL", "").rstrip("/")
        self.max_calls = max_calls
        self.calls = 0

    def post(self, url, payload, key):
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise RuntimeError("Request limit reached. Resume with a larger --max-calls.")
        if not key:
            raise RuntimeError("Missing LLM_API_KEY or DEEPSEEK_API_KEY for generation")
        self.calls += 1
        req = Request(url, data=dump(payload).encode(), headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + key,
        })
        with urlopen(req, timeout=180) as response:
            return json.load(response)

    def call_json(self, system, user, max_tokens=16384):
        payload = dict(model=self.model, temperature=0, max_tokens=max_tokens,
                       response_format={"type": "json_object"},
                       messages=[dict(role="system", content=system), dict(role="user", content=user)])
        if self.model.startswith("deepseek-v4") and self.base.startswith("https://api.deepseek.com"):
            payload["thinking"] = {"type": "disabled"}
        key = hashlib.sha256((self.base + dump(payload)).encode()).hexdigest()
        # Cache individual responses too, so a failed reverse-order call never repeats the first.
        path = self.cache / "responses" / key[:2] / (key + ".json")
        if path.is_file():
            return json.loads(path.read_bytes()), "cached", key
        reply = self.post(self.base + "/chat/completions", payload,
                          os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY"))
        content = reply["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.split("```", 2)[1].removeprefix("json").strip()
        obj = json.loads(content)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(dump(obj), encoding="utf8")
        tmp.replace(path)
        return obj, "ok", key

    def invalidate(self, key):
        # Failed schema checks must be retryable on a later run.
        (self.cache / "responses" / key[:2] / (key + ".json")).unlink(missing_ok=True)

    def embed(self, texts):
        key = os.getenv("VECTORIZE_API_KEY")
        if not key or not self.vector_base:
            raise RuntimeError("Missing VECTORIZE_BASE_URL or VECTORIZE_API_KEY for new embeddings")
        body = dict(input=texts, model=self.vector_model, dimensions=1024, encoding_format="float")
        rows = sorted(self.post(self.vector_base + "/embeddings", body, key)["data"],
                      key=lambda x: x["index"])
        if [x["index"] for x in rows] != list(range(len(texts))):
            raise ValueError("Incomplete embedding response")
        matrix = np.asarray([x["embedding"] for x in rows], dtype=np.float32)
        if matrix.shape != (len(texts), 1024):
            raise ValueError("Expected 1024-dimensional vectors")
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or np.any(norms <= 0):
            raise ValueError("Invalid embedding")
        return matrix / norms
