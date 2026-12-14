"""
Heritage Archive - local control centre.

Serves the UI (ui/HeritageArchive.html) at http://127.0.0.1:8765 and lets it run everything that
used to need .bat files: sort an archive, pause/resume/stop, start/stop the Inbox watcher, file
review documents, import the register, open files and folders, check the system.

It listens ONLY on this computer (127.0.0.1): nothing is reachable from the network, and no document
leaves the computer. Start it with Start_Heritage_Archive.bat.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)

from hs.config import Config  # noqa: E402

PORT = int(os.environ.get("HS_PORT", "8765"))
UI = HERE / "ui" / "HeritageArchive.html"
CFG = Config()
OUT = CFG.database.parent
LOCK = threading.Lock()          # one review action at a time


# ---------------------------------------------------------------- background jobs
class Job:
    """A program started from the UI (sort / watcher / import), with its last lines of output."""

    def __init__(self, name):
        self.name, self.proc, self.lines, self.started, self.args = name, None, deque(maxlen=400), None, []

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, args):
        if self.running():
            return False
        env = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.lines.clear()
        self.args, self.started = args, time.time()
        self.proc = subprocess.Popen([sys.executable, *args], cwd=HERE, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                     encoding="utf-8", errors="replace", bufsize=1, creationflags=flags)
        threading.Thread(target=self._read, daemon=True).start()
        return True

    def _read(self):
        for line in self.proc.stdout:
            line = line.rstrip()
            if line:
                self.lines.append(time.strftime("%H:%M:%S  ") + line)
        code = self.proc.wait()
        self.lines.append(f"[finished, exit code {code}]")

    def stop(self):
        if self.running():
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return True

    def info(self, tail=60):
        return {"running": self.running(), "started": self.started, "args": self.args,
                "log": list(self.lines)[-tail:]}


JOBS = {"sort": Job("sort"), "watcher": Job("watcher"), "task": Job("task")}


def progress():
    """Last "[n/total]" printed by the sorter."""
    for line in reversed(JOBS["sort"].lines):
        m = re.search(r"\[(\d+)/(\d+)\]", line)
        if m:
            return {"done": int(m.group(1)), "total": int(m.group(2))}
        m = re.search(r"(\d+) files to go through", line)
        if m:
            return {"done": 0, "total": int(m.group(1))}
    return None


# ---------------------------------------------------------------- helpers
def ai_status():
    url = CFG.ai.get("ollama_url", "http://localhost:11434").rstrip("/") + "/api/tags"
    model = CFG.ai.get("model", "")
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            names = [m.get("name", "") for m in json.load(r).get("models", [])]
        have = any(n == model or n.split(":")[0] == model.split(":")[0] and n.endswith(model.split(":")[-1]) for n in names)
        return {"running": True, "model": model, "model_installed": have}
    except Exception:
        return {"running": False, "model": model, "model_installed": False}


def register_count():
    f = CFG.sites_file
    if not f.exists():
        return 0
    with open(f, encoding="utf-8-sig") as fh:
        return max(0, sum(1 for _ in fh) - 1)


def tool_status():
    t = CFG.raw.get("text", {}) if hasattr(CFG, "raw") else {}
    lo = Path(t.get("libreoffice", r"C:/Program Files/LibreOffice/program/soffice.exe"))
    sz = Path(t.get("sevenzip", r"C:/Program Files/7-Zip/7z.exe"))
    try:
        import paddleocr  # noqa: F401
        ocr = True
    except Exception:
        ocr = False
    return {"libreoffice": lo.exists(), "sevenzip": sz.exists(), "ocr": ocr}


def status():
    return {
        "sorting": "paused" if (JOBS["sort"].running() and (OUT / "PAUSE").exists())
        else ("running" if JOBS["sort"].running() else "idle"),
        "progress": progress(),
        "sort": JOBS["sort"].info(),
        "watcher": JOBS["watcher"].info(20),
        "task": JOBS["task"].info(40),
        "ai": ai_status(),
        "register_sites": register_count(),
        "tools": tool_status(),
        "paths": {"archive": str(CFG.archive), "inbox": str(CFG.inbox), "output": str(OUT),
                  "preview": str(CFG.preview / "index.html")},
        "report_time": (OUT / "report.json").stat().st_mtime if (OUT / "report.json").exists() else None,
    }


def pick(kind="folder", title="Choose"):
    """Native Windows dialog on this computer (the browser itself cannot give full paths)."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        if kind == "folder":
            p = filedialog.askdirectory(title=title, mustexist=True)
        else:
            p = filedialog.askopenfilename(title=title, filetypes=[("Register", "*.xlsx *.xls *.csv *.pdf"),
                                                                    ("All files", "*.*")])
        root.destroy()
        return p or ""
    except Exception as ex:
        return {"error": f"dialog not available: {ex}"}


def open_path(path, select=False):
    p = Path(path)
    if not p.exists():
        return {"ok": False, "error": "not found: " + str(p)}
    if os.name == "nt":
        if select and p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(p))  # noqa: S606 - opens with the default program
    else:
        subprocess.Popen(["xdg-open", str(p if not select else p.parent)])
    return {"ok": True}


def with_engine(fn):
    """Short-lived engine for one review action (keeps the database free for the sorter)."""
    from hs.actions import Actions
    from hs.pipeline import Engine
    from hs.report import write_outputs
    with LOCK:
        e = Engine(use_ai=False, verbose=False)
        try:
            res = fn(e, Actions(e))
            write_outputs(e)
            return res
        finally:
            e.close()


def categories():
    import yaml
    cats = yaml.safe_load(open(HERE / "data" / "categories.yaml", encoding="utf-8"))
    import csv
    districts = [r.get("district") or r.get("name") for r in csv.DictReader(open(HERE / "data" / "districts.csv", encoding="utf-8-sig"))]
    return {"site_doc_types": [{"folder": c["folder"], "label": c.get("label", "")} for c in cats["site_doc_types"]],
            "admin_categories": [{"folder": c["folder"], "label": c.get("label", "")} for c in cats["admin_categories"]],
            "districts": [d for d in districts if d]}


def find_sites(q, limit=15):
    from hs.db import DB
    from hs.places import Places
    from hs.registry import Registry
    db = DB(CFG.database)
    try:
        reg = Registry(CFG, db, Places(CFG))
        hits = [s for s, _sc in reg.find_by_names(q, min_score=0.4, limit=limit)] if q else []
        ql = q.lower()
        for s in reg.sites.values():          # plus plain substring matches (name / address)
            if len(hits) >= limit:
                break
            if ql and (ql in (s.get("name") or "").lower() or ql in (s.get("address") or "").lower()) and s not in hits:
                hits.append(s)
        return [{"site_id": s["site_id"], "name": s.get("name") or "", "address": s.get("address") or "",
                 "district": s.get("district") or "", "status": s.get("status") or "",
                 "label": reg.folder_name(s)} for s in hits[:limit]]
    finally:
        db.con.close()


def review_action(body):
    fid, how = int(body["id"]), body.get("how")
    dt = body.get("doc_type") or None

    def run(e, act):
        if how == "site":
            return str(act.file_to_site(fid, body["site_id"], dt))
        if how == "new_site":
            return str(act.file_to_new_site(fid, body["name"], body.get("address", ""), district=body.get("district", ""),
                                            doc_type=dt)[0])
        if how == "admin":
            return str(act.file_to_admin(fid, body["category"], body.get("person", ""), body.get("organisation", "")))
        if how == "district":
            return str(act.file_to_district(fid, body["district"], dt))
        if how == "undo":
            return str(act.undo_last_move(fid))
        raise ValueError("unknown action " + str(how))
    return {"ok": True, "dest": with_engine(run)}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def do_GET(self):
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if u.path in ("/", "/index.html"):
                return self._send(200, UI.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/status":
                return self._send(200, status())
            if u.path == "/api/report":
                f = OUT / "report.json"
                if not f.exists():
                    return self._send(200, {"summary": {}, "records": [], "per_type": [], "per_district": []})
                return self._send(200, f.read_bytes())
            if u.path == "/api/categories":
                return self._send(200, categories())
            if u.path == "/api/sites":
                return self._send(200, find_sites(qs.get("q", "")))
            if u.path == "/preview":
                p = CFG.preview / "index.html"
                return self._send(200, p.read_bytes() if p.exists() else b"Run Rebuild reports first.",
                                  "text/html; charset=utf-8")
            return self._send(404, {"error": "not found"})
        except Exception as ex:
            return self._send(500, {"error": f"{type(ex).__name__}: {ex}"})

    def do_POST(self):
        u = urlparse(self.path)
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self._send(403, {"error": "only this computer may control the sorter"})
        try:
            b = self._body()
            p = u.path
            if p == "/api/pick":
                r = pick(b.get("kind", "folder"), b.get("title", "Choose"))
                return self._send(200, r if isinstance(r, dict) else {"path": r})
            if p == "/api/sort/start":
                src = b.get("source", "")
                if not src or not Path(src).exists():
                    return self._send(400, {"error": "Folder not found: " + src})
                (OUT / "PAUSE").unlink(missing_ok=True)
                args = ["run_bulk.py", "--source", src] + (["--no-ai"] if b.get("no_ai") else [])
                ok = JOBS["sort"].start(args)
                return self._send(200, {"ok": ok, "message": None if ok else "Sorting is already running"})
            if p == "/api/sort/pause":
                OUT.mkdir(parents=True, exist_ok=True)
                (OUT / "PAUSE").write_text("")
                return self._send(200, {"ok": True})
            if p == "/api/sort/resume":
                (OUT / "PAUSE").unlink(missing_ok=True)
                return self._send(200, {"ok": True})
            if p == "/api/sort/stop":
                (OUT / "PAUSE").unlink(missing_ok=True)
                return self._send(200, {"ok": JOBS["sort"].stop()})
            if p == "/api/watcher/start":
                return self._send(200, {"ok": JOBS["watcher"].start(["watch.py"])})
            if p == "/api/watcher/stop":
                return self._send(200, {"ok": JOBS["watcher"].stop()})
            if p == "/api/register/import":
                f = b.get("file", "")
                if not f or not Path(f).exists():
                    return self._send(400, {"error": "File not found"})
                args = ["import_register.py", f] + (["--fresh"] if b.get("fresh") else [])
                return self._send(200, {"ok": JOBS["task"].start(args)})
            if p == "/api/reports/rebuild":
                return self._send(200, {"ok": JOBS["task"].start(["generate_report.py"])})
            if p == "/api/districts/fix":
                return self._send(200, {"ok": JOBS["task"].start(["fix_unknown_districts.py", "--apply"])})
            if p == "/api/selftest":
                return self._send(200, {"ok": JOBS["task"].start(["tests/run_tests.py"])})
            if p == "/api/open":
                return self._send(200, open_path(b.get("path", ""), bool(b.get("select"))))
            if p == "/api/review":
                return self._send(200, review_action(b))
            return self._send(404, {"error": "not found"})
        except Exception as ex:
            return self._send(500, {"error": f"{type(ex).__name__}: {ex}"})


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Heritage Archive is running at {url}")
    print("Keep this window open while you use it. Close it to stop everything.")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for j in JOBS.values():
            j.stop()


if __name__ == "__main__":
    main()
