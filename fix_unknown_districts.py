"""Give a district to sites sitting in _District_Unknown, and move their folders there.

Uses, in order:
  1. the street: the region pack's streets.csv + streets learned from the register ("Большая Московская" -> Великий Новгород)
  2. the files themselves: if 80% of the site's files came from folders that other files placed in one district
Run after importing a bigger register or adding streets/villages to data/*.csv:
    python fix_unknown_districts.py            (shows what it would do)
    python fix_unknown_districts.py --apply    (does it)
Stop the sorting first (Ctrl+C) - both write to the same database.
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.actions import Actions  # noqa: E402
from hs.pipeline import Engine  # noqa: E402

apply = "--apply" in sys.argv
e = Engine(use_ai=False, verbose=False)
act = Actions(e)
reg, places = e.registry, e.places
fixed = left = 0
for s in list(reg.sites.values()):
    if s.get("district"):
        continue
    town, district, why = s.get("settlement", ""), "", ""
    if town:
        district, why = places.district_of_settlement(town), f"town {town}"
    if not district and s.get("address"):
        parsed = places.parse_full_address(s["address"])
        t = reg.town_for_street(s["address"].rsplit(" ", 1)[0]) or reg.town_for_street(parsed.get("street", ""))
        if t:
            town, district, why = t, places.district_of_settlement(t) or places.canon_district(t), f"street -> {t}"
    if not district:
        folders = [Path(r["source_rel"] or "").parent.as_posix() for r in
                   e.db.q("SELECT source_rel FROM files WHERE site_id=?", (s["site_id"],))]
        votes = Counter(d for f in folders if f not in ("", ".") for d in [e.brain.folder_majority_district(f)] if d)
        if votes:
            district, n = votes.most_common(1)[0]
            why = f"{n} of its files came from folders filed under {district}"
    label = reg.folder_name(s)
    if not district:
        left += 1
        continue
    fixed += 1
    print(f"{label:45s} -> {district}  ({why})")
    if apply:
        old_dir = e.mover.site_dir(s["site_id"])
        kw = {"district": district}
        if town and not s.get("settlement"):
            kw["settlement"] = town
            if s.get("address") and town not in s["address"]:
                kw["address"] = f"{town}, {s['address']}"
        reg.update_site(s["site_id"], **kw)
        act._relocate(old_dir, e.mover.site_dir(s["site_id"]))
print(f"\n{fixed} site(s) {'moved' if apply else 'can be moved'}; {left} still without a district.")
if fixed and not apply:
    print("Run again with --apply to move them.")
if apply:
    from hs.report import write_outputs
    write_outputs(e)
e.close()
