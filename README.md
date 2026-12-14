# Heritage Sorter

**An offline AI system that turns a chaotic document archive into ordered records: one folder per heritage site.**

[![tests](https://github.com/Mbatha101Projects/heritage-sorter/actions/workflows/tests.yml/badge.svg)](https://github.com/Mbatha101Projects/heritage-sorter/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Runs offline](https://img.shields.io/badge/data-never%20leaves%20the%20computer-success)

🥉 **3rd place, NovSU Winter University in Engineering Sciences 2026 (AI track), Veliky Novgorod, Russia.**
Built for the Novgorod Region heritage protection inspectorate, whose archive holds more than 10,000 files.

![Home screen](docs/img/home.png)

---

## The problem

Heritage inspectors need every paper about one protected building for checks, permits and court cases.
In a real archive those papers are scattered: folders named by year, by staff surname or "New folder",
mixed formats (Word, PDF, Excel, scans, photos, archives), copies everywhere. The documents also contain
personal data, so **cloud AI is not an option**.

## What it does

| Before | After |
|---|---|
| ![Before](docs/img/before_example.png) | ![After](docs/img/after_example.png) |

```
Archive/
├── <District>/<Town or village>/<Heritage site>/
│        01_Ownership_and_Rosreestr · 03_Inspection_and_condition · 08_Photos · 09_Correspondence · … (12 types)
├── <District>/_District_General/     about the district as a whole
├── _Administrative/                  HR, orders, contracts, lists of many sites…
├── _Review/      the system is unsure: a person decides
├── _Unsorted/    no clue (incl. _Not_related: posters, private files)
└── _Duplicates/  exact copies, never deleted
```

*(Example images use the built-in test archive, not client data.)*

## How it decides

**Rules first, local AI second, a person last.**

```
file ──► duplicate check ──► read text ──► rules + register ──► local AI ──► file it ──► human review
         (SHA-256)          (PyMuPDF, docx,  (folder context,     (only if    (copy into   (only if still
                             xlsx, OCR)       names, addresses)    unsure)     the tree)    unsure)
```

1. **Folder context.** Every folder name gets a role: district, town, site, person, topic or generic.
2. **File name and text.** Federal register numbers, addresses (`ул. Советская, д. 27`), site names and aliases,
   and document-type keywords, all matched with Russian word endings.
3. **Site register.** About 2,300 official heritage sites with exact and fuzzy matching, narrowed by district and town.
4. **Local AI** (Qwen 3.5 via Ollama). Called only when the rules are unsure. It returns a fixed JSON form
   (site, district, type, confidence, reason) that is checked against the register.
5. **Thresholds.** At 80% or more the file is filed; below that it goes to review. Nothing is deleted.

Every decision is stored in SQLite with its reason and confidence. When staff make two equal corrections,
the system learns a new rule. More detail is in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Features

- **100% offline:** local LLM, local OCR, and a web interface served only on `127.0.0.1`
- **Explainable:** every file shows *why* it went where it did, with a 0–100% score
- **Safe:** sorts a *copy* in bulk mode, isolates duplicates, deletes nothing
- **Handles real-world mess:** scans (PaddleOCR), old `.doc`/`.xls` (LibreOffice), `.zip/.rar/.7z`, photo sets,
  `.sig` signatures, Windows long paths, and documents about several sites
- **Resumable:** pause or stop at any time; AI answers and OCR text are cached, so re-runs are fast
- **Inbox watcher:** new files dropped into a folder are sorted within seconds
- **Learns** from staff corrections, with no retraining
- **Region packs:** Novgorod is one plug-in folder, and other regions need no code changes ([regions/](regions/README.md))
- **Measurable:** `tools/evaluate.py` turns a hand-checked sample into accuracy and precision figures

| | |
|---|---|
| ![Files to review](docs/img/review.png) | ![Reports](docs/img/reports.png) |
| ![All documents](docs/img/documents.png) | ![Control centre](docs/img/control.png) |

## Quick start

**Windows (non-technical users):**
1. Install [Python 3.12](https://www.python.org/downloads/) (tick *Add to PATH*) and [Ollama](https://ollama.com).
2. Double-click `1_setup.bat`. It installs everything, picks the AI model for your RAM and runs the self-test.
3. Double-click `Start_Heritage_Archive.bat`. The app opens in your browser.

Step-by-step guides: [English](docs/USER_GUIDE_EN.txt) · [Русский](docs/USER_GUIDE_RU.txt)

**Any OS (developers):**
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen3.5:9b                                  # or qwen3.5:4b on 8 GB RAM
pip install paddlepaddle paddleocr                      # optional: OCR for scans
python tests/run_tests.py                               # 44 checks, no AI or OCR needed
python server.py                                        # web app at http://127.0.0.1:8765
```

Command-line use:
```bash
python import_register.py register_export.csv           # load the official site register
python dry_run.py --folder "D:/Copy/Archive"            # where every file WOULD go, nothing moved
python run_bulk.py --source "D:/Copy/Archive"           # sort (copy) a whole archive
python watch.py                                         # live-sort files dropped into the Inbox
python tools/evaluate.py sample --n 50                  # make a sample to check by hand…
python tools/evaluate.py score eval_sample.csv          # …and get accuracy figures
```

## Adapting it

| To change… | Edit |
|---|---|
| Region (districts, towns, streets, short forms) | `regions/<name>/` + `region:` in `config.yaml` |
| Document types and keywords | `data/categories.yaml` |
| AI model, thresholds, folder names, paths | `config.yaml` |
| Site register | `python import_register.py <file>` |

Swapping `data/categories.yaml` changes the kind of archive it sorts. The same engine could sort HR files,
legal cases or university records.

## Project layout

```
hs/            the engine: places, registry, roles, extractor (text/OCR), ai, brain (decisions), pipeline, report
server.py      local web server + API for the interface (docs/DATA_CONTRACT.md)
ui/            the browser interface
regions/       region packs (novgorod, _template)
data/          document categories + the site register (empty in this repo)
tests/         fake-archive generator, stand-in AI, 44 end-to-end checks + region-pack checks
tools/         evaluate.py
docs/          how it works, data contract, user guides, screenshots
*.bat          one-click actions for Windows users
```

## Testing

```bash
python tests/run_tests.py          # builds a fake archive, sorts it with rules and with a stand-in AI, 44 checks
python tests/test_region_pack.py   # the engine works with a different region pack
```
CI runs both on Ubuntu and Windows with Python 3.10 and 3.12.

## Data and privacy

This repository contains **no client documents and no client register**. The test archive is generated by
`tests/make_test_archive.py` with invented people and sites. The Novgorod region pack holds only public
geography (district names, towns, streets). Keep real archives, `output/`, `cache/` and registers out of Git:
`.gitignore` already does.

## Team

Built during the NovSU Winter University in Engineering Sciences 2026 by an international student team:

- **Mawande Mbatha:** team lead; backend (sorting engine, rules, AI and OCR integration, local server, tests)
- **Wu Jianghui, Guan Keyi:** interface design and presentation
- **Mangukiya Ankirkumar, Balar Nikunj:** client requirements research
- **Tlhomelang Thapelo:** frontend and presentation

Thanks to Novgorod State University and the Novgorod Region heritage protection inspectorate.

## License

[MIT](LICENSE). Uses [Qwen](https://github.com/QwenLM) (Apache 2.0) via [Ollama](https://ollama.com) (MIT),
and [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (Apache 2.0).
