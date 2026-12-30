"""Optional full-history counts for the two external benchmarks in Table 1."""
import argparse
import json
from pathlib import Path

import tiktoken


def compact(rows):
    return "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)


def dynamic(root, count):
    for path in sorted(root.glob("*/task_packs.json")):
        pack = json.loads(path.read_bytes())
        logs = json.loads(path.with_name("app_log_large.json").read_bytes())
        checkpoints = pack["checkpoints"]
        if len(logs) != pack["source_total_app_logs"] or len(checkpoints) != pack["total_checkpoints"]:
            raise ValueError(f"Incomplete history or checkpoints in {path}")
        items = sum(len(group["items"]) for cp in checkpoints
                    for group in cp["rq3_apply_service_qa"]["keys"].values())
        yield [items, count(compact(logs))]


def rhelm(root, count):
    for path in sorted((root / "QA_final").glob("low_score_qa_*_all_validated.jsonl")):
        user = path.name.removeprefix("low_score_qa_").removesuffix("_all_validated.jsonl")
        questions = sum(1 for s in path.read_bytes().splitlines() if s.strip())
        sessions = sorted((root / "conversations" / user).glob("*.json"))
        emails = sorted((root / "emails" / user).glob("*.txt"))
        docs = sorted(f for f in (root / "attachments" / user).rglob("*")
                      if f.suffix in {".md", ".html"})
        if not all((questions, sessions, emails, docs)):
            raise ValueError(f"Missing RHELM data for {user}")
        turns = ({k: turn[k] for k in ("timestamp", "user", "assistant")}
                 for f in sessions for turn in json.loads(f.read_bytes())["conversation"])
        tokens = count(compact(turns)) + sum(count(f.read_text(encoding="utf-8"))
                                             for f in emails + docs)
        yield [questions, tokens]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Directory containing DynamicMem and RHELM")
    args = parser.parse_args()
    encoding = tiktoken.get_encoding("o200k_base")

    def count(text):
        return len(encoding.encode_ordinary(text))

    result = {}
    for name, read in (("DynamicMem", dynamic), ("RHELM", rhelm)):
        result[name] = list(read(args.root / name, count))
        if len(result[name]) != 10:
            raise ValueError(f"Expected 10 users in {name}")
    print(json.dumps(result, indent=2))
