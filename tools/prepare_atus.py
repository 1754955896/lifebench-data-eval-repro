"""Extract only the survey weights and five activity frequencies per ATUS diary."""
import argparse
import csv
import gzip
import io
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

CODES = {5: "work", 11: "eating", 7: "shopping", 13: "physical_activity", 12: "leisure"}


def rows(archive, name):
    with archive.open(name) as stream:
        yield from csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig"))


def extract(source, dest):
    with ZipFile(source) as archive:
        weights = {r["tucaseid"]: float(r["tufnwgtp"]) for r in rows(archive, "atussum.csv")
                   if 2013 <= int(r["tuyear"]) <= 2015}
        diaries = {key: Counter() for key in weights}
        codes = set()
        total = 0
        for r in rows(archive, "atusact.csv"):
            uid = r["tucaseid"]
            if uid in diaries:
                code = int(r["trcodep"])
                total += 1
                codes.add(code)
                diaries[uid][code // 10000] += 1
    print(len(diaries), total, len(codes))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(dest, "wt", encoding="utf8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["weight", *CODES.values()])
        for uid, counts in diaries.items():
            writer.writerow([weights[uid], *(counts[c] for c in CODES)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="american-time-use-survey.zip")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    extract(args.archive, args.output)
