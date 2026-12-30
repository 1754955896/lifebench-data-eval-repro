"""Optional tokenizer audit using the authors' full input files."""
import argparse
import json
from pathlib import Path

import tiktoken


def count_users(root):
    codec = tiktoken.get_encoding("cl100k_base")

    def count(path):
        value = json.loads(path.read_bytes())
        return len(codec.encode(json.dumps(value, ensure_ascii=False)))

    rows = {}
    for path in sorted(root.glob("*/persona.json")):
        files = sorted((path.parent / "phone_data").glob("*.json"))
        if len(files) != 9:
            raise ValueError(f"Expected nine phone files for {path.parent.name}")
        rows[path.parent.name] = {
            "persona": count(path),
            "phone": {p.stem: count(p) for p in files},
        }
    if len(rows) != 10:
        raise ValueError("Expected the ten LifeBench personas")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Path to lifebench_10people")
    args = parser.parse_args()
    print(json.dumps(count_users(args.root), indent=2))
