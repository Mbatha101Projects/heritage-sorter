"""
STEP 1 - Inventory: list EVERYTHING in the archive without changing or downloading anything.

  python inventory.py --folder "D:\\Copy_of_archive"          (a local/downloaded copy)
  python inventory.py --folder "D:\\Copy_of_archive" --hash   (also fingerprints files -> finds exact duplicates; slower)
  python inventory.py --yandex "https://disk.yandex.ru/d/XXXX" (a public Yandex Disk link, read-only)

Writes (in output/):
  inventory.csv      one row per file: path, folder, name, type, size, fingerprint
  folder_roles.csv   every folder name with the system's guess of what it is (district/site/person/topic...)
                     -> check it, fix the 'role'/'value' columns if wrong, then: python folder_roles.py --import
and prints a summary: file count, types, junk, duplicates, top-level folders.
The link is only used on THIS computer. Nothing is uploaded anywhere.
"""
import argparse
import csv
import hashlib
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.config import Config  # noqa: E402

API = "https://cloud-api.yandex.net/v1/disk/public/resources"


def walk_local(root, do_hash):
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for f in sorted(filenames):
            p = Path(dirpath) / f
            try:
                st = p.stat()
            except OSError:
                continue
            sha = ""
            if do_hash:
                h = hashlib.sha256()
                with open(p, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                sha = h.hexdigest()
            yield {"rel_path": str(p.relative_to(root)).replace("\\", "/"), "size": st.st_size, "sha256": sha,
                   "md5": "", "modified": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))}


def walk_yandex(public_url):
    session = requests.Session()
    stack = ["/"]
    while stack:
        path = stack.pop()
        offset = 0
        while True:
            for attempt in range(6):
                try:
                    r = session.get(API, params={"public_key": public_url, "path": path, "limit": 200,
                                                 "offset": offset}, timeout=60)
                    if r.status_code in (429, 500, 502, 503):
                        time.sleep(2 ** attempt)
                        continue
                    r.raise_for_status()
                    break
                except requests.RequestException as e:
                    if attempt == 5:
                        print(f"  ! could not read {path}: {e}")
                        r = None
                        break
                    time.sleep(2 ** attempt)
            if r is None:
                break
            data = r.json()
            items = data.get("_embedded", {}).get("items", [])
            for it in items:
                if it.get("type") == "dir":
                    stack.append(it["path"])
                else:
                    yield {"rel_path": it["path"].lstrip("/"), "size": it.get("size", 0),
                           "sha256": it.get("sha256", ""), "md5": it.get("md5", ""),
                           "modified": (it.get("modified") or "")[:16].replace("T", " ")}
            total = data.get("_embedded", {}).get("total", 0)
            offset += len(items)
            if not items or offset >= total:
                break
            time.sleep(0.2)
        print(f"  listed {path}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--folder")
    src.add_argument("--yandex")
    ap.add_argument("--hash", action="store_true", help="fingerprint local files (finds exact duplicates)")
    ap.add_argument("--ai", action="store_true", help="let the local AI guess roles of unknown folder names")
    args = ap.parse_args()

    cfg = Config()
    cfg.ensure_dirs()
    out_dir = cfg.database.parent
    rows = []
    gen = walk_local(args.folder, args.hash) if args.folder else walk_yandex(args.yandex)
    for i, row in enumerate(gen, 1):
        p = Path(row["rel_path"])
        row["folder"] = str(p.parent).replace("\\", "/") if str(p.parent) != "." else ""
        row["name"] = p.name
        row["ext"] = p.suffix.lower()
        rows.append(row)
        if i % 2000 == 0:
            print(f"  {i} files...", flush=True)

    inv = out_dir / "inventory.csv"
    with open(inv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["rel_path", "folder", "name", "ext", "size", "sha256", "md5", "modified"])
        w.writeheader()
        w.writerows(rows)

    # ---------- summary ----------
    from hs.pipeline import Engine
    engine = Engine(cfg, use_ai=args.ai, verbose=False)
    total_size = sum(int(r["size"] or 0) for r in rows)
    junk = [r for r in rows if engine.is_junk(r["name"]) or int(r["size"] or 0) == 0]
    exts = Counter(r["ext"] or "(none)" for r in rows)
    dup_groups = defaultdict(list)
    for r in rows:
        key = r["sha256"] or r["md5"]
        if key:
            dup_groups[key].append(r["rel_path"])
    dups = {k: v for k, v in dup_groups.items() if len(v) > 1}
    if not dups:  # no fingerprints: same name + size is a strong hint
        by_ns = defaultdict(list)
        for r in rows:
            by_ns[(r["name"].lower(), r["size"])].append(r["rel_path"])
        dups = {k: v for k, v in by_ns.items() if len(v) > 1}

    print("\n" + "=" * 70)
    print(f"Files: {len(rows)}   Total size: {total_size / 1e9:.2f} GB")
    print(f"Junk/system files (Office lock files etc.): {len(junk)}")
    print(f"Groups of likely duplicates: {len(dups)} ({sum(len(v) - 1 for v in dups.values())} extra copies)")
    print("File types:", ", ".join(f"{e} {n}" for e, n in exts.most_common(15)))

    # folder roles for every folder name
    folder_files = Counter()
    folder_children = defaultdict(set)
    for r in rows:
        parts = r["rel_path"].split("/")[:-1]
        for i, part in enumerate(parts):
            folder_files["/".join(parts[:i + 1])] += 1
            nxt = parts[i + 1] if i + 1 < len(parts) else r["name"]
            folder_children["/".join(parts[:i + 1])].add(nxt)
    roles_out = out_dir / "folder_roles.csv"
    role_counts = Counter()
    seen = {}
    with open(roles_out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["folder_path", "folder_name", "level", "files_inside", "role", "value", "confidence", "why",
                    "examples_inside"])
        for path in sorted(folder_files, key=lambda p: (p.count("/"), p)):
            name = path.split("/")[-1]
            kids = sorted(folder_children[path])[:8]
            res = seen.get(name) or engine.roles.classify(name, kids, allow_ai=args.ai)
            seen[name] = res
            level = path.count("/") + 1
            if level == 1:
                role_counts[res["role"]] += 1
            w.writerow([path, name, level, folder_files[path], res["role"], res["value"],
                        round(res["confidence"], 2), res["why"], "; ".join(kids)])
    print("\nTop-level folders by guessed role:", dict(role_counts))
    top = [p for p in folder_files if "/" not in p]
    print(f"\n{len(top)} top-level folders (first 40):")
    for p in sorted(top)[:40]:
        r = seen[p]
        print(f"  {p[:45]:45} {folder_files[p]:6} files   {r['role']:10} {r['value'][:30]}")
    print(f"\nWrote {inv}\nWrote {roles_out}  <- check the 'role' column; fix wrong ones; "
          f"then run: python folder_roles.py --import")


if __name__ == "__main__":
    main()
