"""Reproduces a real run: EMPTY register + AI answers like qwen3.5 gave (town-only names, generic names, 'Other')."""
import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tests"))
from hs.config import Config  # noqa: E402
from hs.pipeline import Engine  # noqa: E402
import make_test_archive  # noqa: E402


class QwenLike:
    backend = "fake"
    calls = 0
    last_error = ""

    def ready(self):
        return True

    def analyse_document(self, file_name, folders, text, districts, site_types, admin_cats):
        self.calls += 1
        t = (text or "") + " " + file_name

        def site(name, address, settlement, district, conf=0.9, dt="03_Inspection_and_condition"):
            return {"is_site_specific": True, "sites": [{"name": name, "address": address, "settlement": settlement,
                    "district": district}], "district": district, "doc_type": dt, "admin_category": "none",
                    "person": "", "organisation": "", "date": "", "confidence": conf, "summary": ""}
        if "Советская 27" in t or "Советская, д. 27" in t:
            return site("Валдай", "Советская 27", "Валдай", "Валдайский район")          # town-only name
        if "Луначарского" in t:
            return site("Объект культурного наследия", "ул. Луначарского, д. 10", "Старая Русса", "Старорусский район")
        if "Свободы" in t:
            return site("Жилой дом", "ул. Свободы, д. 13", "Валдай", "Валдайский район", dt="10_Legal_and_court")
        return {"is_site_specific": False, "sites": [], "district": "", "doc_type": "unknown",
                "admin_category": "Other_Administrative", "person": "", "organisation": "", "date": "",
                "confidence": 0.7, "summary": ""}

    def classify_folder(self, *a):
        return None


cfg = Config(BASE / "tests" / "config_test.yaml")
if cfg.database.parent.exists():
    shutil.rmtree(cfg.database.parent)
cfg.raw["paths"]["sites_file"] = "none.csv"
cfg.sites_file = BASE / "tests" / "none.csv"
src = make_test_archive.build(BASE / "test_archive")
e = Engine(cfg, use_ai=False, verbose=False)
ai = QwenLike()
e.ai = e.brain.ai = e.roles.ai = ai
e.process_tree(src, src)
print(f"AI calls: {ai.calls}  stats: {e.stats}")
for r in e.db.q("SELECT file_name, dest_path, reason FROM files WHERE status!='skipped' ORDER BY source_rel"):
    print(f"  {r['file_name'][:40]:40} -> {str(Path(r['dest_path']).parent.relative_to(cfg.archive))[:75]}")
print("\nFolder 'Валдай' role:", e.roles.classify("Валдай", allow_ai=False)["role"])
print("Sites created:", [e.registry.folder_name(s) for s in e.registry.sites.values()])
e.close()
