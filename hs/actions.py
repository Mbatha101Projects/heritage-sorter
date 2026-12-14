"""Things a PERSON does in the review screen. Every action is logged, and the system
learns from it so the same situation is handled automatically next time."""
import json
import shutil
from pathlib import Path

from .brain import Decision
from .db import now
from .roles import key_of


class Actions:
    def __init__(self, engine):
        self.e = engine
        self.db, self.registry, self.mover, self.roles, self.cfg = \
            engine.db, engine.registry, engine.mover, engine.roles, engine.cfg

    def _file(self, file_id):
        r = self.db.one("SELECT * FROM files WHERE id=?", (file_id,))
        if not r:
            raise ValueError(f"file {file_id} not found")
        return dict(r)

    def _move(self, f, dest_dir, note):
        src = Path(f["dest_path"])
        if not src.exists():
            raise FileNotFoundError(f"{src} is no longer there")
        dest = self.mover.place(src, dest_dir, "move")
        self.db.log_move(f["id"], "human_move", src, dest, note)
        return dest

    # ---------- re-filing ----------
    def file_to_site(self, file_id, site_id, doc_type=None, learn_folders=True):
        f = self._file(file_id)
        site = self.registry.get(site_id)
        d = Decision(kind="site", status="filed", site_id=site_id, district=site.get("district", ""),
                     doc_type=doc_type or f.get("doc_type") or "99_Other")
        dest = self._move(f, self.mover.dest_dir(d, []), f"to site {site_id}")
        self.db.update_file(file_id, status="filed", kind="site", site_id=site_id, district=d.district,
                            doc_type=d.doc_type, dest_path=str(dest), human=1,
                            reason=(f["reason"] or "") + " | filed by a person")
        if learn_folders:
            self._learn_from_folders(f, "site", site_id)
        if doc_type and doc_type != f.get("doc_type"):
            self.e.brain.learn_words(f["file_name"], "type", doc_type)
        return dest

    def file_to_admin(self, file_id, category, person="", organisation="", year=""):
        f = self._file(file_id)
        d = Decision(kind="admin", status="filed", admin_category=category, person=person or f.get("person") or "",
                     organisation=organisation or f.get("organisation") or "", year=year or f.get("year") or "")
        dest = self._move(f, self.mover.dest_dir(d, []), f"to admin {category}")
        self.db.update_file(file_id, status="filed", kind="admin", site_id="", admin_category=category,
                            person=d.person, organisation=d.organisation, year=d.year, dest_path=str(dest),
                            human=1, reason=(f["reason"] or "") + " | filed by a person")
        if category != f.get("admin_category"):
            self.e.brain.learn_words(f["file_name"], "admin", category)
        return dest

    def file_to_district(self, file_id, district, doc_type=None, learn_folders=True):
        f = self._file(file_id)
        d = Decision(kind="district", status="filed", district=district,
                     doc_type=doc_type or f.get("doc_type") or "99_Other")
        dest = self._move(f, self.mover.dest_dir(d, []), f"to district {district}")
        self.db.update_file(file_id, status="filed", kind="district", site_id="", district=district,
                            doc_type=d.doc_type, dest_path=str(dest), human=1,
                            reason=(f["reason"] or "") + " | filed by a person")
        if learn_folders:
            self._learn_from_folders(f, "district", district)
        return dest

    def file_to_new_site(self, file_id, name, address="", settlement="", district="", doc_type=None):
        site = self.registry.create_site(name=name, address=address, settlement=settlement,
                                         district=district, source="human", status="confirmed")
        return self.file_to_site(file_id, site["site_id"], doc_type), site

    def _learn_from_folders(self, f, role, value):
        """If the file sat in folders the rules couldn't read, remember what they mean."""
        parts = (f.get("source_rel") or "").split("/")[:-1]
        for part in reversed(parts):
            r = self.roles.classify(part, allow_ai=False)
            if r["role"] in ("unknown",):
                self.roles.set_role(part, role, value, source="human",
                                    why=f"learned when a person filed '{f['file_name']}'")
                break
            if r["role"] in ("site", "district", "settlement", "person"):
                break

    # ---------- sites ----------
    def confirm_site(self, site_id, name=None, district=None, address=None):
        site = self.registry.get(site_id)
        old_dir = self.mover.site_dir(site_id)
        kw = {"status": "confirmed"}
        if name:
            kw["name"] = name
        if district:
            kw["district"] = district
        if address is not None:
            kw["address"] = address
        self.registry.update_site(site_id, **kw)
        new_dir = self.mover.site_dir(site_id)
        self._relocate(old_dir, new_dir)
        return new_dir

    def merge_sites(self, from_id, into_id):
        """Two folders turned out to be the same site: move everything into one."""
        src, dst = self.registry.get(from_id), self.registry.get(into_id)
        src_dir, dst_dir = self.mover.site_dir(from_id), self.mover.site_dir(into_id)
        for n in src["names"]:
            self.registry.add_alias(into_id, n)
        self._relocate(src_dir, dst_dir)
        self.db.run("UPDATE files SET site_id=? WHERE site_id=?", (into_id, from_id))
        self.db.run("UPDATE sites SET status='merged', merged_into=? WHERE site_id=?", (into_id, from_id))
        self.registry.reload()
        return dst_dir

    def _relocate(self, old_dir, new_dir):
        if not old_dir or not new_dir or old_dir == new_dir or not old_dir.exists():
            return
        for p in sorted(old_dir.rglob("*")):
            if p.is_file():
                target_dir = new_dir / p.parent.relative_to(old_dir)
                dest = self.mover.place(p, target_dir, "move")
                self.db.run("UPDATE files SET dest_path=? WHERE dest_path=?", (str(dest), str(p)))
        shutil.rmtree(old_dir, ignore_errors=True)
        parent = old_dir.parent
        try:
            parent.rmdir()   # district folder left empty
        except OSError:
            pass

    # ---------- folders ----------
    def set_folder_role(self, folder_name, role, value=""):
        self.roles.set_role(folder_name, role, value, source="human")

    # ---------- undo ----------
    def undo_last_move(self, file_id):
        m = self.db.one("SELECT * FROM moves WHERE file_id=? AND action='human_move' ORDER BY id DESC LIMIT 1",
                        (file_id,))
        if not m:
            return None
        src, back = Path(m["to_path"]), Path(m["from_path"])
        if not src.exists():
            return None
        back.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(back))
        self.db.update_file(file_id, dest_path=str(back))
        self.db.log_move(file_id, "undo", src, back)
        return back
