"""
Check and correct what the system thinks each folder name means.

  python folder_roles.py --import                 read your corrections from output/folder_roles.csv
  python folder_roles.py --set "Коллегии" topic admin:Regulations_NPA
  python folder_roles.py --set "Белоусов" person "Белоусов"
  python folder_roles.py --list                   show all known folder roles

Roles: district | settlement | site | person | topic | generic
  district/settlement value = district name, e.g. "Валдайский район"
  topic value = site:<type folder> or admin:<category folder>  (see data/categories.yaml)
  site value  = a site_id from the register, or new:<name or address>
A person's correction always wins and applies to every folder with that name.
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402
from hs.roles import key_of  # noqa: E402

VALID = {"district", "settlement", "site", "person", "topic", "generic", "unknown"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--import", dest="imp", action="store_true")
    ap.add_argument("--set", nargs="+", metavar=("NAME", "ROLE"))
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    e = Engine(use_ai=False, verbose=False)
    if a.imp:
        f = e.cfg.database.parent / "folder_roles.csv"
        changed = 0
        for row in csv.DictReader(open(f, encoding="utf-8-sig")):
            role, value = row["role"].strip(), row["value"].strip()
            if role not in VALID:
                print(f"  ! unknown role '{role}' for {row['folder_name']} - skipped")
                continue
            cur = e.db.one("SELECT role, value, source FROM folder_roles WHERE path=?", (key_of(row["folder_name"]),))
            if not cur or cur["role"] != role or (cur["value"] or "") != value:
                e.roles.set_role(row["folder_name"], role, value, source="human", why="corrected in folder_roles.csv")
                changed += 1
        print(f"Saved {changed} correction(s). They apply to every folder with the same name.")
    elif a.set:
        name, role = a.set[0], a.set[1]
        value = a.set[2] if len(a.set) > 2 else ""
        if role not in VALID:
            sys.exit(f"role must be one of {sorted(VALID)}")
        e.roles.set_role(name, role, value, source="human")
        print(f"'{name}' -> {role} {value}")
    elif a.list:
        for r in e.db.q("SELECT * FROM folder_roles ORDER BY role, name"):
            print(f"{r['name'][:45]:45} {r['role']:10} {str(r['value'])[:35]:35} ({r['source']})")
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
