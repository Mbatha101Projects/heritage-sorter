"""
Simple review in the terminal (if the web screen isn't available):  python review_cli.py
Goes through files in Review/Unsorted and lets you file each one.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.actions import Actions  # noqa: E402
from hs.pipeline import Engine  # noqa: E402

e = Engine(use_ai=False, verbose=False)
act = Actions(e)
rows = e.db.q("SELECT * FROM files WHERE status IN ('review','unsorted') ORDER BY id")
print(f"{len(rows)} file(s) waiting.\n")
for r in rows:
    print("=" * 70)
    print(f"{r['file_name']}\n  from: {r['source_rel']}\n  why:  {r['reason']}")
    sugg = [s for s in (r["site_id"], r["second_site"]) if s and e.registry.get(s)]
    for i, sid in enumerate(sugg, 1):
        s = e.registry.get(sid)
        print(f"  {i}. site: {s['name']}  ({s['district']})")
    print("  s. search site   a. administrative   d. district general   n. new site   Enter = skip   q = quit")
    c = input("> ").strip().lower()
    try:
        if c == "q":
            break
        if c.isdigit() and 1 <= int(c) <= len(sugg):
            print("  ->", act.file_to_site(r["id"], sugg[int(c) - 1]))
        elif c == "s":
            hits = e.registry.find_by_names(input("  site name/words: "), min_score=0.5, limit=9)
            for i, (s, sc) in enumerate(hits, 1):
                print(f"   {i}. {s['name']} ({s['district']}) {sc:.2f}")
            k = input("  number: ").strip()
            if k.isdigit() and 1 <= int(k) <= len(hits):
                print("  ->", act.file_to_site(r["id"], hits[int(k) - 1][0]["site_id"]))
        elif c == "a":
            for i, cat in enumerate(e.cfg.admin_folders, 1):
                print(f"   {i}. {cat}")
            k = input("  number: ").strip()
            if k.isdigit():
                print("  ->", act.file_to_admin(r["id"], e.cfg.admin_folders[int(k) - 1]))
        elif c == "d":
            for i, dn in enumerate(e.places.district_names, 1):
                print(f"   {i}. {dn}")
            k = input("  number: ").strip()
            if k.isdigit():
                print("  ->", act.file_to_district(r["id"], e.places.district_names[int(k) - 1]))
        elif c == "n":
            name = input("  site name: ").strip()
            addr = input("  address (optional): ").strip()
            for i, dn in enumerate(e.places.district_names, 1):
                print(f"   {i}. {dn}")
            k = input("  district number: ").strip()
            dist = e.places.district_names[int(k) - 1] if k.isdigit() else ""
            dest, site = act.file_to_new_site(r["id"], name, addr, district=dist)
            print("  ->", dest)
    except Exception as ex:
        print(f"  ! {ex}")
