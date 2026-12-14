"""Folder roles: what a folder NAME tells us about its contents.

  district    -> contents are in that district          ("Батецкий район", "Borovichsky district_east")
  settlement  -> a town/village (gives the district)    ("Валдай", "Витославлицы")
  site        -> one heritage site                      ("Спас на Нередице", "Валдай, Советская 27")
  person      -> an employee's work folder: NO location ("Петров А.В.") - judge files on their own
  topic       -> a kind of document                     ("Акты осмотра", "ФОТО", "Претензии")
  generic     -> meaningless                            ("Новая папка", "2023", "Разное")
  unknown     -> rules can't tell (the AI may decide, or a person in the UI)

Works on ANY folder name, not a fixed list. A person's choice in the UI always wins
and is remembered for every folder with the same name."""
import re

from .places import expand
from .textutil import normalise, keyword_hits, phrase_score

COPY_SUFFIX = re.compile(r"\s*(\(\d+\)|-\s*копия|копия|- copy|copy|_\d+)\s*$", re.IGNORECASE)
PERSON_INITIALS = re.compile(r"^[А-ЯЁA-Z][а-яёa-z\-]+\s+[А-ЯЁA-Z][а-яёa-z]?\.?\s?[А-ЯЁA-Z]?[а-яёa-z]?\.?$")
PERSON_FULL = re.compile(r"^[А-ЯЁ][а-яё\-]+\s+[А-ЯЁ][а-яё]+\s+[А-ЯЁ][а-яё]+(ович|евич|ич|овна|евна|ична|инична)$")
GENERIC_WORDS = {"новая", "папка", "new", "folder", "разное", "прочее", "misc", "other", "документы", "documents",
                 "docs", "файлы", "files", "сканы", "scans", "scan", "архив", "archive", "temp", "tmp", "старое",
                 "old", "backup", "копия", "copy", "рабочая", "work", "входящие", "incoming", "download", "загрузки"}


def key_of(name):
    return normalise(COPY_SUFFIX.sub("", str(name)))


class Roles:
    def __init__(self, cfg, db, places, registry, ai=None):
        self.cfg, self.db, self.places, self.registry, self.ai = cfg, db, places, registry, ai
        self.cache = {}

    def set_role(self, name, role, value="", source="human", why="set by a person", confidence=1.0):
        k = key_of(name)
        self.db.run("INSERT OR REPLACE INTO folder_roles VALUES(?,?,?,?,?,?,?)",
                    (k, name, role, value, confidence, why, source))
        self.cache.pop(k, None)

    def classify(self, name, children=None, allow_ai=True):
        k = key_of(name)
        if not k:
            return {"role": "generic", "value": "", "confidence": 1.0, "why": "empty name"}
        if k in self.cache:
            return self.cache[k]
        row = self.db.one("SELECT * FROM folder_roles WHERE path=?", (k,))
        if row and row["source"] in ("human", "ai"):
            res = {"role": row["role"], "value": row["value"], "confidence": row["confidence"],
                   "why": row["why"], "source": row["source"]}
            self.cache[k] = res
            return res
        res = self._rules(name)
        if res["role"] == "unknown" and allow_ai and self.ai and self.cfg.ai.get("classify_unknown_folders"):
            ai_res = self.ai.classify_folder(name, children or [], self.places.district_names,
                                             self.cfg.site_type_folders, self.cfg.admin_folders)
            if ai_res and ai_res.get("role") in ("district", "settlement", "site", "person", "topic", "generic"):
                role, value = ai_res["role"], ai_res.get("value", "")
                if role in ("district", "settlement"):
                    # the value must become a REAL district ("д. Беглово" is a village, not a district)
                    value = self.places.canon_district(value) or self.places.canon_district(name)
                    if not value:
                        role = "unknown"
                res = {"role": role, "value": value,
                       "confidence": float(ai_res.get("confidence", 0.6)), "why": "AI: " + ai_res.get("why", ""),
                       "source": "ai"}
        res.setdefault("source", "auto")
        self.db.run("INSERT OR REPLACE INTO folder_roles VALUES(?,?,?,?,?,?,?)",
                    (k, name, res["role"], res["value"], res["confidence"], res["why"], res["source"]))
        self.cache[k] = res
        return res

    def _rules(self, name):
        clean = expand(COPY_SUFFIX.sub("", str(name)).strip())
        norm = normalise(clean)
        words = norm.split()
        # 1. registration number in the name
        for reg in self.places.reg_numbers(clean):
            site = self.registry.find_by_reg(reg)
            if site:
                return {"role": "site", "value": site["site_id"], "confidence": 1.0, "why": f"registration number {reg}"}
        # 2. a person's work folder
        if PERSON_INITIALS.match(clean.replace("_", " ")) or PERSON_FULL.match(clean):
            if not self.places.find_districts(clean):
                return {"role": "person", "value": clean, "confidence": 0.9, "why": "looks like a person's name"}
        # 3. an address -> a site
        addrs = self.places.find_addresses(clean)
        if addrs:
            site, sc = self.registry.find_by_address(addrs[0])
            if site:
                return {"role": "site", "value": site["site_id"], "confidence": sc, "why": f"address {addrs[0]['raw']}"}
            return {"role": "site", "value": "new:" + clean, "confidence": 0.8, "why": f"address {addrs[0]['raw']} (not in register)"}
        # 4. a known site name
        matches = self.registry.find_by_names(clean, min_score=1.0, limit=8)
        matches = self.registry.narrow_by_place(matches, clean)   # "Охона, Пестовский р-н, церковь Троицы"
        if matches and (len(matches) == 1 or matches[0][1] - matches[1][1] >= 0.15):
            return {"role": "site", "value": matches[0][0]["site_id"], "confidence": 0.9, "why": "site name"}
        # 5. district or town
        found = self.places.find_districts(clean)
        if found:
            district = max(found, key=found.get)
            is_district_word = bool(re.search(
                r"район|district|raion|rayon|ск(ий|ой|ая)\b|цк(ий|ой)\b|sk(y|iy|oy|ii|i)\b|_ist|_east|_west|_north|_south",
                clean, re.I))
            other = [w for w in words
                     if not any(phrase_score(form, w) >= 1 for form, d, _ in self.places.district_forms if d == district)
                     and w not in {"район", "district", "ist", "east", "west", "north", "south", "г", "раион"}]
            if len(other) <= 1:
                role = "district" if is_district_word else "settlement"
                if district == self.places.city:      # the main city is a town folder, never a district
                    role = "settlement"
                return {"role": role, "value": district, "confidence": 0.9, "why": f"{role}: {district}"}
        d = self.places.district_of_settlement(clean)
        if d and len(words) <= 3:
            return {"role": "settlement", "value": d, "confidence": 0.85, "why": f"settlement in {d}"}
        # 6. a kind of document
        best, best_hits = None, 0
        for kind, cats in (("site", self.cfg.site_types), ("admin", self.cfg.admin_categories)):
            for c in cats:
                h = keyword_hits(c["keywords"], clean)
                if h > best_hits:
                    best, best_hits = f"{kind}:{c['folder']}", h
        if best:
            return {"role": "topic", "value": best, "confidence": 0.8, "why": "document-type words"}
        # 7. meaningless
        if not words or all(w.isdigit() or w in GENERIC_WORDS for w in words):
            return {"role": "generic", "value": "", "confidence": 0.9, "why": "generic name"}
        return {"role": "unknown", "value": "", "confidence": 0.0, "why": "no rule matched"}

    # ---------- context for a file ----------
    def context(self, folder_parts, children_lookup=None):
        """Walk the folders from the top down and collect what they say about the files inside."""
        ctx = {"district": "", "district_why": "", "settlement": "", "site": "", "site_conf": 0.0, "site_folder": "",
               "topics": [], "person": "", "weak": [], "chain": []}
        for i, part in enumerate(folder_parts):
            kids = children_lookup(i) if children_lookup else None
            r = self.classify(part, kids)
            ctx["chain"].append((part, r["role"], r["value"]))
            role, val = r["role"], r["value"]
            if role == "district":
                ctx["district"], ctx["district_why"] = val, f"folder '{part}'"
            elif role == "settlement":
                if val:
                    ctx["district"], ctx["district_why"] = val, f"folder '{part}'"
                ctx["settlement"] = COPY_SUFFIX.sub("", part).strip()
            elif role == "site":
                ctx["site"], ctx["site_conf"], ctx["site_folder"] = val, r["confidence"], part
            elif role == "person":
                ctx["person"] = val
            elif role == "topic":
                ctx["topics"].append(val)
            elif role in ("unknown",):
                ctx["weak"].append(part)
        # a site picked by NAME from one folder ("Производственный корпус") must fit the place the other
        # folders name ("Чудовский район / Краснофарфорный"); otherwise choose among same-named sites there
        if ctx["site"] and not ctx["site"].startswith("new:") and ctx["district"]:
            site = self.registry.get(ctx["site"])
            if site and site.get("district") and site["district"] != ctx["district"]:
                matches = self.registry.find_by_names(expand(ctx["site_folder"]), min_score=1.0, limit=8)
                narrowed = self.registry.narrow_by_place(matches, expand(" ".join(folder_parts)), ctx["district"])
                narrowed = [m for m in narrowed if m[0].get("district") in ("", ctx["district"])]
                if len(narrowed) == 1 or (len(narrowed) > 1 and narrowed[0][1] - narrowed[1][1] >= 0.15):
                    ctx["site"] = narrowed[0][0]["site_id"]
                else:
                    ctx["site"], ctx["site_conf"] = "", 0.0
                    ctx["weak"].append(ctx["site_folder"])
        return ctx
