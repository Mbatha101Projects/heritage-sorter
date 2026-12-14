"""
STEP 3 - Sort a whole archive (or part of it) into the new organised archive.

  python run_bulk.py --source "D:\\Copy_of_archive"                 everything, AI on
  python run_bulk.py --source "D:\\Copy_of_archive\\Валдай" --no-ai   one folder, rules only (fast)

The source is only READ and COPIED - originals are never moved, renamed or deleted.
Safe to stop (Ctrl+C) and run again: files already done are skipped.
At the end: report.json, dashboard.html and the Structure_Preview are rebuilt.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402
from hs.preview import build_preview  # noqa: E402
from hs.report import write_outputs  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="folder to sort (a COPY of the archive is best)")
    ap.add_argument("--root", help="top of the archive, if --source is a subfolder (keeps folder context)")
    ap.add_argument("--no-ai", action="store_true", help="rules only (much faster, less accurate)")
    a = ap.parse_args()
    source = Path(a.source)
    root = Path(a.root) if a.root else source
    if not source.exists():
        sys.exit(f"Not found: {source}")
    e = Engine(use_ai=not a.no_ai)
    if e.ai:
        ok, msg = e.ai.available()
        print(f"[AI] {msg}")
    print(f"Sorting {source}\n  into {e.cfg.archive}\n")
    t0 = time.time()
    try:
        prefix = list(source.relative_to(root).parts) if source != root else []
        e.process_tree(source, source, mode=e.cfg.beh.get("bulk_mode", "copy"), prefix=prefix)
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue where it left off.")
    mins = (time.time() - t0) / 60
    print("\n" + "=" * 60)
    print(f"Done in {mins:.1f} min: " + ", ".join(f"{k} {v}" for k, v in sorted(e.stats.items())))
    if e.ai:
        print(f"AI was asked {e.ai.calls} time(s), {e.ai.cached} answer(s) reused from cache" + (f" - last problem: {e.ai.last_error}" if e.ai.last_error else ""))
    s = write_outputs(e)
    p = build_preview(e)
    print(f"Report: {e.cfg.database.parent / 'dashboard.html'}\nStructure preview: {p}")
    if s["new_sites_to_confirm"]:
        print(f"{s['new_sites_to_confirm']} new site(s) to confirm in the review screen.")


if __name__ == "__main__":
    main()
