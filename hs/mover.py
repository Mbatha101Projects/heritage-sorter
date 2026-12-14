"""Builds destination folders and copies/moves files there safely (never overwrites)."""
import hashlib
import os
import shutil
from pathlib import Path

from .textutil import safe_folder_name, normalise


class Mover:
    def __init__(self, cfg, registry):
        self.cfg, self.registry = cfg, registry
        self.root = cfg.archive

    def site_dir(self, site_id, district=""):
        site = self.registry.get(site_id)
        if not site:
            return None
        district = site.get("district") or district or self.cfg.name("unknown_district")
        base = self.root / safe_folder_name(district)
        town = (site.get("settlement") or "").strip()
        if self.cfg.beh.get("settlement_level", True) and town and normalise(town) != normalise(district):
            base = base / safe_folder_name(town)          # District / Village or town / Site
        return base / self.registry.folder_name(site)

    def dest_dir(self, d, folder_parts, group=None):
        n = self.cfg.name
        rel = [safe_folder_name(p) for p in folder_parts]
        if d.status == "review":
            return self.root.joinpath(n("review"), *rel)
        if d.status == "unsorted":
            if getattr(d, "not_related", False):
                return self.root.joinpath(n("unsorted"), self.cfg.names.get("not_related", "_Not_related"), *rel)
            return self.root.joinpath(n("unsorted"), *rel)
        if d.kind == "site":
            base = self.site_dir(d.site_id, d.district)
            if base is None:
                return self.root.joinpath(n("review"), *rel)
            path = base / safe_folder_name(d.doc_type or "99_Other")
            return path / safe_folder_name(group) if group else path
        if d.kind == "district":
            path = self.root / safe_folder_name(d.district) / n("district_general") / safe_folder_name(d.doc_type or "99_Other")
            return path / safe_folder_name(group) if group else path
        if d.kind == "admin":
            cat = next((c for c in self.cfg.admin_categories if c["folder"] == d.admin_category), None)
            path = self.root / n("administrative") / safe_folder_name(d.admin_category or "Other_Administrative")
            sub = (cat or {}).get("subfolder", "none")
            value = {"person": d.person, "organisation": d.organisation, "year": d.year}.get(sub, "")
            return path / safe_folder_name(value) if value else path
        return self.root.joinpath(n("unsorted"), *rel)

    def duplicate_dir(self, folder_parts):
        return self.root.joinpath(self.cfg.name("duplicates"), *[safe_folder_name(p) for p in folder_parts])

    @staticmethod
    def unique(dest_dir, name):
        dest = dest_dir / name
        stem, suf = Path(name).stem, Path(name).suffix
        i = 1
        while dest.exists():
            dest = dest_dir / f"{stem} ({i}){suf}"
            i += 1
        return dest

    def fit(self, dest_dir, name):
        """Windows breaks on paths over ~260 characters. Shorten long folder names, then the file name
        (keeping its start, its extension and a 5-letter code so names stay unique). The full original
        name stays in the database / dashboard."""
        if len(str(dest_dir / name)) <= MAX_PATH:
            return dest_dir, name
        try:
            parts = dest_dir.relative_to(self.root).parts
            dest_dir = self.root.joinpath(*[safe_folder_name(p, 40) for p in parts])
        except ValueError:
            pass
        if len(str(dest_dir / name)) > MAX_PATH:
            stem, suf = Path(name).stem, Path(name).suffix
            room = MAX_PATH - len(str(dest_dir)) - 1 - len(suf) - 6
            code = hashlib.sha1(name.encode("utf-8")).hexdigest()[:5]
            name = f"{stem[:max(room, 15)].rstrip(' .')}~{code}{suf}"
        return dest_dir, name

    def place(self, src, dest_dir, mode="copy"):
        """Copy or move src into dest_dir. Signature files (.sig) travel with their document."""
        src = Path(src)
        dest_dir, name = self.fit(dest_dir, src.name)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = self.unique(dest_dir, name)
        (shutil.copy2 if mode == "copy" else shutil.move)(_long(src), _long(dest))
        for comp in companions(src):
            if comp.exists():
                cdest = dest_dir / (dest.name + comp.name[len(src.name):]) if comp.name.startswith(src.name) \
                    else self.unique(dest_dir, comp.name)
                (shutil.copy2 if mode == "copy" else shutil.move)(_long(comp), _long(cdest))
        return dest



MAX_PATH = 240          # stay safely under Windows' 260-character limit
LONG_PREFIX = "\\\\?\\"   # the Windows long-path prefix


def _long(p):
    """On Windows, the long-path prefix lets Python read and write paths over 260 characters
    (needed for long SOURCE paths copied from Yandex Disk)."""
    s = str(Path(p).resolve()) if not Path(p).is_absolute() else str(p)
    if os.name == "nt" and len(s) >= 250 and not s.startswith(LONG_PREFIX):
        return LONG_PREFIX + "UNC\\" + s[2:] if s.startswith("\\\\") else LONG_PREFIX + s
    return s


def companions(path):
    """Files that belong to a document: 'report.pdf.sig', 'report.sig'."""
    path = Path(path)
    return [path.with_name(path.name + ".sig"), path.with_suffix(".sig")] if path.suffix.lower() != ".sig" else []


def is_companion(path):
    """A .sig file whose document sits next to it is handled together with that document."""
    path = Path(path)
    if path.suffix.lower() != ".sig":
        return False
    parent_doc = path.with_suffix("")          # report.pdf.sig -> report.pdf
    if parent_doc.suffix and parent_doc.exists():
        return True
    return any(p.exists() for p in path.parent.glob(path.stem + ".*") if p.suffix.lower() != ".sig")
