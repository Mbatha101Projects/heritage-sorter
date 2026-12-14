"""
Builds a FAKE archive that copies the messy patterns of the real one (district folders, town folders,
employee folders, topic folders, photo folders, multi-site reports, admin documents, junk files,
.sig files, duplicates, a zip archive, a scan that needs OCR, an empty folder).
All content is invented. Used to test the system and to demo it safely.

  python tests/make_test_archive.py  [target folder]     (default: test_archive/)
"""
import shutil
import sys
import zipfile
from pathlib import Path

import docx
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent.parent


def font(size):
    for f in ("arial.ttf", "C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/Library/Fonts/Arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_docx(path, *paragraphs):
    path.parent.mkdir(parents=True, exist_ok=True)
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    d.save(str(path))


def make_pdf(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfgen import canvas
        for fpath in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            try:
                pdfmetrics.registerFont(TTFont("RU", fpath))
                break
            except Exception:
                continue
        c = canvas.Canvas(str(path), pagesize=A4)
        c.setFont("RU", 11)
        y = 800
        for line in lines:
            c.drawString(50, y, line)
            y -= 18
        c.save()
    except ImportError:  # fallback: an image-only PDF (will need OCR)
        img = text_image(lines)
        img.save(str(path), "PDF")


def text_image(lines, size=(1240, 1754)):
    img = Image.new("RGB", size, "white")
    dr = ImageDraw.Draw(img)
    f = font(34)
    y = 120
    for line in lines:
        dr.text((90, y), line, fill="black", font=f)
        y += 60
    return img


def photo(path, seed, variant=0):
    """A fake 'building photo': coloured shapes; variant>0 = same scene from a slightly different angle."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 800, 600
    img = Image.new("RGB", (w, h), (120 + seed * 7 % 100, 160, 200))
    dr = ImageDraw.Draw(img)
    dx = variant * 25
    dr.rectangle([200 + dx, 250, 600 + dx, 560], fill=(200, 190 - seed * 5 % 60, 170))
    dr.polygon([(180 + dx, 250), (400 + dx, 90 + seed % 30), (620 + dx, 250)], fill=(90, 60 + seed * 3 % 80, 60))
    dr.ellipse([370 + dx, 30, 430 + dx, 90], fill=(220, 200, 80))
    img.save(path, quality=90)


def build(root):
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    LETTERHEAD = "ИНСПЕКЦИЯ ГОСУДАРСТВЕННОЙ ОХРАНЫ КУЛЬТУРНОГО НАСЛЕДИЯ НОВГОРОДСКОЙ ОБЛАСТИ, " \
                 "173007, Великий Новгород, ул. Мерецкова-Волосова, д.6"

    # topic folders at top level
    make_pdf(root / "ЖУРНАЛЫ" / "Журнал Наследие выпуск 3 2023.pdf", ["Журнал «Наследие Новгородчины»", "Выпуск 3, 2023"])
    make_docx(root / "+КУЛЬТ" / "статья о деревянном зодчестве.docx", "Статья для журнала о деревянном зодчестве.")
    make_docx(root / "АКТЫ ОСМОТРА И ТЕХНИЧЕСКОГО СОСТОЯНИЯ" / "2024-05-14.docx", LETTERHEAD,
              "АКТ технического состояния объекта культурного наследия «Здание телефонной станции (АТС)»,",
              "расположенного по адресу: г. Великий Новгород, ул. Коммунарная, д. 63. Дата осмотра 14.05.2024.")
    make_docx(root / "АКТЫ ОСМОТРА И ТЕХНИЧЕСКОГО СОСТОЯНИЯ" / "акт_ст_русса.docx", LETTERHEAD,
              "Акт осмотра объекта культурного наследия по адресу: г. Старая Русса, ул. Луначарского, д. 10.")
    make_docx(root / "АКТЫ ОСМОТРА И ТЕХНИЧЕСКОГО СОСТОЯНИЯ" / "Отчёт о мониторинге 2024.docx", LETTERHEAD,
              "Отчёт о мониторинге состояния объектов культурного наследия за 2024 год.",
              "1. Дом купца Овсянникова, г. Валдай, ул. Советская, д. 27 - удовлетворительное.",
              "2. Здание телефонной станции (АТС), г. Великий Новгород, ул. Коммунарная, д. 63 - требуется ремонт.",
              "3. Жилой дом, г. Валдай, ул. Свободы, д. 13 - неудовлетворительное.")

    # district / town folders
    make_docx(root / "Батецкий район" / "план посещения.docx", "План посещения объектов района на 2025 год.")
    make_docx(root / "Батецкий район" / "Мойка школа акт осмотра.docx", "Акт осмотра здания земской школы, д. Мойка.")
    for i in range(4):
        photo(root / "Боровичский район_восток (2)" / "Торговые ряды Боровичи фото" / f"DSC_{100 + i}.jpg", 3, i)
    make_docx(root / "Боровичский район_восток (2)" / "предписание 15.docx", LETTERHEAD,
              "ПРЕДПИСАНИЕ № 15 об устранении нарушений на объекте культурного наследия",
              "«Торговые ряды», г. Боровичи, пл. Спасская, д. 1.")
    make_docx(root / "Валдай" / "Советская 27" / "акт.docx", "Акт осмотра. Состояние кровли.")
    for i in range(3):
        photo(root / "Валдай" / "Советская 27" / f"фото{i + 1}.jpg", 5, i)
    make_pdf(root / "Валдай" / "Свободы 13.pdf", ["Выписка из ЕГРН", "Помещение по адресу г. Валдай, ул. Свободы, д. 13",
                                                    "Правообладатель: ..."])
    make_docx(root / "Валдай" / "отчет 2023.docx", "Отчёт о работе в Валдайском районе за 2023 год.")
    for i in range(5):
        photo(root / "ФОТО АРХИТЕКТУРЫ" / "Витославлицы" / f"IMG_{2000 + i}.jpg", 9, i)
    make_docx(root / "ФОТО АРХИТЕКТУРЫ (1)" / "readme.docx", "Подборка фотографий для сайта.")
    for i in range(3):
        photo(root / "ФОТО АРХИТЕКТУРЫ (1)" / "Горнешно" / f"P{i}.jpg", 12, i)

    # an employee's work folder (mixed contents, no location)
    a = root / "Петров А.В"
    make_docx(a / "Претензии" / "претензия ООО Строй.docx", "Претензия к ООО «Строй» по договору подряда.")
    for i in range(3):
        photo(a / "ФОТО" / f"IMG_00{i}.jpg", 20, i)
    make_docx(a / "2_5211045229955676973.docx", "Информация по ОКН: Валдай, Советская 27. Сведения об объекте.")
    shutil.copy(a / "2_5211045229955676973.docx", a / "Информация по ОКН Валдай Советская 27 (копия).docx")
    make_pdf(a / "Доверенность №6 Петров А.В..pdf", [LETTERHEAD, "ДОВЕРЕННОСТЬ № 6 от 15.01.2026",
                                                      "уполномочивает Петрова Александра Владимировича,",
                                                      "паспорт 00 00 000000, зарегистрированного по адресу:",
                                                      "Великий Новгород, ул. Озерная, д. 12, кв. 30,",
                                                      "обращаться в Росреестр."])
    (a / "Доверенность №6 Петров А.В..pdf.sig").write_bytes(b"SIGNATURE" * 30)
    make_docx(a / "Заявление на отпуск + мат помощь май 2025.docx", "Прошу предоставить ежегодный отпуск.")
    (a / "~$draft resolution AR.docx").write_bytes(b"x" * 162)
    (a / "Thumbs.db").write_bytes(b"x" * 50)
    make_pdf(a / "certificate_53.01.024_2025-12-08.pdf", ["Сертификат ключа проверки электронной подписи"])
    make_docx(a / "Образец письма о выявленном объекте.docx", "Бланк письма о выявленном объекте культурного наследия.")
    text_image(["АКТ ОСМОТРА", "объекта культурного наследия «Торговые ряды»", "г. Боровичи, пл. Спасская, д. 1",
                "Состояние: удовлетворительное"]).save(a / "scan_0001.png")
    zdir = root / "_zip_tmp"
    make_pdf(zdir / "Горнешно отчет.pdf", ["Отчёт об обследовании, Боровичский район, д. Горнешно"])
    make_docx(zdir / "Кончанское фото опись.docx", "Опись фотографий усадьбы Кончанское-Суворовское.")
    with zipfile.ZipFile(a / "Gorneshno_PDF.zip", "w") as z:
        for f in zdir.iterdir():
            z.write(f, f.name)
    shutil.rmtree(zdir)

    make_docx(root / "Сидорова М.В" / "Документы для суда" / "иск о понуждении.docx",
              "Исковое заявление о понуждении собственника объекта культурного наследия",
              "«Жилой дом», расположенного по адресу: г. Валдай, ул. Свободы, д. 13, к выполнению работ.")
    make_docx(root / "Kvachantiradze" / "акт.docx", "Акт обследования церкви Спаса Преображения на Нередице.")
    make_docx(root / "Коллегии" / "протокол коллегии.docx", "Протокол заседания коллегии инспекции.")
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["№", "Объект", "Адрес"])
    ws.append([1, "Дом", "г. Валдай, ул. Советская, д. 27"])
    (root / "Новая папка").mkdir()
    wb.save(root / "Новая папка" / "реестр объектов.xlsx")
    (root / "Пустая папка").mkdir()
    print(f"Test archive created in {root}")
    return root


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else BASE / "test_archive")
