"""Rebuild report.json + dashboard.html (python generate_report.py --watch keeps it live)."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402
from hs.report import write_outputs  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--watch", action="store_true")
a = ap.parse_args()
e = Engine(use_ai=False, verbose=False)
if a.watch:
    print("Rebuilding every 5 s. Open output/dashboard.html. Ctrl+C to stop.")
    while True:
        e.registry.reload()
        write_outputs(e, live=True)
        time.sleep(5)
s = write_outputs(e)
print(f"Wrote report.json + dashboard.html: {s}")
