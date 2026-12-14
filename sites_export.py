"""Export the site register (official + newly discovered) to output/sites_review.csv for checking in Excel."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402

e = Engine(use_ai=False, verbose=False)
out = e.cfg.database.parent / "sites_review.csv"
e.registry.export_csv(out)
new = sum(1 for s in e.registry.sites.values() if s["status"] == "new")
print(f"Wrote {out}: {len(e.registry.sites)} sites ({new} new, to confirm)")
