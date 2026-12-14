"""The engine: ties everything together for one file, a folder tree, or the Inbox."""
import fnmatch
import os
import time
from datetime import datetime
from pathlib import Path

from .ai import AIClient
from .brain import Brain, Decision
from .config import Config
from .db import DB
from .extractor import Extractor, ARCHIVE_EXT
from .hashing import sha256, image_hashes, distance, IMAGE_EXT
from .mover import Mover, is_companion
from .places import Places
from .registry import Registry
from .roles import Roles

ICONS = {"filed": "FILED", "review": "REVIEW", "unsorted": "UNSORTED", "duplicate": "DUPLICATE", "skipped": "SKIPPED"}


class Engine:
    def __init__(self, cfg=None, use_ai=True, verbose=True):
        self.cfg = cfg or Config()
        self.cfg.ensure_dirs()
        self.verbose = verbose
        self.db = DB(self.cfg.database)
        self.places = Places(self.cfg)
        self.registry = Registry(self.cfg, self.db, self.places)
        self.ai = AIClient(self.cfg) if use_ai and self.cfg.ai.get("backend", "none") != "none" else None
        self.roles = Roles(self.cfg, self.db, self.places, self.registry, self.ai)
        self.extractor = Extractor(self.cfg)
        self.brain = Brain(self.cfg, self.places, self.registry, self.roles, self.extractor, self.ai)
        self.mover = Mover(self.cfg, self.registry)
        self._dhashes = [(r["dhash"], r["file_id"]) for r in self.db.q("SELECT dhash, file_id FROM hashes WHERE dhash IS NOT NULL")]
        self.stats = {}
        self._last_refresh = 0.0
        self._total, self._seen = 0, 0

    def close(self):
        """Release the database file (Windows can't delete open files)."""
        try:
            self.db.con.close()
        except Exception:
            pass

    def log(self, msg):
        if self.verbose:
            print(msg, flush=True)

    def is_junk(self, name):
        return any(fnmatch.fnmatch(name.lower(), p.lower()) for p in self.cfg.junk_patterns) or name.startswith("~$")

    # ---------- one file ----------
    def process_file(self, path, root, mode="copy", batch="", decision=None, group=None, folder_parts=None,
                     allow_ai=True):
        self.wait_if_paused()
        self._seen += 1
        path, root = Path(path), Path(root)
        if folder_parts is None:
            folder_parts = list(path.relative_to(root).parent.parts)
        rel = "/".join(list(folder_parts) + [path.name])
        stat = path.stat()
        base = dict(batch=batch, source_path=str(path), source_rel=rel, src_size=stat.st_size,
                    src_mtime=stat.st_mtime, file_name=path.name, ext=path.suffix.lower())
        if mode == "copy" and self.db.already_done(path, stat.st_size, stat.st_mtime):
            self._count("already done")
            n = self.stats["already done"]
            if n == 1 or n % 200 == 0:
                print(f"   {self.progress()}(skipping files sorted in an earlier run: {n} so far)", flush=True)
            return None
        if self.is_junk(path.name) or stat.st_size == 0:
            self.db.add_file(**base, status="skipped", kind="none", reason="system/temporary file (not a document)")
            self._count("skipped")
            if mode == "move":
                try:
                    path.unlink()
                except OSError:
                    pass
            return "skipped"
        if is_companion(path):
            return None   # travels with its document

        sha = sha256(path)
        # exact copy of something already sorted
        dup = self.db.one("SELECT file_id FROM hashes WHERE sha256=?", (sha,))
        pixel = dh = None
        if not dup and path.suffix.lower() in IMAGE_EXT:
            pixel, dh = image_hashes(path)
            if pixel:
                dup = self.db.one("SELECT file_id FROM hashes WHERE pixel_hash=?", (pixel,))
        if dup:
            orig = self.db.one("SELECT file_name, dest_path FROM files WHERE id=?", (dup["file_id"],))
            dest = self.mover.place(path, self.mover.duplicate_dir(folder_parts), mode)
            fid = self.db.add_file(**base, sha256=sha, status="duplicate", kind="none", dest_path=str(dest),
                                   duplicate_of=dup["file_id"],
                                   reason=f"same content as {orig['file_name'] if orig else 'an earlier file'}")
            self.db.log_move(fid, "duplicate", path, dest)
            self._count("duplicate")
            self.log(f"{self.progress()}[DUPLICATE] {rel}  ->  {self.cfg.name('duplicates')}")
            return "duplicate"

        # archives: unpack and sort what's inside
        if path.suffix.lower() in ARCHIVE_EXT:
            return self._process_archive(path, root, folder_parts, mode, batch, base, sha)

        similar = None
        if dh:
            for other, fid in self._dhashes:
                if distance(dh, other) <= int(self.cfg.beh.get("near_duplicate_distance", 5)):
                    similar = fid
                    break

        d = decision or self.brain.decide(path.name, folder_parts, path=path, sha=sha,
                                          allow_ai=allow_ai)
        dest_dir = self.mover.dest_dir(d, folder_parts, group)
        dest = self.mover.place(path, dest_dir, mode)
        extra = []
        if d.status == "filed" and d.kind == "site" and d.site_ids and self.cfg.beh.get("multi_site", "copy") == "copy":
            for sid in d.site_ids:
                sdir = self.mover.site_dir(sid, d.district)
                if sdir:
                    extra.append(str(self.mover.place(dest, sdir / (d.doc_type or "99_Other"), "copy")))
        fid = self.db.add_file(**base, sha256=sha, status=d.status, kind=d.kind, site_id=d.site_id,
                               site_ids=d.site_ids, district=d.district, doc_type=d.doc_type,
                               admin_category=d.admin_category, person=d.person, organisation=d.organisation,
                               year=d.year, score=round(d.score, 2), second_site=d.second_site,
                               second_score=round(d.second_score, 2), reason=d.reason, read_method=d.read_method,
                               ai_used=int(d.ai_used), summary=d.summary, dest_path=str(dest), extra_paths=extra,
                               similar_to=similar, group_name=group, new_site=int(d.new_site))
        self.db.run("INSERT OR IGNORE INTO hashes VALUES(?,?,?,?)", (sha, pixel, dh, fid))
        if dh:
            self._dhashes.append((dh, fid))
        self.db.log_move(fid, mode, path, dest)
        self._count(d.status)
        where = dest.parent.relative_to(self.cfg.archive)
        self.log(f"{self.progress()}[{ICONS[d.status]}] {rel}  ->  {where}  ({d.reason}; score {d.score:.2f}"
                 f"{'; AI' if d.ai_used else ''})")
        return d.status

    def _process_archive(self, path, root, folder_parts, mode, batch, base, sha):
        target = self.cfg.work / "unpacked" / f"{sha[:8]}_{path.stem}"
        ok, note = self.extractor.unpack(path, target)
        keep_dir = self.cfg.archive / "_Unpacked_archives"
        dest = self.mover.place(path, keep_dir.joinpath(*folder_parts), mode)
        fid = self.db.add_file(**base, sha256=sha, status="filed" if ok else "unsorted", kind="archive",
                               dest_path=str(dest), reason=("unpacked; contents sorted separately" if ok
                                                            else f"archive not unpacked: {note}"))
        self.db.run("INSERT OR IGNORE INTO hashes VALUES(?,?,?,?)", (sha, None, None, fid))
        self.log(f"[ARCHIVE] {base['source_rel']} -> {'unpacked' if ok else note}")
        if ok:
            self.process_tree(target, target, mode="move", batch=batch,
                              prefix=list(folder_parts) + [path.stem])
        return "archive"

    # ---------- folder trees ----------
    def process_tree(self, start, root, mode="copy", batch="", prefix=(), allow_ai=True):
        """Sort everything under `start`, showing "[n / total]" progress in the terminal."""
        top = not self._total
        if top:
            self._total = sum(len(fs) for _d, _s, fs in os.walk(start))
            self._seen = 0
            print(f"{self._total} files to go through in {Path(start).name}", flush=True)
        try:
            return self._process_tree(start, root, mode, batch, prefix, allow_ai)
        finally:
            if top:
                self._total = 0

    def progress(self):
        return f"[{self._seen}/{self._total}] " if self._total else ""

    def _process_tree(self, start, root, mode="copy", batch="", prefix=(), allow_ai=True):
        """Sort everything under `start`. Folder names (relative to root, after prefix) are the context."""
        start, root = Path(start), Path(root)
        batch = batch or datetime.now().strftime("%Y%m%d_%H%M%S")
        photo_min = float(self.cfg.beh.get("photo_set_min_share", 0.8))
        photo_files = int(self.cfg.beh.get("photo_set_min_files", 3))
        for dirpath, dirnames, filenames in os.walk(start):
            dirnames.sort()
            dirpath = Path(dirpath)
            parts = list(prefix) + list(dirpath.relative_to(root).parts)
            files = sorted(f for f in filenames if not self.is_junk(f))
            junk = [f for f in filenames if self.is_junk(f)]
            for j in junk:
                self.process_file(dirpath / j, root, mode, batch, folder_parts=parts)
            if not files:
                continue

            def kids(i, base=root, parts=parts):
                p = base.joinpath(*parts[len(prefix):i + 1]) if i >= len(prefix) else None
                try:
                    return sorted(os.listdir(p))[:15] if p and p.is_dir() else []
                except OSError:
                    return []
            ctx = self.roles.context(parts, kids)
            images = [f for f in files if Path(f).suffix.lower() in IMAGE_EXT]
            if parts and len(images) >= photo_files and len(images) / len(files) >= photo_min:
                if mode == "copy" and all(self._done(dirpath / f) for f in files):
                    for f in files:          # sorted in an earlier run: don't ask the AI about this folder again
                        self.process_file(dirpath / f, root, mode, batch, folder_parts=parts)
                    continue
                self._photo_set(dirpath, root, parts, images, files, ctx, mode, batch, allow_ai)
                continue
            for f in files:
                try:
                    self.process_file(dirpath / f, root, mode, batch, folder_parts=parts, allow_ai=allow_ai)
                except Exception as e:
                    self._count("errors")
                    self.log(f"[ERROR] {'/'.join(parts + [f])}: {type(e).__name__}: {e}")
        if mode == "move":
            remove_empty_dirs(start, keep=root if start == root else None)
        return self.stats

    def _photo_set(self, dirpath, root, parts, images, files, ctx, mode, batch, allow_ai):
        """A folder of photos of one place: decided ONCE from its folder names, moved as a set."""
        folder = parts[-1]
        # the AI only sees folder names here, so ask it only when the photo folder's name is unknown
        last_role = ctx["chain"][-1][1] if ctx.get("chain") else "unknown"
        d = self.brain.decide(folder + ".jpg", parts, ctx=ctx, allow_text=False,
                              allow_ai=allow_ai and last_role == "unknown")
        if d.kind == "admin":   # photos are never 'administrative': let a person decide
            d.kind, d.status, d.admin_category = "none", "unsorted", ""
            d.reasons.insert(0, "photos with no site or district in their folder names")
        d.doc_type = self.cfg.name("photos")
        d.reasons.append(f"photo set of {len(images)} images decided together")
        self.log(f"[PHOTO SET] {'/'.join(parts)}: {len(images)} images -> {d.kind}/{d.status}")
        group = folder if d.status == "filed" else None
        for f in files:
            try:
                if f in images:
                    self.process_file(dirpath / f, root, mode, batch, decision=d, group=group, folder_parts=parts)
                else:
                    self.process_file(dirpath / f, root, mode, batch, folder_parts=parts, allow_ai=allow_ai)
            except Exception as e:
                self._count("errors")
                self.log(f"[ERROR] {'/'.join(parts + [f])}: {type(e).__name__}: {e}")

    # ---------- inbox ----------
    def process_inbox_item(self, item):
        item = Path(item)
        mode = self.cfg.beh.get("inbox_mode", "move")
        batch = "inbox_" + datetime.now().strftime("%Y%m%d")
        if item.is_dir():
            self.process_tree(item, self.cfg.inbox, mode=mode, batch=batch)
            remove_empty_dirs(item)
        elif item.exists():
            self.process_file(item, self.cfg.inbox, mode=mode, batch=batch)

    def _done(self, path):
        try:
            st = path.stat()
        except OSError:
            return False
        return self.db.already_done(path, st.st_size, st.st_mtime)

    # ---------- pause / resume ----------
    @property
    def pause_flag(self):
        return self.cfg.database.parent / "PAUSE"

    def wait_if_paused(self):
        """If output/PAUSE exists, wait (between files) until it is deleted. Works for bulk runs and the watcher."""
        if not self.pause_flag.exists():
            return
        print("\n[PAUSED] after the last file. Run 'resume_sorting.bat' (or delete output\\PAUSE) to continue.",
              flush=True)
        self._last_refresh = 0.0
        self.refresh_dashboard()
        while self.pause_flag.exists():
            time.sleep(2)
        print("[RESUMED]\n", flush=True)
        self._last_refresh = 0.0

    def _count(self, key):
        self.stats[key] = self.stats.get(key, 0) + 1
        self.refresh_dashboard()

    def refresh_dashboard(self, every=10):
        """Rewrite dashboard.html at most every 10 s WHILE sorting, so an open dashboard follows along
        (it reloads itself every 5 s). Before, it was only rewritten after a whole run or Inbox item."""
        now = time.time()
        if now - self._last_refresh < every:
            return
        self._last_refresh = now
        try:
            from .report import write_outputs
            write_outputs(self, live=True)
        except Exception as ex:          # never let the dashboard stop the sorting
            self.log(f"(dashboard not refreshed: {type(ex).__name__}: {ex})")


def remove_empty_dirs(top, keep=None):
    top = Path(top)
    if not top.exists():
        return
    for dirpath, dirnames, filenames in sorted(os.walk(top, topdown=False), key=lambda x: -len(x[0])):
        p = Path(dirpath)
        if keep and p == Path(keep):
            continue
        try:
            p.rmdir()
        except OSError:
            pass
