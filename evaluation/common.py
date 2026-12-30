import csv
import gzip
import json
from pathlib import Path
from statistics import fmean, stdev

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def summary(values):
    values = list(values)
    return {"mean": fmean(values), "sd": stdev(values) if len(values) > 1 else None}


def summarize(records):
    return {key: summary(row[key] for row in records) for key in records[0]}
