"""The site register: every heritage site the system knows, plus new ones it discovers.
Seeded from data/sites.csv (e.g. the Ministry of Culture open-data export via import_register.py)."""
import csv
import json
import re
from collections import defaultdict

from .db import now
from .textutil import normalise, translit, same_word, safe_folder_name
from .textutil import tokens as _tokens
from .places import SETTLEMENT_RE

# names of WORKS or projects, never of a monument
WORKS_RE = re.compile(r"(?:капитальн\w*\s+|текущ\w*\s+)?(?:ремонт|строительств|реконструкци\w*\s+участк|прокладк|"
                      r"благоустройств|устройств|замен|демонтаж|снос|разработк|проектировани|работ[аыу]?\b|"
                      r"участ\w*\s+автодорог|автомобильн\w*\s+дорог|газопровод|водопровод|сет[иь]\b|линейн)", re.I)


def tokens(text, stop=frozenset(), min_len=3):
    """Words of a name, without generic heritage words ('объект', 'культурного', 'памятник', ...)."""
    gen = getattr(tokens, "generic", ())
    return [t for t in _tokens(text, stop, min_len) if not t.startswith(gen)]


class Registry:
    def __init__(self, cfg, db, places):
        self.cfg, self.db, self.places = cfg, db, places
        self.stop = cfg.stopwords | {"объект", "культурного", "наследия", "памятник", "ансамбль", "комплекс",
                                     "г", "гг", "век", "века", "в", "xii", "xiii", "xiv", "xv", "xvi",
                                     "xvii", "xviii", "xix", "xx"}
        self.generic_stems = ("объект", "культурн", "наслед", "памятник", "охран", "регионал", "федерал", "местн",
                              "значени", "выявлен", "архитектур", "истори", "градостроит", "жил", "здани",
                              "сооружени", "постройк", "строени", "cultural", "heritage", "object", "monument")
        tokens.generic = self.generic_stems + tuple(translit(g) for g in self.generic_stems)
        self.sync_from_csv()
        self.reload()

    # ---------- loading ----------
    def sync_from_csv(self, path=None):
        path = path or self.cfg.sites_file
        if not path.exists():
            return 0
        added = 0
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("name") or "").strip()
                reg = (row.get("reg_number") or "").strip()
                if not name and not reg:
                    continue
                sid = (row.get("site_id") or "").strip() or (f"R{reg}" if reg else None)
                if not sid:
                    sid = self._new_id("R")
                if self.db.one("SELECT 1 FROM sites WHERE site_id=?", (sid,)):
                    continue
                addr = (row.get("address") or "").strip()
                parsed = self.places.parse_full_address(addr) if addr else {}
                settlement = (row.get("settlement") or "").strip() or parsed.get("settlement", "")
                district = (row.get("district") or "").strip() or self._district_for(addr, settlement)
                aliases = [a.strip() for a in (row.get("aliases") or "").split(";") if a.strip()]
                self.db.con.execute("""INSERT INTO sites(site_id,name,address,address_key,settlement,district,reg_number,
                               category,aliases,status,created,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (sid, name, addr, parsed.get("key", ""), settlement, district, reg,
                             (row.get("category") or "").strip(), json.dumps(aliases, ensure_ascii=False),
                             "register", now(), "sites.csv"))
                added += 1
        self.db.con.commit()
        return added

    def _district_for(self, address, settlement):
        if settlement:
            d = self.places.district_of_settlement(settlement)
            if d:
                return d
        d, _ = self.places.best_district(address or "")
        return d

    def _seed_streets(self):
        """streets.csv in the region pack: streets that tell the town ("Большая Московская" -> Великий Новгород)."""
        f = self.cfg.region_file("streets.csv")
        if f.exists():
            for row in csv.DictReader(open(f, encoding="utf-8-sig")):
                if row.get("street") and row.get("settlement"):
                    self.street_towns[self.places.street_stem(row["street"])].add(row["settlement"].strip())

    def narrow_by_place(self, matches, place_text, district=""):
        """Of several equally named sites ("Церковь Троицы"), keep those in the district / village that the
        folder or file name mentions. Returns the list re-scored: right place up, wrong district out."""
        if len(matches) < 2 and not district:
            return matches
        found = self.places.find_districts(place_text)
        district = district or (max(found, key=found.get) if found else "")
        generic = {"район", "раион", "область", "обл", "округ", "улица", "город",
                   "деревня", "поселок", "посёлок", "село", "сельское", "поселение", "муниципальныи", "муниципальный",
                   "российская", "федерация"}
        generic |= {normalise(w) for w in (self.cfg.region or {}).get("generic_place_words", [])}
        words = set(normalise(place_text).split()) - generic
        out = []
        for site, sc in matches:
            town = normalise(site.get("settlement") or "").split()
            town_hit = bool(town) and any(t in words for t in town if len(t) >= 4)
            if not town_hit and site.get("address"):
                addr_words = [w for w in normalise(site["address"]).split() if len(w) >= 5 and w not in generic]
                town_hit = any(w in words for w in addr_words[:3])
            if district and site.get("district") and site["district"] != district and not town_hit:
                continue                       # different district: not this one
            out.append((site, sc + (0.2 if town_hit else 0) + (0.05 if district and site.get("district") == district else 0),
                        town_hit))
        if any(t for _s, _sc, t in out):        # the village is named: only sites in that village stay
            out = [x for x in out if x[2]]
            if len(out) == 1 and len(matches) > 1:    # the only one there with that name: that's it
                out = [(out[0][0], max(out[0][1], 0.9), True)]
        out.sort(key=lambda x: -x[1])
        return [(si, sc) for si, sc, _t in out] or matches

    def town_for_street(self, street):
        """The town a street belongs to, if only ONE known town has a street of that name."""
        towns = self.street_towns.get(self.places.street_stem(street or ""), set())
        return next(iter(towns)) if len(towns) == 1 else ""

    def reload(self):
        self.sites = {}
        self.by_reg = {}
        self.by_addr = defaultdict(list)
        self.by_street_house = defaultdict(list)
        self.index = defaultdict(set)   # 4-letter word start -> site ids
        self.token_sites = defaultdict(set)  # 6-letter word start -> site ids (how distinctive a word is)
        self.proper = defaultdict(set)       # site id -> word starts of proper names (capitalised words)
        self.street_towns = defaultdict(set)  # street stem -> towns that have it (learned from the register)
        self._seed_streets()
        for r in self.db.q("SELECT * FROM sites WHERE status != 'merged'"):
            s = dict(r)
            s["aliases"] = json.loads(s["aliases"] or "[]")
            s["names"] = [n for n in [s["name"]] + s["aliases"] if n]
            self.sites[s["site_id"]] = s
            if s["settlement"] and s["district"]:
                self.places.add_settlement(s["settlement"], s["district"])
            if s["reg_number"]:
                self.by_reg[s["reg_number"]] = s["site_id"]
            if s["address_key"]:
                self.by_addr[s["address_key"]].append(s["site_id"])
                street = s["address_key"].split("|")[1] if s["address_key"].count("|") == 2 else ""
                if street and s["settlement"] and s["address_key"].split("|")[0]:
                    self.street_towns[street].add(s["settlement"])
                self.by_street_house[s["address_key"].split("|", 1)[1]].append(s["site_id"])
            for i, n in enumerate(s["names"]):
                words = re.findall(r"[A-Za-zА-Яа-яЁё\-]+", n)
                for j, w in enumerate(words):
                    if w[:1].isupper() and not (i == 0 and j == 0) and len(w) >= 7:
                        for conv in (normalise, translit):
                            for t in tokens(conv(w), self.stop):
                                self.proper[s["site_id"]].add(t[:6])
                for conv in (normalise, translit):
                    for t in tokens(conv(n), self.stop):
                        self.index[t[:4]].add(s["site_id"])
                        self.token_sites[t[:6]].add(s["site_id"])

    def get(self, site_id):
        return self.sites.get(site_id)

    # ---------- lookups ----------
    def find_by_reg(self, reg):
        sid = self.by_reg.get(reg)
        return self.sites.get(sid) if sid else None

    def find_by_address(self, addr):
        """addr = dict from Places.find_addresses. Returns (site, score) or (None, 0)."""
        if not addr or not addr.get("key"):
            return None, 0.0
        ids = self.by_addr.get(addr["key"], [])
        if len(ids) == 1:
            return self.sites[ids[0]], 0.95
        street_house = addr["key"].split("|", 1)[1]
        ids = self.by_street_house.get(street_house, [])
        if len(ids) == 1:
            # same street + house; town unknown on one side -> slightly less sure
            return self.sites[ids[0]], 0.85
        return None, 0.0

    def find_by_names(self, text, min_score=0.5, limit=5):
        """Sites whose name/aliases appear in the text -> [(site, score)], best first."""
        ttoks = {conv: tokens(conv(text), self.stop) for conv in (normalise, translit)}
        tmaps = {}
        for conv, toks in ttoks.items():   # words grouped by first 4 letters -> fast comparisons
            m = defaultdict(list)
            for t in set(toks):
                m[t[:4]].append(t)
            tmaps[conv] = m
        cands = set()
        for toks in ttoks.values():
            for t in toks:
                cands |= self.index.get(t[:4], set())
        scored = []
        for sid in cands:
            s = self.sites[sid]
            best = 0.0
            for n in s["names"]:
                for conv, tmap in tmaps.items():
                    ptoks = tokens(conv(n), self.stop)
                    if not ptoks:
                        continue
                    hit_toks = [p for p in ptoks if any(same_word(p, t) for t in tmap.get(p[:4], ()))]
                    sc = len(hit_toks) / len(ptoks)
                    if len(ptoks) == 1 and sc == 1.0 and len(ptoks[0]) < 5:
                        sc = 0.6   # a single short word is weak evidence
                    # a long word that belongs to ONLY this site (e.g. 'Витославлицы') is strong evidence
                    if any(p[:6] in self.proper[sid] and len(self.token_sites.get(p[:6], ())) == 1 for p in hit_toks):
                        sc = max(sc, 0.8)
                    best = max(best, sc)
            if best >= min_score:
                scored.append((s, best))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:limit]

    # ---------- changes ----------
    def _new_id(self, prefix):
        n = 1
        rows = self.db.q("SELECT site_id FROM sites WHERE site_id LIKE ?", (prefix + "%",))
        nums = [int(r["site_id"][len(prefix):]) for r in rows if r["site_id"][len(prefix):].isdigit()]
        if nums:
            n = max(nums) + 1
        return f"{prefix}{n:04d}"

    def clean_new_name(self, name, settlement=""):
        """A new site's name must say WHICH object it is. Names that are only a town/district
        ('Валдай') or only generic words ('Объект культурного наследия') are dropped - the address is used instead."""
        name = re.sub(r"\s*,?\s*(?:конец|начало|середина|рубеж)?\s*[XVILС]+\s*(?:-\s*[XVIL]+)?\s*(?:в\.|вв\.|века?)\s*$",
                      "", (name or "").strip(" ,.\"«»"), flags=re.I).strip(" ,.")
        if not tokens(name, self.stop):
            return ""
        if SETTLEMENT_RE.fullmatch(name.strip()):      # "д. Велье-Станы" is a village, not a site
            return ""
        if WORKS_RE.match(re.sub(r"^\W*(?:объект\w*|наименовани\w*)\s*[:\-–]?\s*[«\"]?", "", name.strip(), flags=re.I)):                 # "Капитальный ремонт участка автодороги..." is a project
            return ""
        n = normalise(name)
        if n in self.places.settlement_to_district or n == normalise(settlement):
            return ""
        if any(n == normalise(f) for f, _d, _c in self.places.district_forms):
            return ""
        return name

    def create_site(self, name="", address="", settlement="", district="", source="ai", status="new"):
        """Create a site the register doesn't have yet. Re-uses an existing one if the address matches."""
        if source != "human":
            name = self.clean_new_name(name, settlement)
        if settlement and address and normalise(settlement) not in normalise(address):
            address = f"{settlement}, {address}"
        parsed = self.places.parse_full_address(address) if address else {"key": ""}
        if parsed.get("street") and not (settlement or parsed.get("settlement")):
            street_part = re.sub(r"[,\s]*(?:д(?:ом|\.)?\s*)?\d+\s*[а-яa-z]?(?:/\d+)?\s*$", "", address, flags=re.I)
            town = self.town_for_street(street_part) or self.town_for_street(parsed["street"])
            # "Большая Московская 12" -> Великий Новгород
            if town:
                settlement = town
                address = f"{town}, {address}"
        if not name and not parsed.get("key"):        # no real name and no street+house -> don't invent "N0016"
            return None
        if settlement and parsed.get("street"):
            parsed["key"] = self.places.address_key(settlement, parsed["street"], parsed["house"])
        if parsed.get("key"):
            site, sc = self.find_by_address(parsed)
            if site:
                return site
        if name:
            for s, sc in self.find_by_names(name, min_score=1.0, limit=3):
                if sc >= 1.0 and (not district or s["district"] in ("", district)):
                    return s
        settlement = settlement or parsed.get("settlement", "")
        # the town in the site's own address beats the folder the file happened to be in
        district = self._district_for(address, settlement) or self.places.canon_district(district)
        sid = self._new_id("N")
        self.db.run("""INSERT INTO sites(site_id,name,address,address_key,settlement,district,reg_number,category,
                       aliases,status,created,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (sid, name.strip(), address.strip(), parsed.get("key", ""), settlement, district, "", "",
                     "[]", status, now(), source))
        self.reload()
        return self.sites[sid]

    def add_alias(self, site_id, alias):
        s = self.sites.get(site_id)
        alias = (alias or "").strip()
        if not s or not alias or alias in s["names"]:
            return
        aliases = s["aliases"] + [alias]
        self.db.run("UPDATE sites SET aliases=? WHERE site_id=?", (json.dumps(aliases, ensure_ascii=False), site_id))
        self.reload()

    def update_site(self, site_id, **kw):
        if "address" in kw:
            parsed = self.places.parse_full_address(kw["address"])
            kw["address_key"] = parsed.get("key", "")
            kw.setdefault("settlement", parsed.get("settlement", ""))
        sets = ",".join(f"{k}=?" for k in kw)
        self.db.run(f"UPDATE sites SET {sets} WHERE site_id=?", tuple(kw.values()) + (site_id,))
        self.reload()

    def folder_name(self, site):
        """Folder name for a site: its name, plus a short address when that helps tell sites apart."""
        if site.get("folder"):
            return site["folder"]
        name = (site.get("name") or "").strip()
        addr = ""
        if site.get("address_key"):
            a = self.places.parse_full_address(site["address"])
            if a.get("street"):
                town = a.get("settlement") or site.get("settlement") or ""
                if self.cfg.beh.get("settlement_level", True):
                    town = ""          # the town already has its own folder above the site
                addr = f"{town + ', ' if town else ''}{a['street']} {a['house']}"
        if not name:
            label = addr or site["site_id"]
        elif addr and normalise(addr) not in normalise(name):
            label = f"{name} ({addr})"
        else:
            label = name
        if site.get("status") == "new":
            label = f"{label} [NEW]"
        return safe_folder_name(label)

    def export_csv(self, path):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["site_id", "status", "reg_number", "name", "address", "settlement", "district", "aliases", "source"])
            for s in sorted(self.sites.values(), key=lambda s: (s["district"] or "", s["name"] or "")):
                w.writerow([s["site_id"], s["status"], s["reg_number"], s["name"], s["address"], s["settlement"],
                            s["district"], ";".join(s["aliases"]), s["source"]])
