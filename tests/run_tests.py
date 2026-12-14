"""
Full test of the system on the fake archive (no real data needed):
    python tests/run_tests.py
1) rules only  2) with a stand-in AI (checks the AI path without Ollama)  3) review actions
4) report + structure preview. Prints PASS/FAIL per check.
"""
import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "tests"))
from hs.actions import Actions  # noqa: E402
from hs.config import Config  # noqa: E402
from hs.pipeline import Engine  # noqa: E402
from hs.preview import build_preview  # noqa: E402
from hs.report import write_outputs  # noqa: E402
import make_test_archive  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   ({detail})" if detail and not ok else ""))


def dest_of(e, name):
    r = e.db.one("SELECT dest_path, status, extra_paths FROM files WHERE file_name=? ORDER BY id DESC", (name,))
    if not r:
        return "", ""
    try:
        return str(Path(r["dest_path"]).relative_to(e.cfg.archive)).replace("\\", "/"), r["status"]
    except ValueError:
        return r["dest_path"], r["status"]


CURRENT = []


def fresh_engine(ai=None):
    cfg = Config(BASE / "tests" / "config_test.yaml")
    for old in CURRENT:      # close the previous run's database first (Windows locks open files)
        old.close()
    CURRENT.clear()
    if cfg.database.parent.exists():
        shutil.rmtree(cfg.database.parent)
    e = Engine(cfg, use_ai=False, verbose=False)
    e.registry.sync_from_csv(BASE / "tests" / "test_sites.csv")
    e.registry.reload()
    if ai:
        e.ai = e.brain.ai = e.roles.ai = ai
        cfg.ai["classify_unknown_folders"] = True
    CURRENT.append(e)
    return e


class FakeAI:
    """Stands in for Ollama: answers like the real model would for the test documents."""
    backend = "fake"
    calls = 0
    last_error = ""

    def ready(self):
        return True

    def analyse_document(self, file_name, folders, text, districts, site_types, admin_cats):
        self.calls += 1
        t = (text or "") + " " + file_name
        if "Короцко" in t:
            return {"is_site_specific": True, "sites": [{"name": "Церковь Николая Чудотворца", "address": "",
                    "settlement": "Короцко", "district": "Валдайский район"}], "district": "Валдайский район",
                    "doc_type": "03_Inspection_and_condition", "admin_category": "none", "person": "",
                    "organisation": "", "date": "2024", "confidence": 0.85, "summary": "Inspection of a church"}
        if "автодороги" in t:
            return {"is_site_specific": True, "sites": [{"name": "Капитальный ремонт участка автодороги Окуловка – Любытино",
                    "address": "", "settlement": "", "district": "Любытинский район", "reg_number": ""}],
                    "district": "Любытинский район", "doc_type": "04_Project_and_restoration",
                    "admin_category": "none", "person": "", "organisation": "ООО ИЦ Поиск", "date": "2018",
                    "confidence": 0.9, "summary": "Reply about a road repair project"}
        if "Quake" in t:
            return {"is_site_specific": False, "sites": [], "district": "", "doc_type": "unknown",
                    "admin_category": "not_related", "person": "", "organisation": "", "date": "2025",
                    "confidence": 0.9, "summary": "A gaming tournament poster"}
        return {"is_site_specific": False, "sites": [], "district": "", "doc_type": "unknown",
                "admin_category": "none", "person": "", "organisation": "", "date": "", "confidence": 0.2,
                "summary": "unclear"}

    def classify_folder(self, name, children, districts, site_types, admin_cats):
        if name == "Белоусов":
            return {"role": "person", "value": "Белоусов", "confidence": 0.8, "why": "a surname"}
        return None


def main():
    src = make_test_archive.build(BASE / "test_archive")
    make_test_archive.make_docx(src / "Белоусов" / "акт Короцко 2024.docx", "Акт осмотра церкви в д. Короцко.")
    make_test_archive.make_docx(src / "Белоусов" / "фотофиксация церкви Николая Чудотворца.docx",
                                "Фотофиксация. Церковь Николая Чудотворца, д. Короцко.")

    # cases found in the real archive (Nov 2026)
    mk = make_test_archive.make_docx
    mk(src / "Крестецкая 3" / "Выписка из предостережения, Старая Русса, Крестецкая 3.docx",
       "Выписка из предостережения о недопустимости нарушения обязательных требований.",
       "В ходе проведения выездного обследования объекта культурного наследия регионального значения "
       "«Дом Петрова», последняя треть XIX в. Старорусский округ, г. Старая Русса, ул. Крестецкая, д. 3.")
    mk(src / "Демянский район" / "Схема расположения земельного участка.docx",
       "Схема расположения земельного участка или земельных участков на кадастровом плане территории.",
       "Условный номер земельного участка: 53:05:0000000:ЗУ1. Площадь земельного участка: 1299 кв.м.")
    mk(src / "Школа 21" / "турнир_афиша.docx", "Турнир по Quake 3 Arena в Великом Новгороде!",
       "Школа 21 собирает всех ценителей золотой классики киберспорта. Формат турнира - путь чемпиона.",
       "Призовой фонд 50 000 рублей. Участие бесплатное.")
    head = "КОМИТЕТ ГОСУДАРСТВЕННОЙ ОХРАНЫ КУЛЬТУРНОГО НАСЛЕДИЯ НОВГОРОДСКОЙ ОБЛАСТИ. на № 623 от 21.03.2018."
    mk(src / "Большаева" / "!ПИСЬМА 2018" / "апрель" / "МУП Старорусское жкх ул ул иск 623 ул Свердлова отсутствуют.docx",
       head + " О согласовании земляных работ.",
       "Инспекция государственной охраны культурного наследия Новгородской области рассмотрела запрос о согласовании "
       "производства земляных работ и сообщает, что на земельном участке по адресу: г. Старая Русса, ул. Свердлова, "
       "д. 97, известные объекты культурного наследия отсутствуют. Начальник инспекции А.Ю. Зайцев")
    mk(src / "2018" / "ООО ИЦ Поиск кап ремонт мостов в дополнение к письму кн 4356 и.docx",
       head + " О предоставлении информации.",
       "Инспекция рассмотрела запрос о предоставлении сведений о наличии объектов культурного наследия на территории "
       "объекта проектирования «Капитальный ремонт участка автодороги Окуловка – Любытино км 68+235» в Любытинском "
       "районе и сообщает, что в границах проектируемого объекта отсутствуют объекты культурного наследия. "
       "Начальник инспекции А.Ю. Зайцев")
    mk(src / "Старорусский район" / "Морозовой о стоимости ущерба (Ст. Русса, Пушкинская, 12).docx",
       "КОМИТЕТ ГОСУДАРСТВЕННОЙ ОХРАНЫ КУЛЬТУРНОГО НАСЛЕДИЯ. О повреждении памятника археологии.",
       "Уважаемая Елена Владимировна! Комитет сообщает, что на территории объекта культурного наследия "
       "(памятника археологии) по адресу: г. Старая Русса, ул. Пушкинская, д. 12, зафиксирован факт производства "
       "земляных работ. Заместитель председателя комитета Т.Е. Худякова")
    mk(src / "Валдайский район" / "01.03.2016 № 102 Актовый зал учительской семинарии.docx",
       "КОМИТЕТ ГОСУДАРСТВЕННОЙ ОХРАНЫ КУЛЬТУРНОГО НАСЛЕДИЯ НОВГОРОДСКОЙ ОБЛАСТИ. ПРИКАЗ от 01 марта 2016 года № 102. "
       "О включении в единый государственный реестр объектов культурного наследия.",
       "1. Включить в единый государственный реестр объектов культурного наследия в качестве объекта культурного "
       "наследия регионального значения объект «Актовый зал учительской семинарии, кон. XIX - нач. XX вв.», "
       "расположенный по адресу: Великий Новгород, пр. Корсунова, д. 54. Председатель комитета С.Н. Кузьменко")
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["№ п/п", "Регистрационный\nномер", "Наименование объекта культурного наследия", "Адрес"])
    for i, (nm, ad) in enumerate([("Часовня", "г. Валдай, пр. Комсомольский, д. 2"),
                                  ("Церковь Георгия", "г. Старая Русса, Георгиевская ул., дом 26"),
                                  ("Церковь Мины", "г. Старая Русса, Георгиевская ул., д. 44"),
                                  ("Церковь Николая", "г. Старая Русса, Красных Командиров ул., д. 8"),
                                  ("Церковь Троицы", "г. Старая Русса, Тимура Фрунзе ул., д. 18"),
                                  ("Дом Достоевского", "г. Старая Русса, Достоевского наб., д. 42")]):
        ws.append([i + 1, f"53151037691{i:04d}", nm, "Новгородская область, " + ad])
    (src / "2017").mkdir(exist_ok=True)
    wb.save(str(src / "2017" / "ОКН ФЗ_Список.xlsx"))

    print("\n1) Rules only")
    e = fresh_engine()
    e.process_tree(src, src)
    expect = {
        "2024-05-14.docx": "Великий Новгород/Здание телефонной станции",
        "акт_ст_русса.docx": "Старорусский район/Жилой дом Луначарского",
        "2_5211045229955676973.docx": "Валдайский район/Дом купца Овсянникова",
        "Доверенность №6 Петров А.В..pdf": "_Administrative/Powers_of_Attorney",
        "Заявление на отпуск + мат помощь май 2025.docx": "_Administrative/HR_and_Employees",
        "претензия ООО Строй.docx": "_Administrative/Legal_and_Court",
        "Образец письма о выявленном объекте.docx": "_Administrative/Templates_and_Samples",
        "протокол коллегии.docx": "_Administrative/Meetings_and_Board",
        "иск о понуждении.docx": "Валдайский район/Жилой дом (Валдай, Свободы 13)/10_Legal",
        "предписание 15.docx": "Боровичский район/Торговые ряды",
        "Свободы 13.pdf": "Валдайский район/Жилой дом (Валдай, Свободы 13)/01_Ownership",
        "план посещения.docx": "Батецкий район/_District_General",
        "Мойка школа акт осмотра.docx": "Батецкий район/Здание земской школы",
        "DSC_100.jpg": "Боровичский район/Торговые ряды (Боровичи, Спасская 1)/08_Photos/Торговые ряды Боровичи фото",
        "IMG_2000.jpg": "Великий Новгород/Музей деревянного зодчества Витославлицы",
        "фото1.jpg": "Валдайский район/Дом купца Овсянникова (Валдай, Советская 27)/08_Photos",
        "Горнешно отчет.pdf": "Боровичский район/_District_General",
        "Журнал Наследие выпуск 3 2023.pdf": "_Administrative/Publications_and_Media",
        "статья о деревянном зодчестве.docx": "_Administrative/Publications_and_Media",
        "Информация по ОКН Валдай Советская 27 (копия).docx": "_Duplicates",
        "акт.docx": None,
    }
    for name, prefix in expect.items():
        if prefix is None:
            continue
        dest, status = dest_of(e, name)
        check(f"{name[:45]:45} -> {prefix[:55]}", dest.startswith(prefix), dest)
    d, _ = dest_of(e, "Выписка из предостережения, Старая Русса, Крестецкая 3.docx")
    check("street 'Крестецкая' is not Крестецкий район; предостережение -> 11",
          d.startswith("Старорусский район") and "11_Control" in d, d)
    d, _ = dest_of(e, "Схема расположения земельного участка.docx")
    check("land-plot scheme -> 07, no placeholder 'N00..' site", "07_Boundaries" in d and "/N0" not in d, d)
    d, _ = dest_of(e, "турнир_афиша.docx")
    check("tournament poster is not a template ('формат' is not 'форма')", "Templates" not in d, d)
    d, _ = dest_of(e, "ОКН ФЗ_Список.xlsx")
    check("list of many sites -> Lists_and_Registers (not copied into 6 folders)",
          d.startswith("_Administrative/Lists_and_Registers"), d)
    d, _ = dest_of(e, "01.03.2016 № 102 Актовый зал учительской семинарии.docx")
    check("address town beats the folder's district; site named from «...»",
          d.startswith("Великий Новгород/Актовый зал учительской семинарии"), d)
    d, _ = dest_of(e, "МУП Старорусское жкх ул ул иск 623 ул Свердлова отсутствуют.docx")
    check("'О согласовании земляных работ' letter -> Correspondence (not Legal, not review)",
          "Correspondence" in d and "Legal" not in d and not d.startswith("_Review"), d)
    d, _ = dest_of(e, "Морозовой о стоимости ущерба (Ст. Русса, Пушкинская, 12).docx")
    check("letter mentioning 'территория' -> 09_Correspondence, not 07", "Correspondence" in d, d)
    r = e.db.one("SELECT extra_paths FROM files WHERE file_name='Отчёт о мониторинге 2024.docx'")
    check("multi-site report copied to the 2 other sites", r and r["extra_paths"].count("Отчёт") == 2, r and r["extra_paths"])
    sig = list(e.cfg.archive.rglob("Доверенность №6 Петров А.В..pdf.sig"))
    check(".sig file travelled with its PDF", len(sig) == 1 and "Powers_of_Attorney" in str(sig[0]))
    junk = list(e.cfg.archive.rglob("~$*")) + list(e.cfg.archive.rglob("Thumbs.db"))
    check("Office lock files / Thumbs.db not copied", not junk)
    check("empty source folder not recreated", not any(p.name == "Пустая папка" for p in e.cfg.archive.rglob("*")))
    check("source left untouched (copy mode)", (src / "Петров А.В" / "2_5211045229955676973.docx").exists())
    print(f"   stats: {e.stats}")

    print("\n2) With a stand-in AI")
    ai = FakeAI()
    e = fresh_engine(ai)
    e.process_tree(src, src)
    d1, s1 = dest_of(e, "акт Короцко 2024.docx")
    d2, s2 = dest_of(e, "фотофиксация церкви Николая Чудотворца.docx")
    check("AI found a site not in the register -> new [NEW] folder", "[NEW]" in d1 and d1.startswith("Валдайский район"), d1)
    check("a second document about it lands in the same new folder", d1.split("/")[1] == d2.split("/")[1], f"{d1} | {d2}")
    d, _ = dest_of(e, "ООО ИЦ Поиск кап ремонт мостов в дополнение к письму кн 4356 и.docx")
    check("road-repair project is not made a heritage site; reply letter -> Correspondence",
          "ремонт" not in d.rsplit("/", 1)[0] and "Correspondence" in d, d)
    d, _ = dest_of(e, "турнир_афиша.docx")
    check("AI says 'not related' -> _Unsorted/_Not_related", d.startswith("_Unsorted/_Not_related"), d)
    role = e.roles.classify("Белоусов")
    check("AI classified unknown folder 'Белоусов' as a person", role["role"] == "person", role)
    print(f"   AI calls: {ai.calls}, stats: {e.stats}")

    print("\n3) Review actions (what a person does in the UI)")
    act = Actions(e)
    row = e.db.one("SELECT id, file_name FROM files WHERE status='unsorted' AND file_name LIKE 'IMG_00%' ORDER BY id")
    sid = next(s for s in e.registry.sites.values() if s["name"] == "Торговые ряды")["site_id"]
    dest = act.file_to_site(row["id"], sid, "08_Photos", learn_folders=True)
    check("person files an unsorted photo under a site", dest.exists() and "Торговые ряды" in str(dest), dest)
    new_site = next(s for s in e.registry.sites.values() if s["status"] == "new" and "Николая" in (s["name"] or ""))
    newdir = act.confirm_site(new_site["site_id"], name="Церковь Николая Чудотворца в Короцко")
    check("confirming a new site renames its folder (no [NEW])", newdir.exists() and "[NEW]" not in newdir.name, newdir)
    moved = e.db.one("SELECT dest_path FROM files WHERE file_name='акт Короцко 2024.docx' ORDER BY id DESC")["dest_path"]
    check("database follows the renamed folder", Path(moved).exists(), moved)
    for fn in ("служебка Иванов.docx", "служебка Петров.docx"):
        e.brain.learn_words(fn, "admin", "HR_and_Employees")
    check("learns a word after 2 agreeing corrections",
          e.brain.categories("служебка Сидоров")[1] == "HR_and_Employees")
    act.set_folder_role("Коллегии", "topic", "admin:Meetings_and_Board")
    check("folder role saved by a person", e.roles.classify("Коллегии")["source"] == "human")

    print("\n4) Report + structure preview")
    s = write_outputs(e)
    check("report.json written", (e.cfg.database.parent / "report.json").exists() and s["total_files"] > 40, s)
    p = build_preview(e)
    html = p.read_text(encoding="utf-8")
    check("structure preview built", "Валдайский район" in html and "_Administrative" in html)

    e.close()
    print(f"\n{sum(RESULTS)}/{len(RESULTS)} checks passed")
    return all(RESULTS)


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
