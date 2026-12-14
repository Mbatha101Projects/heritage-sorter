"""One text reader for every file type.
It always takes the cheapest route: real text is read directly, and only scans and
images go through OCR (PaddleOCR by default, all on this computer)."""
import re
import shutil
import subprocess
import warnings

warnings.filterwarnings("ignore", message=".*fitz.*deprecated.*")
try:
    import pymupdf as fitz  # PyMuPDF (new name)
except ImportError:
    try:
        import fitz  # PyMuPDF (old name)
    except ImportError:
        fitz = None
import zipfile
from pathlib import Path

TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".xml", ".html", ".htm", ".json"}
DOCX_EXT = {".docx", ".docm"}
CONVERT_DOC_EXT = {".doc", ".rtf", ".odt", ".wpd"}
XLSX_EXT = {".xlsx", ".xlsm"}
CONVERT_XLS_EXT = {".xls", ".ods"}
PDF_EXT = {".pdf"}
PPTX_EXT = {".pptx", ".pptm", ".ppsx"}
CONVERT_PPT_EXT = {".ppt", ".odp"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".heic", ".heif"}
ARCHIVE_EXT = {".zip", ".rar", ".7z"}
MAX_CHARS = 20000

try:  # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:
    pass


class Result:
    def __init__(self, text="", method="none", ocr_conf=None, note=""):
        self.text, self.method, self.ocr_conf, self.note = (text or "")[:MAX_CHARS], method, ocr_conf, note

    def __repr__(self):
        return f"<{self.method} {len(self.text)} chars {self.note}>"


class Extractor:
    def __init__(self, cfg):
        self.cfg = cfg
        self.work = cfg.work
        (self.cfg.cache / "ocr").mkdir(parents=True, exist_ok=True)
        (self.work / "converted").mkdir(parents=True, exist_ok=True)
        self._ocr = None
        self._ocr_failed = None

    # ---------- public ----------
    def extract(self, path, sha=None):
        path = Path(path)
        ext = path.suffix.lower()
        try:
            if ext in TEXT_EXT:
                return Result(self._read_text_file(path), "text")
            if ext in DOCX_EXT:
                return Result(self._docx(path), "docx")
            if ext in CONVERT_DOC_EXT:
                conv = self._convert(path, "docx")
                return Result(self._docx(conv), "doc_converted") if conv else Result(
                    note="needs LibreOffice to read this format")
            if ext in XLSX_EXT:
                return Result(self._xlsx(path), "xlsx")
            if ext in CONVERT_XLS_EXT:
                txt = self._xls(path)
                if txt is not None:
                    return Result(txt, "xls")
                conv = self._convert(path, "xlsx")
                return Result(self._xlsx(conv), "xls_converted") if conv else Result(
                    note="needs LibreOffice or xlrd to read this format")
            if ext in PDF_EXT:
                return self._pdf(path, sha)
            if ext in PPTX_EXT:
                return Result(self._pptx(path), "pptx")
            if ext in CONVERT_PPT_EXT:
                conv = self._convert(path, "pptx")
                return Result(self._pptx(conv), "ppt_converted") if conv else Result(
                    note="needs LibreOffice to read this format")
            if ext in IMAGE_EXT:
                return self._ocr_cached(sha, lambda: self._ocr_image(path), "image_ocr")
        except Exception as e:
            return Result(method="error", note=f"{type(e).__name__}: {e}")
        return Result(note=f"no reader for {ext or 'files without extension'}")

    # ---------- formats ----------
    @staticmethod
    def _read_text_file(path):
        raw = path.read_bytes()[:400000]
        for enc in ("utf-8-sig", "cp1251", "koi8-r", "latin-1"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return ""

    @staticmethod
    def _docx(path):
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables[:20]:
            for row in t.rows[:200]:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        for s in d.sections[:2]:  # headers often hold the address/title
            parts += [p.text for p in s.header.paragraphs if p.text.strip()]
        return "\n".join(parts)

    @staticmethod
    def _pptx(path):
        """Slide text, read straight from the .pptx (a zip of XML) - no extra library needed."""
        import html
        with zipfile.ZipFile(path) as z:
            slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                            key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group()))
            parts = []
            for n in slides[:60]:
                xml = z.read(n).decode("utf-8", "ignore")
                parts.append(" ".join(html.unescape(t) for t in re.findall(r"<a:t>([^<]*)</a:t>", xml)))
        return "\n".join(p for p in parts if p.strip())

    @staticmethod
    def _xlsx(path):
        import openpyxl
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        parts = []
        for ws in wb.worksheets[:5]:
            parts.append(f"[{ws.title}]")
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i > 400:
                    break
                vals = [str(v) for v in row if v not in (None, "")]
                if vals:
                    parts.append(" | ".join(vals))
        wb.close()
        return "\n".join(parts)

    @staticmethod
    def _xls(path):
        try:
            import xlrd
        except ImportError:
            return None
        if path.suffix.lower() != ".xls":
            return None
        book = xlrd.open_workbook(str(path))
        parts = []
        for sh in book.sheets()[:5]:
            parts.append(f"[{sh.name}]")
            for r in range(min(sh.nrows, 400)):
                vals = [str(v) for v in sh.row_values(r) if v not in (None, "")]
                if vals:
                    parts.append(" | ".join(vals))
        return "\n".join(parts)

    def _soffice(self):
        p = self.cfg.text.get("libreoffice", "")
        if p and Path(p).exists():
            return p
        return shutil.which("soffice") or shutil.which("libreoffice")

    def _convert(self, path, fmt):
        exe = self._soffice()
        if not exe:
            return None
        out_dir = self.work / "converted"
        target = out_dir / (path.stem + "." + fmt)
        if target.exists() and target.stat().st_mtime >= path.stat().st_mtime:
            return target
        subprocess.run([exe, "--headless", "--convert-to", fmt, "--outdir", str(out_dir), str(path)],
                       capture_output=True, timeout=120)
        return target if target.exists() else None

    # ---------- PDF ----------
    def _pdf(self, path, sha):
        max_pages = int(self.cfg.text.get("max_pdf_pages", 5))
        text = ""
        try:
            if fitz is None:
                raise ImportError
            with fitz.open(str(path)) as doc:
                text = "\n".join(doc[i].get_text() for i in range(min(max_pages, doc.page_count)))
        except ImportError:
            try:
                from pypdf import PdfReader
                reader = PdfReader(str(path))
                text = "\n".join((reader.pages[i].extract_text() or "") for i in range(min(max_pages, len(reader.pages))))
            except Exception:
                text = ""
        if len(text.strip()) >= 40:
            return Result(text, "pdf_text")
        # no real text: a scan -> OCR the first pages
        return self._ocr_cached(sha, lambda: self._ocr_pdf(path), "pdf_ocr")

    def _ocr_pdf(self, path):
        if fitz is None:
            return "", None, "install PyMuPDF (pip install pymupdf) to OCR scanned PDFs"
        pages = int(self.cfg.ocr.get("max_pages", 2))
        texts, confs = [], []
        tmp = self.work / "ocr_pages"
        tmp.mkdir(exist_ok=True)
        with fitz.open(str(path)) as doc:
            for i in range(min(pages, doc.page_count)):
                img = tmp / f"page_{i}.png"
                doc[i].get_pixmap(dpi=200).save(str(img))
                t, c, note = self._ocr_image(img)
                if note and not t:
                    return "", None, note
                texts.append(t)
                if c is not None:
                    confs.append(c)
        return "\n".join(texts), (sum(confs) / len(confs) if confs else None), ""

    # ---------- OCR ----------
    def _ocr_cached(self, sha, fn, method):
        cache = self.cfg.cache / "ocr" / f"{sha}.txt" if sha else None
        if cache and cache.exists():
            lines = cache.read_text(encoding="utf-8").split("\n", 1)
            conf = float(lines[0]) if lines[0] not in ("", "None") else None
            return Result(lines[1] if len(lines) > 1 else "", method, conf, "from OCR cache")
        text, conf, note = fn()
        if cache and text:
            cache.write_text(f"{conf}\n{text}", encoding="utf-8")
        return Result(text, method if text else "none", conf, note)

    def _ocr_image(self, path):
        engine = self.cfg.ocr.get("engine", "paddle")
        if engine == "none":
            return "", None, "OCR switched off in config"
        if engine == "paddle":
            return self._paddle(path)
        if engine == "tesseract":
            return self._tesseract(path)
        return "", None, f"unknown OCR engine {engine}"

    def _paddle(self, path):
        if self._ocr_failed:
            return "", None, self._ocr_failed
        if self._ocr is None:
            try:
                from paddleocr import PaddleOCR
                lang = self.cfg.ocr.get("lang", "ru")
                try:  # PaddleOCR 3.x
                    self._ocr = PaddleOCR(lang=lang, use_doc_orientation_classify=False,
                                          use_doc_unwarping=False, use_textline_orientation=False)
                except TypeError:  # PaddleOCR 2.x
                    self._ocr = PaddleOCR(lang=lang, use_angle_cls=False, show_log=False)
            except Exception as e:
                self._ocr_failed = f"PaddleOCR not available: {e}"
                return "", None, self._ocr_failed
        try:
            if hasattr(self._ocr, "predict"):
                result = self._ocr.predict(str(path))
            else:
                result = self._ocr.ocr(str(path))
        except Exception as e:
            return "", None, f"OCR failed: {e}"
        texts, scores = _paddle_parse(result)
        conf = sum(scores) / len(scores) if scores else None
        return "\n".join(texts), conf, ""

    @staticmethod
    def _tesseract(path):
        try:
            import pytesseract
            from PIL import Image
            return pytesseract.image_to_string(Image.open(path), lang="rus+eng"), None, ""
        except Exception as e:
            return "", None, f"Tesseract not available: {e}"

    # ---------- archives ----------
    def unpack(self, path, dest):
        """Unpack .zip/.rar/.7z into dest. Returns (ok, note)."""
        path, dest = Path(path), Path(dest)
        dest.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as z:
                    for info in z.infolist():
                        name = info.filename
                        if not info.flag_bits & 0x800:  # old Windows zips store Russian names in cp866
                            try:
                                name = name.encode("cp437").decode("cp866")
                            except (UnicodeEncodeError, UnicodeDecodeError):
                                pass
                        target = (dest / name).resolve()
                        if not str(target).startswith(str(dest.resolve())):
                            continue  # ignore unsafe paths
                        if info.is_dir():
                            target.mkdir(parents=True, exist_ok=True)
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as src, open(target, "wb") as out:
                            shutil.copyfileobj(src, out)
                return True, "zip"
            except Exception as e:
                return False, f"zip error: {e}"
        exe = self.cfg.text.get("sevenzip", "")
        exe = exe if exe and Path(exe).exists() else (shutil.which("7z") or shutil.which("7za"))
        if not exe:
            return False, "install 7-Zip to unpack .rar/.7z archives"
        r = subprocess.run([exe, "x", "-y", f"-o{dest}", str(path)], capture_output=True, timeout=1800)
        return (r.returncode == 0), ("7-Zip" if r.returncode == 0 else f"7-Zip error {r.returncode}")


def _paddle_parse(result):
    """Read texts + confidences from PaddleOCR 3.x or 2.x output."""
    texts, scores = [], []
    for res in result or []:
        data = None
        if isinstance(res, dict):
            data = res
        elif hasattr(res, "json"):
            try:
                j = res.json
                data = j.get("res", j) if isinstance(j, dict) else None
            except Exception:
                data = None
        if data is not None and "rec_texts" in data:
            texts += [t for t in data.get("rec_texts", []) if t]
            scores += [float(s) for s in data.get("rec_scores", [])]
            continue
        if isinstance(res, list):  # 2.x: [[box, (text, score)], ...]
            for line in res:
                try:
                    t, s = line[1][0], line[1][1]
                    texts.append(t)
                    scores.append(float(s))
                except (IndexError, TypeError):
                    pass
    return texts, scores
