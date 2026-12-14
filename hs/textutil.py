"""Text helpers: normalising Russian/English text, transliteration, fuzzy matching."""
import re
from difflib import SequenceMatcher

try:
    from rapidfuzz import fuzz as _fuzz
except ImportError:  # works without rapidfuzz, just a little slower
    _fuzz = None

RU2LAT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh", "з": "z", "и": "i",
          "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s",
          "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
          "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya"}


def normalise(text):
    """lower-case, ё->е, everything that isn't a letter/digit becomes a space."""
    text = str(text or "").lower().replace("ё", "е")
    return re.sub(r"[^0-9a-zа-я]+", " ", text).strip()


def latin_norm(text):
    """Make different Latin spellings of Russian names comparable
    (Batetskiy / Batetsky / Batetskij -> batetsky)."""
    t = normalise(text)
    t = t.replace("kh", "h").replace("j", "y").replace("w", "v").replace("x", "ks")
    t = t.replace("y", "i")                       # valday / valdai, -sky / -skiy
    t = re.sub(r"i{2,}", "i", t).replace("ie", "e")  # -skii -> -ski, yuriev -> iurev
    return t


def translit(text):
    return latin_norm("".join(RU2LAT.get(ch, ch) for ch in normalise(text)))


def has_cyrillic(text):
    return bool(re.search(r"[а-яА-ЯёЁ]", str(text or "")))


def tokens(text, stop=frozenset(), min_len=3):
    return [t for t in normalise(text).split() if len(t) >= min_len and not t.isdigit() and t not in stop]


def same_word(a, b):
    """Treat word forms as equal by comparing their beginnings
    (нередица/нередице, спас/спаса, софийский/софийского, valday/valdai)."""
    if min(len(a), len(b)) < 4:
        return a == b
    k = max(4, min(len(a), len(b)) - 2)
    return a[:k] == b[:k]


def ratio(a, b):
    if _fuzz:
        return _fuzz.ratio(a, b) / 100
    return SequenceMatcher(None, a, b).ratio()


def phrase_score(phrase, text, stop=frozenset()):
    """How well a name/alias (phrase) is present in a text, 0..1.
    Compared both as written and transliterated (Нередица = Nereditsa)."""
    best = 0.0
    for conv in (normalise, translit):
        ptoks = [t for t in tokens(conv(phrase), stop)]
        if not ptoks:
            continue
        ttoks = tokens(conv(text), stop)
        if not ttoks:
            continue
        hits = sum(1 for p in ptoks if any(same_word(p, t) for t in ttoks))
        best = max(best, hits / len(ptoks))
        if best == 1.0:
            break
    return best


# Short keywords must be the WORD itself plus a grammar ending: "иск" = иска, иском - but not "искусство";
# "форма" = формы, форме - but not "формат". Long keywords (6+ letters) match any word start, as before.
RU_ENDINGS = {"", "а", "я", "у", "ю", "е", "и", "ы", "о", "ь", "й", "ой", "ей", "ом", "ем", "ам", "ям", "ах", "ях",
              "ами", "ями", "ов", "ев", "ую", "юю", "ая", "яя", "ое", "ее", "ые", "ие", "ых", "их", "ым", "им",
              "ого", "его", "ому", "ему", "ыми", "ими", "ый", "ий", "ою", "ею"}
LAT_ENDINGS = {translit(e) for e in RU_ENDINGS if translit(e) != "" or e == ""} | {"s", "es", "ed"}
SHORT_KEYWORD = 5


def word_match(kw, tok, endings):
    if len(kw) > SHORT_KEYWORD:
        return tok.startswith(kw)
    return tok.startswith(kw) and tok[len(kw):] in endings


def keyword_hits(keywords, text):
    """Count keywords (word starts; multi-word keywords need every part) found in text.
    Works for Russian and Latin-letter text."""
    toks = set(normalise(text).split())
    toks_lat = set(translit(text).split())
    hits = 0
    for kw in dict.fromkeys(normalise(k) for k in keywords):
        parts = kw.split()
        if not parts:
            continue
        ok_ru = all(any(word_match(p, t, RU_ENDINGS) for t in toks) for p in parts)
        lat_parts = [translit(p) for p in parts if len(translit(p)) >= 3]
        ok_lat = len(lat_parts) == len(parts) and all(any(word_match(p, t, LAT_ENDINGS) for t in toks_lat)
                                                      for p in lat_parts)
        if ok_ru or ok_lat:
            hits += len(parts)  # multi-word matches count more
    return hits


YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")
DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-]((?:19|20)\d{2})(?!\d)")


def find_year(*texts):
    for t in texts:
        if not t:
            continue
        m = DATE_RE.search(t)
        if m:
            return m.group(3)
        m = YEAR_RE.search(t)
        if m:
            return m.group(1)
    return ""


SAFE_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_folder_name(name, max_len=90):
    """A name Windows accepts as a folder name."""
    name = SAFE_RE.sub(" ", str(name)).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    return (name[:max_len].rstrip(" .") or "Unnamed")
