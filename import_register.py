"""
STEP 2 - Build the site register (master list of heritage sites) from the official export.

  python import_register.py "D:\\data\\mkrf_export.csv"      (CSV, XLSX, JSON or JSON-lines from opendata.mkrf.ru)
  python import_register.py "D:\\data\\mkrf-opendata-export.pdf"   (PDF: best effort)
  python import_register.py FILE --region "Новгородская"    (keep only this region; default: from the region pack)

Writes data/sites.csv (adds to what is already there; nothing is deleted) and loads it into the system.
Columns are recognised automatically (Russian or English headers). Check the printed summary.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.config import Config  # noqa: E402

REGION = ""
REG_RE = re.compile(r"(?<!\d)\d{15}(?!\d)")
SYN = {
    "reg_number": ["regnumber", "reg_number", "регистрационный номер", "рег номер", "номер в реестре",
                   "регистрационный", "registrationnumber", "ensemble regnumber", "учетный номер", "номер в егрокн"],
    "name": ["general.name", "nativename", "наименование объекта", "наименование", "name", "объект", "title"],
    "address": ["fulladdress", "адрес объекта", "адрес", "местонахождение", "местоположение", "address"],
    "region": ["region.value", "регион", "субъект", "region"],
    "district": ["район", "муниципальный район", "муниципальный округ", "district", "округ"],
    "settlement": ["населенный пункт", "населённый пункт", "settlement"],
    "category": ["categorytype.value", "категория историко-культурного значения", "категория", "category",
                 "objecttype.value", "вид объекта"],
}


def flatten(obj, prefix=""):
    """{'data': {'general': {'name': 'X'}}} -> {'data.general.name': 'X'}"""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(flatten(v, f"{prefix}{k}."))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:3]):
            out.update(flatten(v, f"{prefix}{i}."))
    else:
        out[prefix.rstrip(".")] = obj
    return out


def pick(row, field):
    keys = {" ".join(str(k).lower().split()): k for k in row if k}   # headers may contain line breaks
    # exact header names first ("Район"), so "Номер по району" can't be taken for the district
    for syn in SYN[field]:
        for lk, k in keys.items():
            if lk == syn and row[k] not in (None, ""):
                return str(row[k]).strip()
    for syn in SYN[field]:
        for lk, k in keys.items():
            if lk.startswith("номер") and field not in ("reg_number",):
                continue
            if lk == syn or lk.endswith("." + syn) or (syn in lk and field != "name") or \
                    (field == "name" and lk.startswith(syn)):
                v = row[k]
                if v not in (None, ""):
                    return str(v).strip()
    if field == "name":
        for lk, k in keys.items():
            if lk.endswith("name") and "region" not in lk and "file" not in lk and row[k]:
                return str(row[k]).strip()
    return ""


def read_rows(path):
    ext = path.suffix.lower()
    if ext == ".csv":
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig", errors="ignore") if raw[:3] == b"\xef\xbb\xbf" else None
        if text is None:
            for enc in ("utf-8", "cp1251"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t")
        return list(csv.DictReader(text.splitlines(), dialect=dialect))
    if ext in (".xlsx", ".xlsm"):
        import openpyxl
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
        rows = [[int(v) if isinstance(v, float) and v.is_integer() else v for v in r]
                for r in ws.iter_rows(values_only=True)]
        # the header row is the first one that mentions a registration number or a name (title rows may sit above)
        hi = next((i for i, r in enumerate(rows[:15])
                   if any(re.search(r"регистрац|наименован|regnumber|name", str(v or ""), re.I) for v in r)), 0)
        header = [str(h or "").strip() for h in rows[hi]]
        return [dict(zip(header, r)) for r in rows[hi + 1:]]
    if ext in (".json", ".jsonl", ".ndjson"):
        text = path.read_text(encoding="utf-8-sig")
        try:
            data = json.loads(text)
            items = data if isinstance(data, list) else data.get("data") or data.get("items") or [data]
        except json.JSONDecodeError:
            items = [json.loads(l) for l in text.splitlines() if l.strip()]
        return [flatten(it) for it in items]
    if ext == ".pdf":
        return pdf_rows(path)
    sys.exit(f"Unsupported file type {ext}")


def pdf_rows(path):
    """Best effort for a PDF listing: each 15-digit number + the text around it."""
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        text = "\n".join(p.get_text() for p in fitz.open(str(path)))
    except ImportError:
        from pypdf import PdfReader
        text = "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    rows = []
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, line in enumerate(lines):
        for reg in REG_RE.findall(line):
            context = " ".join(lines[max(0, i - 2):i + 4])
            rest = REG_RE.sub("", context)
            addr = ""
            m = re.search(re.escape(REGION) + r"\s+обл[^\n]{0,120}", rest) if REGION else None
            if m:
                addr = m.group(0)
            name = (rest.split(REGION)[0] if REGION else rest).strip(" ,.;")[:200]
            rows.append({"reg_number": reg, "name": name, "address": addr, "region": REGION})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--region", default=None, help="region name as in the register (default: region pack)")
    ap.add_argument("--fresh", action="store_true", help="empty data/sites.csv first (start the register again)")
    a = ap.parse_args()
    cfg = Config()
    global REGION
    REGION = (cfg.region or {}).get("register_region", "")
    prefix = str((cfg.region or {}).get("register_number_prefix", ""))
    if a.region is None:
        a.region = REGION
    out = cfg.sites_file
    if a.fresh and out.exists():
        out.replace(out.with_suffix(".csv.bak"))
        print(f"Started a fresh register (old one saved as {out.with_suffix('.csv.bak').name})")
    rows = read_rows(Path(a.file))
    print(f"Read {len(rows)} rows. Columns seen: {list(rows[0].keys())[:12] if rows else []}")
    from hs.places import Places
    places = Places(cfg)
    existing, seen = set(), set()
    if out.exists():
        for r in csv.DictReader(open(out, encoding="utf-8-sig")):
            if r.get("reg_number"):
                existing.add(r["reg_number"])
            seen.add((r.get("name", "").strip().lower(), r.get("address", "").strip().lower()))
    new_rows, skipped_region = [], 0
    for r in rows:
        reg = REG_RE.search(pick(r, "reg_number") or "")
        reg = reg.group(0) if reg else ""
        name, addr = pick(r, "name"), pick(r, "address")
        region = pick(r, "region")
        if a.region and region and a.region.lower()[:6] not in region.lower():
            skipped_region += 1
            continue
        if a.region and not region and reg and prefix and not reg.startswith(prefix) \
                and a.region.lower()[:6] not in addr.lower():
            skipped_region += 1   # federal register numbers start with the region's code (53 = Novgorod)
            continue
        if not (name or reg) or (reg and reg in existing):
            continue
        if not reg and (name.lower(), addr.lower()) in seen:     # no number: same name + address = same site
            continue
        existing.add(reg)
        seen.add((name.lower(), addr.lower()))
        new_rows.append({"site_id": f"R{reg}" if reg else "", "reg_number": reg, "name": name, "address": addr,
                         "settlement": pick(r, "settlement"),
                         # "Батецкий" / "Батецкий муниципальный район" -> "Батецкий район" (one folder per district)
                         "district": places.canon_district(pick(r, "district")) or pick(r, "district"),
                         "category": pick(r, "category"),
                         "aliases": str(r.get("aliases") or r.get("синонимы") or "").strip()})
    write_header = not out.exists() or out.stat().st_size < 10
    with open(out, "a", encoding="utf-8-sig" if write_header else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["site_id", "reg_number", "name", "address", "settlement", "district",
                                          "category", "aliases"])
        if write_header:
            w.writeheader()
        w.writerows(new_rows)
    print(f"Added {len(new_rows)} sites to {out}  (skipped {skipped_region} from other regions)")
    for r in new_rows[:5]:
        print(f"  {r['reg_number']}  {r['name'][:50]}  |  {r['address'][:60]}")
    from hs.pipeline import Engine
    e = Engine(use_ai=False, verbose=False)
    print(f"Register now holds {len(e.registry.sites)} sites. "
          f"Without a district: {sum(1 for s in e.registry.sites.values() if not s['district'])}")


if __name__ == "__main__":
    main()
