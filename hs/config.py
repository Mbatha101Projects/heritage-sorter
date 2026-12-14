"""Loads config.yaml, the document categories in data/ and the region pack in regions/<name>/."""
import csv
import os
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"


def _path(p):
    path = Path(str(p))
    return path if path.is_absolute() else (BASE / path)


class Config:
    def __init__(self, file=None):
        # HS_CONFIG lets the demo use its own settings without touching the real ones
        file = Path(file) if file else BASE / os.environ.get("HS_CONFIG", "config.yaml")
        if not file.is_absolute():
            file = BASE / file
        self.file = file
        self.raw = yaml.safe_load(file.read_text(encoding="utf-8"))
        p = self.raw["paths"]
        self.archive = _path(p["archive"])
        self.inbox = _path(p["inbox"])
        self.work = _path(p["work"])
        self.preview = _path(p["preview"])
        self.database = _path(p["database"])
        self.sites_file = _path(p.get("sites_file", "data/sites.csv"))
        # region pack: districts, towns, streets, abbreviations of ONE region (regions/novgorod by default)
        self.region_dir = _path(self.raw.get("region", "regions/novgorod"))
        rfile = self.region_dir / "region.yaml"
        self.region = yaml.safe_load(rfile.read_text(encoding="utf-8")) if rfile.exists() else {}
        # AI answers + OCR text, kept OUTSIDE output/ so a fresh re-sort doesn't have to redo the slow work
        self.cache = _path(p.get("cache", "cache"))
        self.ai = self.raw.get("ai", {})
        self.text = self.raw.get("text", {})
        self.ocr = self.raw.get("ocr", {})
        self.th = self.raw.get("thresholds", {})
        self.beh = self.raw.get("behaviour", {})
        self.names = self.raw.get("names", {})
        self.stopwords = {w.lower().replace("ё", "е") for w in self.raw.get("stopwords", [])}
        self.junk_patterns = self.raw.get("junk_patterns", [])
        cats = yaml.safe_load((DATA / "categories.yaml").read_text(encoding="utf-8"))
        self.site_types = cats["site_doc_types"]
        self.admin_categories = cats["admin_categories"]
        self.districts = self._csv("districts.csv")
        self.settlements = self._csv("settlements.csv")

    def _csv(self, name):
        f = self.region_dir / name
        if not f.exists():
            return []
        with open(f, encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))

    def region_file(self, name):
        return self.region_dir / name

    def name(self, key):
        return self.names.get(key, key)

    def ensure_dirs(self):
        for d in (self.archive, self.inbox, self.work, self.preview, self.database.parent, self.cache):
            d.mkdir(parents=True, exist_ok=True)

    @property
    def site_type_folders(self):
        return [t["folder"] for t in self.site_types]

    @property
    def admin_folders(self):
        return [c["folder"] for c in self.admin_categories]
