"""Places: districts, settlements, addresses, registration and cadastral numbers."""
import re

from .textutil import normalise, phrase_score, translit, latin_norm

REG_RE = re.compile(r"(?<!\d)\d{15}(?!\d)")                         # heritage register number
CAD_RE = re.compile(r"(?<!\d)\d{2}:\d{2}:\d{6,7}:\d{1,6}(?!\d)")     # cadastral number 53:23:0101001:123

# Phrases removed before looking for places: the region name (in every letterhead) and the
# inspectorate's own address. Add more in regions/<name>/region.yaml or ignore_phrases.txt
DEFAULT_IGNORE = [
    "инспекция государственной охраны культурного наследия",
]

STREET_TYPES = (r"(?:ул(?:ица|\.)?|пр(?:оспект|-кт|-т|\.)|просп\.?|пер(?:еулок|\.)?|наб(?:ережная|\.)?|"
                r"пл(?:ощадь|\.)?|ш(?:оссе|\.)|бульв(?:ар)?|б-р|проезд|пр-д|туп(?:ик)?|мкр\.?|линия)")
STREET_TYPE_WORDS = {"ул", "улица", "пр", "проспект", "кт", "просп", "пер", "переулок", "наб", "набережная",
                     "пл", "площадь", "ш", "шоссе", "бульвар", "бульв", "б", "р", "проезд", "д", "туп", "тупик",
                     "мкр", "линия", "дом"}
HOUSE = r"(\d{1,3}(?:\s?[а-яА-Яa-zA-Z](?![а-яА-Яa-zA-Z]))?(?:\s?/\s?\d{1,3})?)"
NAME = r"([0-9]{0,2}\s?[А-ЯЁA-Z][А-Яа-яЁёA-Za-z.\-]+(?:\s[А-ЯЁA-Z][А-Яа-яЁёA-Za-z.\-]+){0,2})"

ADDR_TYPED = re.compile(STREET_TYPES + r"\s*" + NAME + r"\s*,?\s*(?:д(?:ом|\.)?\s*)?" + HOUSE + r"(?!\d)")
# street type AFTER the name, as registers write it: "Георгиевская ул., дом 26", "Достоевского наб., д. 42/2"
ADDR_POSTFIX = re.compile(NAME + r"\s+" + STREET_TYPES + r"(?![а-яё])\.?\s*,?\s*(?:д(?:ом|\.)?\s*)?" + HOUSE + r"(?!\d)")
ADDR_PLAIN = re.compile(
    r"((?:(?:Больш|Мал|Верхн|Нижн|Нов|Стар|Средн)[а-яё]{2,3}\s+)?"   # "Большая Московская 12"
    r"[А-ЯЁ][а-яё\-]+(?:ая|ой|ий|ый|ова|ева|ина|ына|ского|цкого|ская|ная|ной|вая)|"
    r"[A-Z][a-z\-]+(?:aya|aja|skaya|naya|ova|eva|ina|skogo))"
    r"\s*,?\s*(?:д\.?\s*)?" + HOUSE + r"(?!\d)(?!\.\d)")
# Capitalised word + number ("Свобода 13") - only trusted when a settlement is also named nearby
ADDR_CAP = re.compile(r"([А-ЯЁ][а-яё\-]{3,})\s*,?\s*(?:д\.?\s*)?" + HOUSE + r"(?!\d)(?!\.\d)")
NOT_STREETS = {"приказ", "протокол", "письмо", "доверенность", "акт", "справка", "решение", "постановление",
               "номер", "том", "лист", "глава", "статья", "пункт", "год", "года", "отчет", "отчёт", "договор",
               "заявление", "раздел", "приложение", "страница", "выписка", "сертификат", "помещения", "кв"}
# The inspectorate's own letterhead address (appears on almost every letter) - ignored
IGNORE_RES = [re.compile(r"новгородск\w*\s+обл\w*\.?", re.IGNORECASE),
              re.compile(r"(?:\d{6},?\s*)?(?:г\.\s*)?великий\s+новгород,?\s*(?:ул\.?|улица)?\s*мерецкова[\s\-]+волосова,?\s*(?:д\.?\s*)?\d*",
                         re.IGNORECASE)]
_PLACE_WORD = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁа-яё][а-яё]+)*"
SETTLEMENT_RE = re.compile(
    r"(?:г\.|город|пос\.|посёлок|поселок|п\.|пгт\.?|с\.|село|дер\.|деревня|д\.)\s*(" + _PLACE_WORD +
    r"(?:\s" + _PLACE_WORD + r")?)")
# "ул. Крестецкая, д. 3" or "Крестецкая 3" is a STREET, not Крестецкий район
STREET_USE = re.compile(r"(?i:ул\.|улица|пер\.|переулок|пр-т|проспект|наб\.|набережная|пл\.|площадь|ш\.|шоссе)\s*[А-ЯЁа-яё\-]+"
                        r"|\b[А-ЯЁ][а-яё\-]+(?:ая|ой|ого)(?=[\s,]*(?:д\.?\s*)?\d)")
DISTRICT_PHRASE = re.compile(r"([А-ЯЁа-яё\-]{4,})\s+(?:муниципальн\w*\s+)?(?:район|р-н|округ)", re.IGNORECASE)


# common abbreviations in folder and file names -> full words the register uses
ABBREVIATIONS = [
    (re.compile(r"\bц-вь\b|\bцерк\.|\bц\.(?=\s*[А-ЯЁ])", re.I), "церковь "),
    (re.compile(r"\bч-ня\b|\bчас\.(?=\s*[А-ЯЁ])", re.I), "часовня "),
    (re.compile(r"\bмон-рь\b|\bм-рь\b", re.I), "монастырь "),
    (re.compile(r"\bусад\.", re.I), "усадьба "),
    (re.compile(r"\bр-н\b", re.I), "район "),
    (re.compile(r"\bБ\.\s*(?=[А-ЯЁ][а-яё]+(?:ая|ой|ий|ый)\b)"), "Большая "),
    (re.compile(r"\bМ\.\s*(?=[А-ЯЁ][а-яё]+(?:ая|ой|ий|ый)\b)"), "Малая "),
    (re.compile(r"(?<=\d)[\s_\-]*фото\b", re.I), " фото"),     # "Б.Московская,16-фото"
]


REGION_ABBREVIATIONS = []      # filled from the region pack (region.yaml: abbreviations)


def expand(text):
    t = str(text or "")
    for rx, full in ABBREVIATIONS + REGION_ABBREVIATIONS:
        t = rx.sub(full, t)
    return t


class Places:
    def __init__(self, cfg):
        self.cfg = cfg
        region = getattr(cfg, "region", {}) or {}
        self.ignore = list(DEFAULT_IGNORE) + [p.lower() for p in region.get("ignore_phrases", [])]
        self.city = region.get("city", "")
        self.city_district = region.get("city_district", "")
        self.city_district_re = region.get("city_district_pattern", "")
        REGION_ABBREVIATIONS[:] = [(re.compile(rx), full) for rx, full in region.get("abbreviations", [])]
        try:
            f = cfg.region_file("ignore_phrases.txt")
            if f.exists():
                self.ignore += [l.strip().lower() for l in f.read_text(encoding="utf-8").splitlines()
                                if l.strip() and not l.startswith("#")]
        except Exception:
            pass
        # district forms: (form text, district official name, is_centre)
        self.district_forms = []
        self.district_names = []
        self.district_short = {}
        for d in cfg.districts:
            name = d["district"].strip()
            self.district_names.append(name)
            if "район" in name:
                self.district_short[name] = normalise(d["short"])
            forms = {name, d["short"].strip(), d["centre"].strip()}
            forms |= {a.strip() for a in d.get("aliases", "").split(";") if a.strip()}
            for f in forms:
                self.district_forms.append((f, name, f == d["centre"].strip()))
        self.settlement_to_district = {}
        for s in cfg.settlements:
            self.add_settlement(s["settlement"], s["district"])
        for d in cfg.districts:
            self.settlement_to_district[normalise(d["centre"])] = d["district"].strip()

    def add_settlement(self, settlement, district):
        """Teach a town/village -> district (from settlements.csv and from the site register)."""
        settlement, district = (settlement or "").strip(), (district or "").strip()
        key = normalise(settlement)
        if len(key) < 4 or not district or district not in self.district_names or key in self.settlement_to_district:
            return
        self.settlement_to_district[key] = district
        self.district_forms.append((settlement, district, False))

    # ---------- cleaning ----------
    def clean(self, text):
        t = str(text or "")
        for rx in IGNORE_RES:
            t = rx.sub(lambda m: " " * len(m.group(0)), t)
        low = t.lower()
        for ph in self.ignore:
            idx = low.find(ph)
            while idx >= 0:
                t = t[:idx] + " " * len(ph) + t[idx + len(ph):]
                low = t.lower()
                idx = low.find(ph)
        return t

    # ---------- numbers ----------
    @staticmethod
    def reg_numbers(text):
        return list(dict.fromkeys(REG_RE.findall(str(text or ""))))

    @staticmethod
    def cadastral_numbers(text):
        return list(dict.fromkeys(CAD_RE.findall(str(text or ""))))

    # ---------- districts ----------
    def canon_district(self, name):
        """A real district name, or "" - so "д. Беглово" (a village) can never become a district folder."""
        name = (name or "").strip()
        if not name:
            return ""
        if name in self.district_names:
            return name
        found = self.find_districts(name)
        if found:
            best = max(found, key=found.get)
            if found[best] >= 0.8:
                return best
        return self.district_of_settlement(name) or ""

    def find_districts(self, text):
        """Return {district: score} for districts/centres named in the text."""
        text = self.clean(text)
        text = STREET_USE.sub(lambda m: " " * len(m.group(0)), text)
        if not normalise(text):
            return {}
        found = {}
        # an explicit "Батецкий район" is the strongest district clue
        for m in DISTRICT_PHRASE.finditer(text):
            word = normalise(m.group(1))
            for district, short in self.district_short.items():
                if short and word[:5] == short[:5] and abs(len(word) - len(short)) <= 3:
                    found[district] = 1.0
        stop = {"район", "district", "region", "raion", "rayon", "р", "н"}
        for form, district, is_centre in self.district_forms:
            ntoks = len(normalise(form).split())
            if phrase_score(form, text, stop) >= 1.0:
                # longer (more specific) forms win: "Великий Новгород" beats "Новгородский"
                score = round(0.7 + 0.1 * ntoks, 2)
                found[district] = max(found.get(district, 0), min(score, 1.0))
        # a district named after the city ("Новгородский" matches "Новгород"): prefer the city
        # unless the district is named explicitly (region.yaml: city, city_district, city_district_pattern)
        if self.city in found and self.city_district in found and self.city_district_re:
            if not re.search(self.city_district_re, normalise(text) + " " + translit(text)):
                found.pop(self.city_district)
        return found

    def best_district(self, text):
        found = self.find_districts(text)
        if not found:
            return "", 0.0
        best = sorted(found.items(), key=lambda kv: kv[1], reverse=True)
        if len(best) > 1 and best[0][1] == best[1][1]:
            return "", 0.0  # ambiguous
        return best[0]

    def district_of_settlement(self, settlement):
        key = normalise(settlement)
        if key in self.settlement_to_district:
            return self.settlement_to_district[key]
        for s, d in self.settlement_to_district.items():
            if s and (key.startswith(s) or s.startswith(key)) and min(len(s), len(key)) >= 4:
                return d
        return ""

    # ---------- addresses ----------
    def find_addresses(self, text, place_hint=""):
        """Return list of dicts {settlement, street, house, raw, key}."""
        text = self.clean(text)
        out = []
        has_place = bool(place_hint) or bool(SETTLEMENT_RE.search(text)) or any(
            s and phrase_score(s, text) >= 1.0 for s in self.settlement_to_district)
        patterns = [(ADDR_TYPED, "typed"), (ADDR_POSTFIX, "typed"), (ADDR_PLAIN, "plain")] + ([(ADDR_CAP, "cap")] if has_place else [])
        for rx, kind in patterns:
            for m in rx.finditer(text):
                street, house = m.group(1).strip(" .,"), m.group(2).replace(" ", "").lower()
                if not house or int(re.match(r"\d+", house).group()) == 0:
                    continue
                if kind != "typed" and street.lower() in NOT_STREETS:
                    continue
                if kind == "cap" and (normalise(street) in self.settlement_to_district or
                                      self.district_of_settlement(street)):
                    continue  # "Валдай 2023" is a town + year, not an address
                window = text[max(0, m.start() - 80):m.start()]
                after = text[m.end():m.end() + 40]
                settlement = ""
                sm = list(SETTLEMENT_RE.finditer(window))
                if sm:
                    settlement = sm[-1].group(1)
                else:
                    for win in (window, after):
                        for s in sorted(self.settlement_to_district, key=len, reverse=True):
                            if s and phrase_score(s, win) >= 1.0:
                                settlement = s.title()
                                break
                        if settlement:
                            break
                out.append({"settlement": settlement, "street": street, "house": house,
                            "raw": m.group(0).strip(), "kind": kind, "start": m.start(),
                            "before": text[max(0, m.start() - 150):m.start()],
                            "key": self.address_key(settlement, street, house)})
        # de-duplicate by key, prefer typed matches
        seen, result = set(), []
        order = {"typed": 0, "plain": 1, "cap": 2}
        for a in sorted(out, key=lambda a: order[a["kind"]]):
            k = a["key"].split("|", 1)[1]
            if k not in seen:
                seen.add(k)
                result.append(a)
        return result

    @staticmethod
    def street_stem(street):
        words = [w for w in latin_norm(translit(street)).split() if w not in
                 {translit(x) for x in STREET_TYPE_WORDS} | {"ulitsa", "ul", "street", "st", "prospekt"}]
        return " ".join(w[:max(4, len(w) - 3)] for w in words)

    def address_key(self, settlement, street, house):
        s = normalise(settlement).split()
        s = translit(s[0])[:6] if s else ""
        return f"{s}|{self.street_stem(street)}|{str(house).replace(' ', '').lower()}"

    def parse_full_address(self, full):
        """Split a register address like 'Новгородская обл., г. Валдай, ул. Советская, д. 27'."""
        full = str(full or "")
        addrs = self.find_addresses(full)
        settlement = ""
        sm = list(SETTLEMENT_RE.finditer(self.clean(full)))
        if sm:
            settlement = sm[0].group(1)
        if addrs:
            a = addrs[0]
            if not a["settlement"] and settlement:
                a["settlement"] = settlement
                a["key"] = self.address_key(settlement, a["street"], a["house"])
            return a
        return {"settlement": settlement, "street": "", "house": "", "raw": full, "key": ""}


# «Актовый зал учительской семинарии, кон. XIX - нач. XX вв.» after "объект культурного наследия ..."
HERITAGE_NAME = re.compile(r"объект\w*\s+(?:культурного\s+наследия|археологического\s+наследия)?[^«»]{0,140}?«([^«»]{4,160})»",
                           re.I)
DATING_TAIL = re.compile(r"[,\s]+(?:(?:кон|нач|сер|перв\w*|втор\w*|последн\w*|рубеж)\.?\s|[XVI]+\s*[-–]|[XVI]+\s*в|\d{3,4}\s*[-–гх]).*$",
                         re.I)


def heritage_name_near(text, raw_address=""):
    """The quoted name of the heritage object, preferring the one closest before the address."""
    names = [(m.start(), m.group(1)) for m in HERITAGE_NAME.finditer(text or "")]
    if not names:
        return ""
    pos = text.find(raw_address) if raw_address else -1
    if pos > 0:
        before = [n for n in names if n[0] < pos]
        names = before or names
        name = before[-1][1] if before else names[0][1]
    else:
        name = names[0][1]
    name = DATING_TAIL.sub("", name).strip(" ,.-–")
    return name if len(name) >= 4 else ""
