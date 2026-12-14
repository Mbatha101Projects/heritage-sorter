"""
Check the local AI works:   python test_ai.py
Optional: python test_ai.py "path\\to\\some\\document.docx"   (asks the AI about a real file)
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.ai import AIClient  # noqa: E402
from hs.config import Config  # noqa: E402
from hs.extractor import Extractor  # noqa: E402
from hs.places import Places  # noqa: E402

SAMPLE = """ИНСПЕКЦИЯ ГОСУДАРСТВЕННОЙ ОХРАНЫ КУЛЬТУРНОГО НАСЛЕДИЯ НОВГОРОДСКОЙ ОБЛАСТИ
ул. Мерецкова-Волосова, д.6, Великий Новгород, 173007
АКТ технического состояния объекта культурного наследия регионального значения
«Дом купца Овсянникова, конец XIX в.», расположенного по адресу: Новгородская область,
г. Валдай, ул. Советская, д. 27. Дата осмотра: 14.05.2024. Состояние: неудовлетворительное,
требуется ремонт кровли. Инспектор: Петров А.В."""

cfg = Config()
ai = AIClient(cfg)
ok, msg = ai.available()
print(msg)
if not ok:
    print("\nFix: start Ollama, then run:  ollama pull " + cfg.ai.get("model", "qwen3.5:9b"))
    sys.exit(1)
name, text = "2_5211045229955676973.docx", SAMPLE
if len(sys.argv) > 1:
    p = Path(sys.argv[1])
    res = Extractor(cfg).extract(p)
    print(f"Read {p.name}: {res}")
    name, text = p.name, res.text
places = Places(cfg)
t0 = time.time()
out = ai.analyse_document(name, ["Петров А.В"], text, places.district_names, cfg.site_type_folders, cfg.admin_folders)
print(f"\nAnswer in {time.time() - t0:.1f} s:")
print(json.dumps(out, ensure_ascii=False, indent=2) if out else f"No answer: {ai.last_error}")
if out and len(sys.argv) == 1:
    good = out.get("is_site_specific") and out.get("district") == "Валдайский район" and \
           any("Советская" in (s.get("address") or "") for s in out.get("sites", []))
    print("\nLooks right!" if good else "\nCheck the answer: expected a site at Valdai, Sovetskaya 27, Валдайский район.")
