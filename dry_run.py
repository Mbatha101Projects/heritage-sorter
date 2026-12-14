"""
STEP 2b - Dry run: see where EVERY file WOULD go, using names and folders only. Nothing is moved,
nothing is created. Takes seconds even for thousands of files.

  python dry_run.py                         uses output/inventory.csv (from inventory.py)
  python dry_run.py --folder "D:\\Copy"      scans a folder directly
  python dry_run.py --ai                    also ask the local AI about unclear names (slow)

Writes output/dry_run_results.csv (open in Excel, sort/filter by 'outcome') and prints a summary.
Use it to find missing aliases, wrong folder roles and categories BEFORE the real run.
"""
import argparse
import csv
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402
from hs.textutil import safe_folder_name  # noqa: E402


def would_go(e, d, parts):
    n = e.cfg.name
    if d.status in ("review", "unsorted"):
        return "/".join([n("review" if d.status == "review" else "unsorted")] + parts)
    if d.kind == "site":
        if d.site_id.startswith("new:"):
            return f"{d.district or n('unknown_district')}/{safe_folder_name(d.site_id[4:])} [NEW]/{d.doc_type}"
        return str(e.mover.dest_dir(d, parts).relative_to(e.cfg.archive)).replace("\\", "/")
    return str(e.mover.dest_dir(d, parts).relative_to(e.cfg.archive)).replace("\\", "/")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inventory")
    ap.add_argument("--folder")
    ap.add_argument("--ai", action="store_true")
    a = ap.parse_args()
    e = Engine(use_ai=a.ai, verbose=False)
    items = []
    if a.folder:
        root = Path(a.folder)
        for dp, dn, fn in os.walk(root):
            for f in fn:
                items.append(str((Path(dp) / f).relative_to(root)).replace("\\", "/"))
    else:
        inv = Path(a.inventory) if a.inventory else e.cfg.database.parent / "inventory.csv"
        if not inv.exists():
            sys.exit(f"{inv} not found - run inventory.py first, or use --folder")
        items = [r["rel_path"] for r in csv.DictReader(open(inv, encoding="utf-8-sig"))]
    all_paths = set(items)
    out = e.cfg.database.parent / "dry_run_results.csv"
    counts, dests = Counter(), Counter()
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["original_path", "outcome", "would_go_to", "district", "site", "doc_type_or_category",
                    "score", "reason"])
        for i, rel in enumerate(items, 1):
            parts = rel.split("/")
            name, folders = parts[-1], parts[:-1]
            if name.lower().endswith(".sig") and (rel[:-4] in all_paths or
                                                   any(p.startswith(rel[:-4] + ".") for p in all_paths if p != rel)):
                counts["signature (goes with its document)"] += 1
                continue
            if e.is_junk(name):
                counts["skipped (system file)"] += 1
                w.writerow([rel, "skipped", "", "", "", "", "", "system/temporary file"])
                continue
            d = e.brain.decide(name, folders, path=None, allow_text=False, allow_ai=a.ai, dry=True)
            outcome = f"{d.kind}/{d.status}" if d.status == "filed" else d.status
            counts[outcome] += 1
            dest = would_go(e, d, folders)
            dests["/".join(dest.split("/")[:2])] += 1
            site = e.registry.get(d.site_id) if d.site_id and not d.site_id.startswith("new:") else None
            site_label = (site or {}).get("name") or (d.site_id[4:] + " [NEW]" if d.site_id.startswith("new:") else "")
            w.writerow([rel, outcome, dest, d.district, site_label,
                        d.doc_type if d.kind in ("site", "district") else d.admin_category, round(d.score, 2), d.reason])
            if i % 2000 == 0:
                print(f"  {i} files...", flush=True)
    total = sum(counts.values()) or 1
    print(f"\nChecked {sum(counts.values())} files (names and folders only):")
    for k, v in counts.most_common():
        print(f"  {k:28} {v:6}  ({v / total:.0%})")
    print("\nMost common destinations:")
    for k, v in dests.most_common(15):
        print(f"  {k[:60]:60} {v}")
    print(f"\nDetails: {out}  (nothing was moved)")
    print("Tip: filter 'outcome' = unsorted/review to see what needs aliases, folder roles or the AI.")


if __name__ == "__main__":
    main()
