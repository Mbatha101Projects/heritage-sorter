"""Local AI (Ollama or KoboldCpp). Nothing leaves the computer.

The AI never touches files. It only reads text and fills in a form:
which site(s), address, district, document type, admin category, person, date, confidence."""
import hashlib
import json
import re

import requests

DOC_PROMPT = """You sort documents of the {organisation}
({organisation_local}).
Read the information and fill in the JSON form. Rules:
- Use ONLY facts present in the folder path, file name or text. Never invent names or addresses. Use "" when unknown.
- "sites": heritage objects / buildings / addresses the document is ABOUT (not the inspectorate's own address,
  not the addresses of people). Give the object name as written (in Russian), its address and settlement if present.
  Several sites only if the document really covers several.
- "is_site_specific": true if the document is about particular heritage site(s); false for general administration
  (staff, regulations, templates, general letters, court cases not about a specific object).
- "district": one of the districts listed below, or "".
- "doc_type": one of the site document types listed below (use it when is_site_specific is true), else "unknown".
- "admin_category": one of the admin categories listed below (use it when is_site_specific is false), else "none".
  Use "not_related" when the document has nothing to do with the inspectorate's work
  (adverts, event posters, invitations, training/marketing slides, private or personal files).
- "person": employee or person the document is mainly about (for HR / powers of attorney), else "".
- "organisation": main other organisation (for letters), else "".
- "date": document date as YYYY-MM-DD or YYYY, else "".
- "confidence": 0.0-1.0, how sure you are about the site(s) (or the category if not site-specific).
- "summary": one short sentence in English describing the document.

Districts: {districts}
Site document types: {site_types}
Admin categories: {admin_cats}

Folder path: {folders}
File name: {file_name}
Text (may be OCR, may be cut):
<<<
{text}
>>>"""

FOLDER_PROMPT = """You help sort an archive of the {organisation}.
Decide what this FOLDER NAME represents. Return JSON with:
- "role": one of "district" (a district of {region_name}), "settlement" (a town or village),
  "site" (one heritage object/building/address), "person" (an employee's personal work folder, usually a surname),
  "topic" (a kind of documents, e.g. reports, photos, claims), "generic" (meaningless, e.g. 'New folder', a year).
- "value": for district/settlement: the district from the list; for topic: one category code from the lists
  prefixed with "site:" or "admin:"; for site: the object name; for person: the name; else "".
- "confidence": 0.0-1.0
- "why": a few words.

Districts: {districts}
Site document types: {site_types}
Admin categories: {admin_cats}

Folder name: {name}
Some items inside: {children}"""

DOC_SCHEMA = {
    "type": "object",
    "properties": {
        "is_site_specific": {"type": "boolean"},
        "sites": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "address": {"type": "string"},
            "settlement": {"type": "string"}, "district": {"type": "string"}},
            "required": ["name", "address", "settlement", "district"]}},
        "district": {"type": "string"},
        "doc_type": {"type": "string"},
        "admin_category": {"type": "string"},
        "person": {"type": "string"},
        "organisation": {"type": "string"},
        "date": {"type": "string"},
        "confidence": {"type": "number"},
        "summary": {"type": "string"},
    },
    "required": ["is_site_specific", "sites", "district", "doc_type", "admin_category", "person",
                 "organisation", "date", "confidence", "summary"],
}

FOLDER_SCHEMA = {
    "type": "object",
    "properties": {"role": {"type": "string"}, "value": {"type": "string"},
                   "confidence": {"type": "number"}, "why": {"type": "string"}},
    "required": ["role", "value", "confidence", "why"],
}


class AIClient:
    def __init__(self, cfg):
        self.cfg = cfg
        a = cfg.ai
        self.backend = (a.get("backend") or "none").lower()
        self.model = a.get("model", "qwen3.5:9b")
        self.timeout = int(a.get("timeout_seconds", 180))
        self.max_chars = int(a.get("max_text_chars", 3500))
        self.url = (a.get("ollama_url") if self.backend == "ollama" else a.get("koboldcpp_url")) or ""
        self.url = self.url.rstrip("/")
        self._ok = None
        self._think_supported = True
        r = getattr(cfg, "region", {}) or {}
        self.org = {"organisation": r.get("organisation", "heritage protection inspectorate"),
                    "organisation_local": r.get("organisation_local", ""),
                    "region_name": r.get("name", "the region")}
        self.calls = 0
        self.cached = 0
        self.last_error = ""

    # ---------- status ----------
    def available(self):
        if self.backend == "none":
            return False, "AI switched off in config (ai.backend: none)"
        try:
            if self.backend == "ollama":
                r = requests.get(f"{self.url}/api/tags", timeout=5)
                names = [m.get("name", "") for m in r.json().get("models", [])]
                base = self.model.split(":")[0]
                if not any(n == self.model or n.startswith(self.model) or
                           (":" not in self.model and n.split(":")[0] == base) for n in names):
                    return False, f"model '{self.model}' not downloaded - run: ollama pull {self.model}  (have: {names})"
                return True, f"Ollama ready with {self.model}"
            r = requests.get(f"{self.url}/api/v1/model", timeout=5)
            return True, f"KoboldCpp ready ({r.json().get('result', 'model loaded')})"
        except Exception as e:
            return False, f"cannot reach {self.backend} at {self.url}: {e}"

    def ready(self):
        if self._ok is None:
            self._ok, msg = self.available()
            if not self._ok:
                self.last_error = msg
                print(f"[AI] not used: {msg}")
        return self._ok

    # ---------- calls ----------
    def _chat(self, prompt, schema):
        """Ask the model - or reuse the answer if exactly the same question was asked before
        (same model, same file name, folders and text). Answers live in cache/ai/, outside output/."""
        key = hashlib.sha256(json.dumps([self.backend, self.model, prompt, schema], ensure_ascii=False,
                                        sort_keys=True).encode("utf-8")).hexdigest()
        cdir = self.cfg.cache / "ai"
        cfile = cdir / f"{key}.json"
        if cfile.exists():
            try:
                self.cached += 1
                return json.loads(cfile.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        res = self._chat_live(prompt, schema)
        if isinstance(res, dict):
            try:
                cdir.mkdir(parents=True, exist_ok=True)
                cfile.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return res

    def _chat_live(self, prompt, schema):
        self.calls += 1
        messages = [{"role": "user", "content": prompt}]
        if self.backend == "ollama":
            body = {"model": self.model, "messages": messages, "stream": False, "format": schema,
                    "options": {"temperature": 0, "num_ctx": 6144, "num_predict": 600}}
            if self._think_supported:
                body["think"] = False   # Qwen3.5 'thinks' by default - not needed for filling a form
            r = requests.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            if r.status_code == 400 and "think" in r.text.lower() and self._think_supported:
                self._think_supported = False
                body.pop("think", None)
                r = requests.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "")
        else:
            body = {"model": "koboldcpp", "messages": [{"role": "system", "content":
                    "Answer with one JSON object only, no other text."}] + messages,
                    "temperature": 0, "max_tokens": 900}
            r = requests.post(f"{self.url}/v1/chat/completions", json=body, timeout=self.timeout)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        return _parse_json(content)

    def _org(self):
        return self.org

    def analyse_document(self, file_name, folders, text, districts, site_types, admin_cats):
        if not self.ready():
            return None
        prompt = DOC_PROMPT.format(**self._org(), districts="; ".join(districts), site_types=", ".join(site_types),
                                   admin_cats=", ".join(admin_cats), folders=" / ".join(folders) or "(none)",
                                   file_name=file_name, text=(text or "(no text could be read)")[:self.max_chars])
        try:
            res = self._chat(prompt, DOC_SCHEMA)
        except Exception as e:
            self.last_error = f"AI error: {e}"
            return None
        if not isinstance(res, dict):
            return None
        res["confidence"] = max(0.0, min(1.0, float(res.get("confidence") or 0)))
        if res.get("doc_type") not in site_types:
            res["doc_type"] = "unknown"
        if res.get("admin_category") not in list(admin_cats) + ["not_related"]:
            res["admin_category"] = "none"
        if res.get("district") not in districts:
            res["district"] = ""
        res["sites"] = [s for s in (res.get("sites") or []) if isinstance(s, dict) and
                        (s.get("name") or s.get("address"))][:6]
        return res

    def classify_folder(self, name, children, districts, site_types, admin_cats):
        if not self.ready():
            return None
        prompt = FOLDER_PROMPT.format(**self._org(), districts="; ".join(districts), site_types=", ".join(site_types),
                                      admin_cats=", ".join(admin_cats), name=name,
                                      children=", ".join(children[:15]) or "(unknown)")
        try:
            res = self._chat(prompt, FOLDER_SCHEMA)
        except Exception as e:
            self.last_error = f"AI error: {e}"
            return None
        return res if isinstance(res, dict) else None


def _parse_json(content):
    content = re.sub(r"<think>.*?</think>", "", content or "", flags=re.S).strip()
    content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.M).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None
