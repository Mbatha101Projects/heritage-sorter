"""
Measure how well the sorter did - with numbers you can put in a report.

Step 1  make a sample to check (random files, with the system's answers filled in):
    python tools/evaluate.py sample --n 50 --out eval_sample.csv

Step 2  open eval_sample.csv in Excel. For each row, correct the three "true_" columns
        (leave them as they are when the system was right). Save as CSV (UTF-8).

Step 3  score it:
    python tools/evaluate.py score eval_sample.csv

Prints accuracy for district, site and document type, how often automatically filed files
were fully right (precision), how many files went to a person, and the most common mix-ups.
Uses the database named in config.yaml (or HS_CONFIG=...).
"""
import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hs.config import Config  # noqa: E402
from hs.db import DB  # noqa: E402

FIELDS = ["id", "file_name", "status", "pred_district", "pred_site", "pred_type",
          "true_district", "true_site", "true_type", "score", "reason", "dest_path"]


def site_name(db, site_id):
    if not site_id:
        return ""
    row = db.con.execute("SELECT name FROM sites WHERE site_id=?", (site_id,)).fetchone()
    return row[0] if row and row[0] else site_id


def sample(a):
    cfg = Config()
    db = DB(cfg.database)
    rows = db.con.execute("SELECT id, file_name, status, district, site_id, doc_type, admin_category, score, "
                          "reason, dest_path FROM files WHERE status IN ('filed','review','unsorted')").fetchall()
    if not rows:
        sys.exit("No sorted files in the database yet. Run a sort first.")
    random.seed(a.seed)
    pick = random.sample(rows, min(a.n, len(rows)))
    with open(a.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        for fid, name, status, district, site, dtype, admin, score, reason, dest in pick:
            t = dtype or admin or ""
            s = site_name(db, site)
            w.writerow({"id": fid, "file_name": name, "status": status, "pred_district": district or "",
                        "pred_site": s, "pred_type": t, "true_district": district or "", "true_site": s,
                        "true_type": t, "score": round(score or 0, 2), "reason": reason or "",
                        "dest_path": dest or ""})
    print(f"Wrote {len(pick)} rows to {a.out}. Correct the true_ columns, then run:\n"
          f"  python tools/evaluate.py score {a.out}")


def norm(x):
    return " ".join(str(x or "").lower().replace("ё", "е").split())


def score(a):
    with open(a.file, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        sys.exit("Empty file.")
    n = len(rows)
    filed = [r for r in rows if r["status"] == "filed"]
    asked = [r for r in rows if r["status"] in ("review", "unsorted")]

    def acc(rs, field):
        rs = [r for r in rs if norm(r[f"true_{field}"]) or norm(r[f"pred_{field}"])]
        return sum(norm(r[f"pred_{field}"]) == norm(r[f"true_{field}"]) for r in rs), len(rs)

    def all_right(r):
        return all(norm(r[f"pred_{f}"]) == norm(r[f"true_{f}"]) for f in ("district", "site", "type"))

    print(f"\nChecked files: {n}")
    print(f"  filed automatically : {len(filed):4d}  ({len(filed) / n:.0%})")
    print(f"  sent to a person    : {len(asked):4d}  ({len(asked) / n:.0%})")
    print("\nAccuracy of automatically filed files")
    for f in ("district", "site", "type"):
        ok, tot = acc(filed, f)
        if tot:
            print(f"  {f:9s}: {ok}/{tot} = {ok / tot:.1%}")
    if filed:
        p = sum(all_right(r) for r in filed)
        print(f"  fully right (precision): {p}/{len(filed)} = {p / len(filed):.1%}")
    mix = Counter((r["pred_type"], r["true_type"]) for r in filed if norm(r["pred_type"]) != norm(r["true_type"]))
    if mix:
        print("\nMost common type mix-ups (system -> correct)")
        for (p, t), c in mix.most_common(8):
            print(f"  {c:3d} x  {p or '-'}  ->  {t or '-'}")
    print()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample", help="make a random sample to check by hand")
    s.add_argument("--n", type=int, default=50)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", default="eval_sample.csv")
    c = sub.add_parser("score", help="score a checked sample")
    c.add_argument("file")
    a = ap.parse_args()
    sample(a) if a.cmd == "sample" else score(a)


if __name__ == "__main__":
    main()
