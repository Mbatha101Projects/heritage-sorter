"""Rebuild the illustrated folder structure for the client: output/Structure_Preview/index.html"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402
from hs.preview import build_preview  # noqa: E402

e = Engine(use_ai=False, verbose=False)
print(f"Wrote {build_preview(e)}")
