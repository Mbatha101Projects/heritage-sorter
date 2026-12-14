"""The system's notebook: one SQLite file that records every decision.
Staff never open it - the UI, reports, undo and learning all read from it."""
import json
import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
    id INTEGER PRIMARY KEY,
    time TEXT, batch TEXT,
    source_path TEXT, source_rel TEXT, src_size INTEGER, src_mtime REAL,
    file_name TEXT, ext TEXT, sha256 TEXT,
    status TEXT,              -- filed | review | unsorted | duplicate | skipped
    kind TEXT,                -- site | district | admin | none
    site_id TEXT, site_ids TEXT, district TEXT,
    doc_type TEXT, admin_category TEXT, person TEXT, organisation TEXT, year TEXT,
    score REAL, second_site TEXT, second_score REAL,
    reason TEXT, read_method TEXT, ai_used INTEGER DEFAULT 0, summary TEXT,
    dest_path TEXT, extra_paths TEXT,
    duplicate_of INTEGER, similar_to INTEGER,
    group_name TEXT, human INTEGER DEFAULT 0, new_site INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS files_src ON files(source_path);
CREATE INDEX IF NOT EXISTS files_sha ON files(sha256);
CREATE INDEX IF NOT EXISTS files_status ON files(status);

CREATE TABLE IF NOT EXISTS sites(
    site_id TEXT PRIMARY KEY,
    name TEXT, address TEXT, address_key TEXT, settlement TEXT, district TEXT,
    reg_number TEXT, category TEXT, aliases TEXT DEFAULT '[]',
    status TEXT,              -- register | new | confirmed | merged
    merged_into TEXT, folder TEXT, created TEXT, source TEXT
);
CREATE INDEX IF NOT EXISTS sites_reg ON sites(reg_number);
CREATE INDEX IF NOT EXISTS sites_addr ON sites(address_key);

CREATE TABLE IF NOT EXISTS folder_roles(
    path TEXT PRIMARY KEY, name TEXT, role TEXT, value TEXT,
    confidence REAL, why TEXT, source TEXT       -- auto | ai | human
);

CREATE TABLE IF NOT EXISTS learned(
    kind TEXT, key TEXT, value TEXT, time TEXT, PRIMARY KEY(kind, key)
);

CREATE TABLE IF NOT EXISTS hashes(
    sha256 TEXT PRIMARY KEY, pixel_hash TEXT, dhash TEXT, file_id INTEGER
);
CREATE INDEX IF NOT EXISTS hashes_pixel ON hashes(pixel_hash);

CREATE TABLE IF NOT EXISTS moves(
    id INTEGER PRIMARY KEY, time TEXT, file_id INTEGER, action TEXT,
    from_path TEXT, to_path TEXT, note TEXT
);
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


class DB:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)
        self.con.commit()

    def q(self, sql, args=()):
        return self.con.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.con.execute(sql, args).fetchone()

    def run(self, sql, args=()):
        cur = self.con.execute(sql, args)
        self.con.commit()
        return cur

    # ---------- files ----------
    def add_file(self, **kw):
        kw.setdefault("time", now())
        for k in ("site_ids", "extra_paths"):
            if isinstance(kw.get(k), (list, tuple)):
                kw[k] = json.dumps(kw[k], ensure_ascii=False)
        cols = ",".join(kw)
        cur = self.run(f"INSERT INTO files({cols}) VALUES({','.join('?' * len(kw))})", tuple(kw.values()))
        return cur.lastrowid

    def update_file(self, file_id, **kw):
        for k in ("site_ids", "extra_paths"):
            if isinstance(kw.get(k), (list, tuple)):
                kw[k] = json.dumps(kw[k], ensure_ascii=False)
        sets = ",".join(f"{k}=?" for k in kw)
        self.run(f"UPDATE files SET {sets} WHERE id=?", tuple(kw.values()) + (file_id,))

    def already_done(self, source_path, size, mtime):
        r = self.one("SELECT id FROM files WHERE source_path=? AND src_size=? AND src_mtime=?",
                     (str(source_path), size, mtime))
        return r is not None

    def log_move(self, file_id, action, from_path, to_path, note=""):
        self.run("INSERT INTO moves(time,file_id,action,from_path,to_path,note) VALUES(?,?,?,?,?,?)",
                 (now(), file_id, action, str(from_path), str(to_path), note))

    # ---------- learning ----------
    def learn(self, kind, key, value):
        self.run("INSERT OR REPLACE INTO learned VALUES(?,?,?,?)", (kind, key, value, now()))

    def recall(self, kind, key):
        r = self.one("SELECT value FROM learned WHERE kind=? AND key=?", (kind, key))
        return r["value"] if r else None
