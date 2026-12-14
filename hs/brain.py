"""The decision maker. For each file it gathers clues from cheapest to most expensive and stops
as soon as it is sure:

  1. folder context   (district / town / site / topic / person folders above the file)
  2. file name        (registration number, address, site name, document-type words)
  3. file contents    (text read directly, or OCR for scans/images)
  4. local AI         (only when still unsure)

Then it chooses one of:  site  -> Archive/<District>/<Site>/<Type>/
                         district -> Archive/<District>/_District_General/<Type>/
                         admin -> Archive/_Administrative/<Category>/<who or year>/
                         review / unsorted (a person decides in the UI)"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from .extractor import IMAGE_EXT
from .places import expand, heritage_name_near
from .textutil import keyword_hits, find_year, normalise, tokens

SITE2ADMIN = {"10_Legal_and_court": "Legal_and_Court", "09_Correspondence": "Correspondence",
              "01_Ownership_and_Rosreestr": "Rosreestr_and_Property", "11_Control_and_supervision": "Control_and_Supervision"}
ADMIN2SITE = {v: k for k, v in SITE2ADMIN.items()}


# An official letter: "на №", "Уважаемый...", signed by the head of the inspectorate, "сообщает"/"рассмотрела запрос"
LETTER_MARKS = [re.compile(x, re.I) for x in (
    r"\bна\s*№", r"\bуважаем", r"\b(?:исх|вх)\.?\s*№",
    r"\b(?:начальник|заместител\w*|руководител\w*|председател\w*)\s+(?:\w+\s+)?(?:инспекци|комитет)",
    r"\b(?:сообщает|сообщаем|информируем|направляем|просим|просит|рассмотрел[аи]?\s+(?:запрос|обращени|письм))")]
# "...известные объекты культурного наследия отсутствуют" = there is NO heritage site at that address
NO_HERITAGE = re.compile(r"объект\w*\s+культурного\s+наследия[^.]{0,120}?отсутству|"
                         r"отсутству\w*\s+(?:\w+\s+){0,3}объект\w*\s+культурного\s+наследия", re.I)


def is_letter(text):
    head = text[:4000]
    return sum(1 for m in LETTER_MARKS if m.search(head)) >= 2


MEDIA_EXT = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".wma", ".mp4", ".avi", ".mov", ".mkv",
             ".wmv", ".3gp", ".m4v", ".webm"}


@dataclass
class Decision:
    kind: str = "none"            # site | district | admin | none
    status: str = "unsorted"      # filed | review | unsorted
    site_id: str = ""
    site_ids: list = field(default_factory=list)   # extra sites (multi-site documents)
    district: str = ""
    doc_type: str = ""
    admin_category: str = ""
    person: str = ""
    organisation: str = ""
    year: str = ""
    score: float = 0.0
    second_site: str = ""
    second_score: float = 0.0
    reasons: list = field(default_factory=list)
    read_method: str = "file_name"
    ai_used: bool = False
    summary: str = ""
    new_site: bool = False
    not_related: bool = False     # the AI says it has nothing to do with heritage work
    suggestions: list = field(default_factory=list)   # [(site_id, score)]

    @property
    def reason(self):
        return "; ".join(dict.fromkeys(self.reasons))


class Brain:
    def __init__(self, cfg, places, registry, roles, extractor, ai=None):
        self.cfg, self.places, self.registry, self.roles, self.extractor, self.ai = \
            cfg, places, registry, roles, extractor, ai
        self.auto = float(cfg.th.get("auto", 0.8))
        self.review = float(cfg.th.get("review", 0.5))
        self.margin = float(cfg.th.get("margin", 0.15))
        self.new_min = float(cfg.th.get("new_site_min_confidence", 0.7))
        self.list_min = int(cfg.th.get("list_min_sites", 5))

    def count_sites(self, text):
        """How many DIFFERENT sites a text names (registration numbers / addresses). 5+ = a list or register."""
        text = self.places.clean(text)
        regs = set(self.places.reg_numbers(text))
        addrs = {a["key"] for a in self.places.find_addresses(text) if a.get("key")}
        return max(len(regs), len(addrs))

    def folder_majority_district(self, rel_folder):
        """Files from the same source folder that DID get a district: if 3+ agree (80%), use theirs."""
        rows = self.registry.db.q("SELECT district, COUNT(*) n FROM files WHERE source_rel LIKE ? AND district != '' "
                                  "GROUP BY district ORDER BY n DESC", (rel_folder.rstrip("/") + "/%",))
        total = sum(r["n"] for r in rows)
        if rows and rows[0]["n"] >= 3 and rows[0]["n"] / total >= 0.8:
            return rows[0]["district"]
        return ""

    # ---------- learning from people ----------
    def learn_words(self, file_name, kind, category):
        """A person filed this file into `category`: remember its distinctive name words.
        A word counts once two corrections agree, so one odd file can't teach a wrong rule."""
        db = self.registry.db
        places = {normalise(x) for x in self.places.settlement_to_district} | \
                 {normalise(f) for f, _d, _c in self.places.district_forms}
        for w in set(tokens(Path(file_name).stem, self.cfg.stopwords, min_len=5)):
            if not w.isalpha() or w in places:
                continue
            old = db.recall("word_" + kind, w)
            cat, n = (old.split("|") + ["0"])[:2] if old else ("", "0")
            n = int(n) + 1 if cat == category else 1
            db.learn("word_" + kind, w, f"{category}|{n}")

    def learned_hits(self, text):
        db = self.registry.db
        words = set(tokens(text, min_len=5))
        out = {"type": {}, "admin": {}}
        if not words:
            return out["type"], out["admin"]
        for row in db.q("SELECT kind, key, value FROM learned WHERE kind IN ('word_type','word_admin')"):
            if row["key"] in words:
                cat, n = (row["value"].split("|") + ["0"])[:2]
                if int(n) >= 2:
                    k = row["kind"][5:]
                    out[k][cat] = out[k].get(cat, 0) + 1
        return out["type"], out["admin"]

    # ---------- categories ----------
    def categories(self, text, topics=()):
        """(site doc type, admin category, how strong) from words + topic folders."""
        best_site, sh = "", 0
        for c in self.cfg.site_types:
            h = keyword_hits(c["keywords"], text)
            if h > sh:
                best_site, sh = c["folder"], h
        best_admin, ah = "", 0
        for c in self.cfg.admin_categories:
            h = keyword_hits(c["keywords"], text)
            if h > ah:
                best_admin, ah = c["folder"], h
        # words learned from a person's corrections in the review screen (2+ agreeing corrections)
        lt, la = self.learned_hits(text)
        for cat, h in lt.items():
            if h > sh:
                best_site, sh = cat, h
        for cat, h in la.items():
            if h > ah:
                best_admin, ah = cat, h
        topic_site = next((t[5:] for t in reversed(list(topics)) if t.startswith("site:")), "")
        topic_admin = next((t[6:] for t in reversed(list(topics)) if t.startswith("admin:")), "")
        doc_type = best_site or topic_site
        admin = best_admin or topic_admin or SITE2ADMIN.get(topic_site, "")
        if not doc_type and topic_admin in ADMIN2SITE:
            doc_type = ADMIN2SITE[topic_admin]
        strength = max(sh, ah) + (1 if (topic_site or topic_admin) else 0)
        return doc_type, admin, strength

    # ---------- main ----------
    def decide(self, file_name, folder_parts, path=None, sha=None, ctx=None,
               allow_text=True, allow_ai=True, dry=False):
        d = Decision()
        stem, ext = Path(file_name).stem, Path(file_name).suffix.lower()
        ctx = ctx or self.roles.context(folder_parts)
        cands = {}   # site_id -> [score, reason, source]
        new_addresses = []

        sources = {}   # site_id -> set of sources that pointed to it
        evid = {}      # site_id -> kinds of evidence (name / address / reg / folder / ai)

        def add(site, score, reason, source):
            if not site:
                return
            sid = site["site_id"] if isinstance(site, dict) else site
            sources.setdefault(sid, set()).add(source)
            kind = ("reg" if "registration" in reason else "address" if "address" in reason else
                    "name" if reason.startswith("site name") else source)
            evid.setdefault(sid, set()).add(kind)
            cur = cands.get(sid)
            if not cur or score > cur[0]:
                cands[sid] = [min(score, 1.0), reason, source]

        place_text = " ".join(list(folder_parts) + [stem])

        def signals(text, weight, source):
            text = self.places.clean(expand(text))
            for reg in self.places.reg_numbers(text):
                site = self.registry.find_by_reg(reg)
                if site:
                    add(site, 1.0 * weight, f"registration number {reg} in {source}", source)
            for a in self.places.find_addresses(text, place_hint=ctx.get("settlement", "")):
                if not a["settlement"] and ctx.get("settlement"):
                    a = dict(a, settlement=ctx["settlement"],
                             key=self.places.address_key(ctx["settlement"], a["street"], a["house"]))
                site, sc = self.registry.find_by_address(a)
                if site:
                    add(site, sc * weight, f"address '{a['raw']}' in {source}", source)
                else:
                    new_addresses.append((a, source))
            names = self.registry.find_by_names(text, min_score=0.5, limit=8)
            names = self.registry.narrow_by_place(names, expand(place_text), ctx.get("district", ""))
            for site, sc in names[:5]:
                add(site, min(sc, 1.0) * 0.9 * weight, f"site name in {source}", source)

        # 1. folder context
        folder_site = ""
        if ctx.get("site"):
            if ctx["site"].startswith("new:"):
                label = ctx["site"][4:]
                if dry:
                    folder_site = ctx["site"]
                    cands[folder_site] = [0.85, f"folder '{ctx['site_folder']}' names a site (new)", "folder"]
                    sources[folder_site] = {"folder"}
                elif self.cfg.beh.get("create_new_sites", True):
                    site = self.registry.create_site(address=label, settlement=ctx.get("settlement", ""),
                                                     district=ctx.get("district", ""), source="folder")
                    if site:
                        folder_site = site["site_id"]
                        add(site, 0.85, f"folder '{ctx['site_folder']}' names a site", "folder")
                        d.new_site = site.get("status") == "new"
            else:
                folder_site = ctx["site"]
                add(folder_site, min(0.9, ctx.get("site_conf", 0.85)), f"folder '{ctx['site_folder']}'", "folder")
        if ctx.get("district"):
            d.reasons.append(f"district from {ctx['district_why']}")
        if ctx.get("person"):
            d.person = ctx["person"]

        # 2. file name (+ unknown folder names as weaker clues)
        signals(stem, 1.0, "file name")
        if ctx.get("weak"):
            signals(" ".join(ctx["weak"]), 0.8, "folder names")
        doc_type, admin, strength = self.categories(stem, ctx.get("topics", []))
        name_strength, letter, no_heritage = strength, False, False
        admin_from_name = bool(admin) and strength >= 1
        if ext in IMAGE_EXT and not doc_type:
            doc_type = self.cfg.name("photos")

        def ranked():
            scored = {k: list(v) for k, v in cands.items()}
            for k, v in scored.items():   # two independent clues agreeing -> more confident
                if len(sources.get(k, ())) > 1:
                    v[0] = min(1.0, v[0] + 0.1)
            r = sorted(scored.items(), key=lambda kv: kv[1][0], reverse=True)
            # "the folder decides, unless the file clearly says otherwise"
            if folder_site and r and r[0][0] != folder_site and folder_site in scored and r[0][1][0] < 0.9:
                r.sort(key=lambda kv: (kv[0] != folder_site, -kv[1][0]))
            return r

        def strong(v):   # hard evidence: registration number or an address
            return v[0] >= self.auto and ("registration number" in v[1] or "address" in v[1])

        def confident(r):
            if not r:
                return False
            s1 = r[0][1][0]
            s2 = r[1][1][0] if len(r) > 1 else 0
            if s1 >= self.auto and len(r) > 1 and strong(r[0][1]) and strong(r[1][1]):
                return True   # several sites each clearly named: a multi-site document, not a doubt
            return s1 >= self.auto and (s1 - s2 >= self.margin or (folder_site and r[0][0] == folder_site))

        r = ranked()
        text = ""
        many_sites = 0
        need_text = not confident(r) or (not doc_type and self.cfg.text.get("read_text_for_type", True))
        if need_text and allow_text and path:
            res = self.extractor.extract(path, sha)
            if res.text.strip():
                d.read_method = res.method
                text = res.text
                many_sites = self.count_sites(text[:30000])
                if many_sites < self.list_min:
                    signals(text[:15000], 0.9, "file text")
                if not doc_type or strength < 2:
                    t_type, t_admin, t_strength = self.categories(text[:2500])
                    if not doc_type and t_type:
                        doc_type = t_type
                    if not admin and t_admin:
                        admin = t_admin
                    strength = max(strength, min(t_strength, 1))
                # an official letter is correspondence, whatever words it mentions ("территория", "работы"...),
                # unless its FILE NAME clearly says another type
                if self.cfg.beh.get("letters_are_correspondence", True) and is_letter(text) and name_strength < 2:
                    doc_type, letter = "09_Correspondence", True
                    if not admin_from_name:
                        admin = "Correspondence"
                    strength = max(strength, 2)
                no_heritage = bool(NO_HERITAGE.search(text[:15000]))
            elif res.note:
                d.reasons.append(f"could not read contents ({res.note})")
            r = ranked()

        # 4. local AI, only if still unsure
        ai_res = None
        use = (self.cfg.ai.get("use_for", "unresolved") == "always") or not confident(r)
        if many_sites >= self.list_min:
            use = False          # a list of many sites: the AI can't pick "the" site, and doesn't need to
        # clearly administrative from its name/folders and no site clue at all -> the AI isn't needed
        if use and not cands and admin_from_name and (strength >= 2 or ctx.get("person")):
            use = self.cfg.ai.get("use_for") == "always"
        if use and Path(file_name).suffix.lower() in MEDIA_EXT and not text.strip():
            use = False      # music/video: nothing to read, the AI could only guess from the name
        if use and allow_ai and self.ai and self.ai.backend != "none":
            if not dry:
                print(f"   [AI] reading {file_name} (can take ~30 s)...", flush=True)
            ai_res = self.ai.analyse_document(file_name, list(folder_parts), text, self.places.district_names,
                                              self.cfg.site_type_folders, self.cfg.admin_folders)
        if ai_res:
            d.ai_used = True
            d.summary = ai_res.get("summary", "")
            conf = ai_res["confidence"]
            if ai_res.get("is_site_specific"):
                for s in ai_res["sites"]:
                    matched = None
                    if s.get("address"):
                        addr_text = ", ".join(x for x in (s.get("settlement"), s.get("address")) if x)
                        parsed = self.places.parse_full_address(addr_text)
                        matched, _ = self.registry.find_by_address(parsed)
                    if not matched and s.get("name"):
                        hits = self.registry.find_by_names(s["name"], min_score=1.0, limit=2)
                        if len(hits) == 1:
                            matched = hits[0][0]
                    if matched:
                        bonus = 0.1 if matched["site_id"] in cands else 0.0
                        add(matched, min(1.0, conf * 0.95 + bonus), "local AI read the document", "ai")
                    elif conf >= self.new_min and self.cfg.beh.get("create_new_sites", True) and not no_heritage:
                        if dry:
                            key = "new:" + (s.get("name") or s.get("address"))
                            cands[key] = [min(conf, 0.85), "local AI found a site not in the register", "ai"]
                            sources[key] = {"ai"}
                        else:
                            site = self.registry.create_site(name=s.get("name", ""), address=s.get("address", ""),
                                                             settlement=s.get("settlement", ""),
                                                             district=s.get("district") or ai_res.get("district", ""),
                                                             source="ai")
                            if site:
                                add(site, min(conf, 0.85), "local AI found a site not in the register", "ai")
                                d.new_site = d.new_site or site.get("status") == "new"
                if ai_res.get("doc_type") not in ("", "unknown") and (not doc_type or strength < 2) and not letter:
                    doc_type = ai_res["doc_type"]
            else:
                # the AI's category only fills a gap: words in the name/folders win, and "Other" is no answer
                if ai_res.get("admin_category") == "not_related" and strength < 2:
                    d.not_related = True
                elif not admin_from_name and ai_res.get("admin_category") not in ("", "none", "Other_Administrative"):
                    admin = ai_res["admin_category"]
                    strength = max(strength, 2 if conf >= 0.6 else 1)
            d.person = d.person or ai_res.get("person", "")
            d.organisation = ai_res.get("organisation", "")
            d.year = (ai_res.get("date") or "")[:4]
            r = ranked()

        # 5. no AI answer: a clearly stated heritage address can still become a (new) site
        if not confident(r) and not (ai_res and ai_res.get("sites")) and self.cfg.beh.get("create_new_sites", True) \
                and not no_heritage:
            heritage = ("объект", "окн", "памятник", "наслед", "здани", "церк", "храм", "усадьб", "дом ")
            clear = [(a, src) for a, src in new_addresses
                     if src == "file name" or any(w in a.get("before", "").lower() for w in heritage)]
            uniq = {a["key"]: (a, src) for a, src in clear}
            if len(uniq) == 1:
                a, src = next(iter(uniq.values()))
                label = ", ".join(x for x in (a["settlement"], f"{a['street']} {a['house']}") if x)
                if dry:
                    key = "new:" + label
                    cands[key] = [0.8, f"heritage address '{a['raw']}' in {src} (new site)", src]
                    sources[key] = {src}
                else:
                    site = self.registry.create_site(name=heritage_name_near(text, a.get("raw", "")), address=label,
                                                     settlement=a["settlement"], source="rules")
                    if site:
                        add(site, 0.8, f"heritage address '{a['raw']}' in {src}", src)
                        d.new_site = d.new_site or site.get("status") == "new"
                r = ranked()

        # ---------- final decision ----------
        d.year = d.year or find_year(stem, text[:3000])
        d.suggestions = [(k, round(v[0], 2)) for k, v in r[:3]]
        if r:
            d.site_id, (d.score, why, _) = r[0][0], r[0][1]
            d.reasons.insert(0, why)
            if len(r) > 1:
                d.second_site, d.second_score = r[1][0], r[1][1][0]
        site = self.registry.get(d.site_id) if d.site_id and not d.site_id.startswith("new:") else None

        district = (site or {}).get("district") or ctx.get("district", "")
        if not district:
            for a, _src in new_addresses:
                if a["settlement"]:
                    district = self.places.district_of_settlement(a["settlement"])
                    if district:
                        break
        if not district and ai_res and ai_res.get("district"):
            district = self.places.canon_district(ai_res["district"])
        if not district:
            nd, sc = self.places.best_district(stem)
            district = nd if sc >= 0.8 else ""
        if not district and folder_parts and not dry:
            district = self.folder_majority_district("/".join(folder_parts))
        d.district = district
        if site and not site.get("district") and district:
            self.registry.update_site(site["site_id"], district=district)

        is_conf = bool(d.site_id) and confident(r)
        weak_only = bool(r) and evid.get(d.site_id) == {"name"} and d.score < 0.75
        if not is_conf and weak_only and ((admin and strength >= 1) or ctx.get("district") or d.not_related):
            if d.reasons:
                d.reasons.pop(0)
            d.reasons.insert(0, f"ignored a weak name match ({d.score:.2f})")
            d.site_id, d.score = "", 0.0

        if many_sites >= self.list_min:
            d.site_id, d.score, d.site_ids = "", 0.85, []
            d.reasons = [r_ for r_ in d.reasons if "district" in r_]
            if ctx.get("district"):
                d.kind, d.status = "district", "filed"
                d.doc_type = doc_type or "99_Other"
                d.reasons.insert(0, f"a list naming {many_sites} sites in one district")
            else:
                d.kind, d.status, d.admin_category = "admin", "filed", "Lists_and_Registers"
                d.reasons.insert(0, f"a list or register naming {many_sites} sites")
        elif is_conf:
            d.kind, d.status = "site", "filed"
            d.doc_type = doc_type or "99_Other"
            d.site_ids = [k for k, v in r[1:] if (strong(v) or (v[2] == "ai" and v[0] >= self.auto))
                          and v[2] in ("file text", "ai", "file name")]
            if d.site_ids:
                d.reasons.append(f"also about {len(d.site_ids)} other site(s)")
        elif d.site_id and d.score >= self.review:
            d.kind, d.status = "site", "review"
            d.doc_type = doc_type or "99_Other"
            if d.second_site and d.score - d.second_score < self.margin:
                d.reasons.insert(0, "two sites are equally likely")
            else:
                d.reasons.insert(0, "site match not strong enough")
        elif ctx.get("district") or (district and self.places.best_district(stem)[1] >= 0.8):
            d.kind, d.status, d.score = "district", "filed", 0.7
            d.site_id = ""
            d.doc_type = doc_type or "99_Other"
            d.reasons.insert(0, "about the district in general (no single site found)")
        elif d.not_related:
            d.kind, d.status, d.site_id = "none", "unsorted", ""
            d.reasons.insert(0, "doesn't look related to heritage work (local AI) - a person decides")
        elif admin and strength >= 1:
            d.kind, d.status = "admin", "filed"
            d.site_id = ""
            d.admin_category = admin
            d.score = 0.85 if strength >= 2 else 0.7
            d.reasons.insert(0, f"administrative document ({admin})")
        else:
            d.kind, d.status = "none", "unsorted"
            d.site_id = ""
            d.reasons.insert(0, "no site, district or category could be found"
                             + ("" if text or not allow_text else " in the name"))
        if d.kind == "admin" and not d.admin_category:
            d.admin_category = SITE2ADMIN.get(doc_type, "Other_Administrative")
        return d
