# How Heritage Sorter works

Sorts the inspectorate's archive into a clean structure, fully on this computer (local AI, local OCR):

```
Archive/
├── <District>/                      e.g. Валдайский район
│   ├── <Heritage site>/             e.g. Дом купца Овсянникова (Валдай, Советская 27)
│   │   ├── 01_Ownership_and_Rosreestr / 03_Inspection_and_condition / 08_Photos / ...
│   ├── <New site> [NEW]/            found by the system, not in the register yet -> confirm in the review screen
│   └── _District_General/           about the district as a whole
├── _Administrative/<Category>/<person | organisation | year>/   not about one site
├── _Review/      the system is unsure -> a person decides
├── _Unsorted/    no clue found -> a person decides
├── _Duplicates/  exact copies (kept, never deleted)
└── _Unpacked_archives/  original .zip/.rar (their contents are sorted separately)
```
The original archive is **only read and copied**. Nothing in it is moved, renamed or deleted.

---

## How it decides (cheapest clue first, stops when sure)

1. **Folder context.** Every folder name gets a role: *district*, *settlement* (gives the district), *site*,
   *person* (an employee's folder: no location), *topic* (a kind of document), *generic* or *unknown*.
   This works on any name, not a fixed list. Unknown names go to the local AI, or to a person in the review screen.
2. **File name.** Registration number (15 digits), address (`ул. Советская, д. 27`, `Свобода 13, Валдай`),
   site names/aliases (Russian or Latin letters: Нередица = Nereditsa), document-type words.
3. **File contents.** Text is read directly from Word/Excel/PDF. Only scans and photos go through
   PaddleOCR. The inspectorate letterhead address and region name are ignored.
4. **Local AI** (Ollama or KoboldCpp, `qwen3.5:9b`). Used only when still unsure. It reads the text and fills in a
   form: site(s), address, district, document type, admin category, person, date, confidence.
   It never touches files.

Then:
- **Sure about a site:** filed.
- **Several sites clearly named:** filed under the first, with copies in the others.
- **Unsure:** `_Review`.
- **District only:** `_District_General`.
- **Not about a site:** `_Administrative`.
- **Nothing found:** `_Unsorted`.

Sites missing from the register are **created automatically** (`[NEW]`) when the AI is confident, a folder is
named with an address, or a document clearly states a heritage object's address. Later files about the same site
join the same folder.

Special cases:
- Photo folders are decided once and moved as a set.
- `.sig` files travel with their document.
- Office lock files (`~$…`) are skipped.
- `.zip/.rar/.7z` archives are unpacked and sorted.
- Exact duplicates are caught by file fingerprint and by identical pixels; near-identical photos are flagged.

Every person's choice in the review screen is **remembered**: folder meanings, new sites, aliases.

---

## Install (once)

1. Python 3.12 (with "Add to PATH" ticked), **Ollama** with `ollama pull qwen3.5:9b` (or `qwen3.5:4b` on 8 GB RAM).
2. Double-click **`1_setup.bat`**. It creates `.venv` and installs the packages.
3. PaddleOCR **inside this program's environment** (`.venv`). Installing it elsewhere doesn't count; if you see
   "No module named 'paddleocr'", this step is missing:
   ```
   .venv\Scripts\activate
   python -m pip install paddlepaddle==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
   python -m pip install paddleocr
   ```
4. Optional: **LibreOffice** (old .doc/.xls/.rtf files) and **7-Zip** (.rar/.7z). Check their paths in `config.yaml`.
5. Edit **`config.yaml`** → `paths:` to point at real folders, e.g. `archive: D:/Heritage/Archive`.

Check everything works (and try the demo):
- **`2_test_everything.bat`** builds a fake archive and runs 44 checks (should all PASS).
- **`3_test_ai.bat`** sends a sample document to the local AI.
- `python test_ocr.py "scan.pdf"` OCRs one real scan.
- **Demo** (separate settings `config_demo.yaml`, separate `output_demo/` folder, invented test register, so real data
  is never touched):
  - **`DEMO_1_build_and_sort.bat`** builds a fake archive, sorts it and opens the dashboard and structure preview.
  - **`DEMO_2_inbox_watcher.bat`** starts live sorting (drop files into `output_demo\Inbox`).

**Speed:** the AI takes roughly 20–40 s per question with `qwen3.5:9b` on a laptop CPU. It is only asked when the
rules are unsure (clear admin files and photo folders with known names skip it). For big runs, try
`model: qwen3.5:4b` in `config.yaml` (faster, slightly less accurate) or a first pass with `--no-ai`.

**Without a register** (empty `data/sites.csv`), sites are still created from addresses and the AI, named by address
(e.g. `Валдай, Советская 27 [NEW]`). With the register, official names and registration numbers are used instead.

---

## Run order for the real archive

| Step | Do | What you get |
|---|---|---|
| 1 | `4_inventory.bat` (folder of a COPY) or `python inventory.py --yandex "<public link>"` | `output/inventory.csv` (every file) and `output/folder_roles.csv` (the system's guess for every folder name) |
| 2 | Open `folder_roles.csv` in Excel, fix wrong `role`/`value`, then `python folder_roles.py --import` | Corrections apply to every folder with that name |
| 3 | `python import_register.py <mkrf export .csv/.xlsx/.json/.pdf>` | `data/sites.csv`, the master list of sites with districts |
| 4 | `5_dry_run.bat` | `output/dry_run_results.csv`: where every file WOULD go (nothing moved). Fix aliases/roles, repeat |
| 5 | `6_sort_archive.bat` (folder of a COPY) | The organised `Archive`. Safe to stop and restart; it continues where it left off |
| 6 | `Start_Heritage_Archive.bat` → *Files to review* | Browser app: decide Review/Unsorted files, confirm new sites, re-file anything |
| 7 | `9_reports_and_preview.bat` | `output/dashboard.html`, `output/Structure_Preview/index.html` (show the client), `output/sites_review.csv` |
| Live | `7_start_inbox_watcher.bat` | Drop files **or folders** into the Inbox and they're sorted within seconds; the dashboard refreshes itself |

Tip: test on one folder first (`python run_bulk.py --source "D:\Copy\Валдай" --root "D:\Copy"`) and use
`--no-ai` for a fast rules-only pass.

---

## Changing things without code

| File | What |
|---|---|
| `config.yaml` | Paths, AI backend/model (`ollama`/`koboldcpp`/`none`), OCR engine, thresholds, folder names |
| `data/categories.yaml` | Document types and admin categories: folder names, descriptions, keywords |
| `regions/<name>/` | The region pack: districts, towns, streets, short forms (see `regions/README.md`) |
| `data/sites.csv` | The register: `site_id,reg_number,name,address,settlement,district,category,aliases` (aliases separated by `;`) |

KoboldCpp instead of Ollama: set `ai: backend: koboldcpp`, open a Qwen3.5 `.gguf` in KoboldCpp (port 5001).

---

## Files

| Path | Purpose |
|---|---|
| `hs/places.py` | Districts, towns, addresses, registration/cadastral numbers |
| `hs/registry.py` | Site register: lookups, new sites, aliases |
| `hs/roles.py` | Folder roles |
| `hs/extractor.py` | Text from every format + PaddleOCR + unpacking archives |
| `hs/ai.py` | Local AI client (Ollama/KoboldCpp) with a fixed JSON form |
| `hs/brain.py` | The decision logic |
| `hs/mover.py`, `hs/pipeline.py` | Placing files, processing trees and the Inbox |
| `hs/actions.py` | What a person does in the review screen (with learning and undo) |
| `hs/report.py`, `hs/preview.py` | `report.json` + dashboard; client structure preview |
| `hs/db.py` | The system's notebook (`output/heritage.db`): every decision, move, role and site |
| `tests/` | Fake archive generator, test register, full test suite |

**Interface:** `ui/HeritageArchive.html`, served by `server.py` (local API in `docs/DATA_CONTRACT.md`).

## Tested / not tested
- **Tested end to end** on the fake archive: rules, multi-site, photo sets, duplicates, `.sig`, junk, zip,
  register import, inventory, folder roles, dry run, bulk run + resume, Inbox watcher (files and folders),
  review actions, report, preview. The AI path was tested against a stand-in for Ollama.
- **Not tested here** (my workspace can't run them): real Ollama answers on real documents, PaddleOCR,  LibreOffice/7-Zip on Windows. Run `2_test_everything.bat`, `3_test_ai.bat` and
  `test_ocr.py` on your laptop first.
