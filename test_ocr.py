"""
Check OCR on one scan or photo:   python test_ocr.py "path\\to\\scan.pdf"   (or .jpg/.png)
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.config import Config  # noqa: E402
from hs.extractor import Extractor  # noqa: E402

if len(sys.argv) < 2:
    sys.exit(__doc__)
cfg = Config()
cfg.ensure_dirs()
t0 = time.time()
res = Extractor(cfg).extract(Path(sys.argv[1]))
print(f"Method: {res.method}   OCR confidence: {res.ocr_conf}   Note: {res.note}   ({time.time() - t0:.1f} s)")
print("-" * 60)
print(res.text[:2000] or "(no text)")
