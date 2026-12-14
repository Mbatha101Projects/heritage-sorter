"""The engine must not depend on Novgorod: a different region pack works the same way.
Run:  python tests/test_region_pack.py"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hs.config import Config  # noqa: E402
from hs import places as P  # noqa: E402

ok = fail = 0


def check(name, cond):
    global ok, fail
    print(("  PASS  " if cond else "  FAIL  ") + name)
    ok, fail = ok + bool(cond), fail + (not cond)


# 1. the default Novgorod pack
cfg = Config(Path(__file__).parent / "config_test.yaml")
pl = P.Places(cfg)
check("Novgorod pack loads 22 districts", len(cfg.districts) == 22)
check("'В. Новгород' expands (region abbreviation)", "Великий Новгород" in P.expand("В. Новгород, ул. Розважа"))
check("city beats the district named after it", "Новгородский район" not in pl.find_districts("г. Великий Новгород"))
check("explicit 'Новгородский район' still found", "Новгородский район" in pl.find_districts("Новгородский район, д. Юрьево"))

# 2. a made-up second region (Pskov) - no Novgorod knowledge may leak in
tmp = Path(tempfile.mkdtemp())
try:
    (tmp / "districts.csv").write_text("district,short,centre,aliases\nПечорский район,Печорский,Печоры,Pechorsky\n"
                                       "Псков,Псков,Псков,Pskov\n", encoding="utf-8")
    (tmp / "settlements.csv").write_text("settlement,district\nИзборск,Печорский район\n", encoding="utf-8")
    (tmp / "region.yaml").write_text("name: Pskov Region\norganisation: Pskov Region heritage inspectorate\n"
                                     "city: Псков\n", encoding="utf-8")
    cfg2 = Config(Path(__file__).parent / "config_test.yaml")
    cfg2.region_dir = tmp
    cfg2.region = {"name": "Pskov Region", "organisation": "Pskov Region heritage inspectorate", "city": "Псков"}
    cfg2.districts, cfg2.settlements = cfg2._csv("districts.csv"), cfg2._csv("settlements.csv")
    pl2 = P.Places(cfg2)
    check("other region: district found", "Печорский район" in pl2.find_districts("акт осмотра, Печорский район"))
    check("other region: village -> district", pl2.district_of_settlement("Изборск") == "Печорский район")
    check("other region: Novgorod districts unknown", not pl2.find_districts("Валдайский район"))
    check("other region: Novgorod abbreviation gone", "Великий" not in P.expand("В. Новгород"))
finally:
    shutil.rmtree(tmp)

print(f"\n{ok}/{ok + fail} region checks passed")
sys.exit(1 if fail else 0)
