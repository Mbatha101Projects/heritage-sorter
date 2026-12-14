# report.json – data contract (v2)

Written to `output/report.json` by the sorter, the Inbox watcher and `generate_report.py`.
**All v1 field names are unchanged**; v2 only adds fields. Ask the backend lead before relying on anything not listed.

## Top level
| Field | Meaning |
|---|---|
| `generated_at` | ISO time |
| `archive_root` | (v2.1) full path of the sorted archive folder |
| `paused` | (v2.1) true while sorting is paused. Pause = create the empty file `output/PAUSE`; resume = delete it |
| `summary` | headline numbers (below) |
| `per_district` | `[{district, documents}]` |
| `per_site` | `[{site_name, documents}]` |
| `per_type` | `[{doc_type, documents}]` |
| `per_admin_category` | `[{admin_category, documents}]` |
| `records` | one per file, newest first |

## summary
`total_files, filed, reviewed, needs_review, unsorted, duplicates, skipped_system_files, auto_file_rate,
sites_with_documents, new_sites_to_confirm, administrative, district_general, ai_used`

## records[]
| Field | v | Meaning |
|---|---|---|
| `id, time, file_name` | 1 | |
| `status` | 1 | `filed` · `reviewed` (filed by a person) · `review` · `unsorted` · `duplicate` |
| `status_label` | 1 | ready-to-show wording |
| `site_id, site_name, site_score` | 1 | chosen site, confidence 0–1 |
| `second_site_id, second_score` | 1 | runner-up (explains "review") |
| `doc_type` | 1 | e.g. `03_Inspection_and_condition` |
| `location` | 1 | folder inside the archive |
| `reason` | 1 | why. Always show it for review/unsorted |
| `read_method` | 1 | `file_name` · `folder_name` · `registration_number` · `file_text` · `ocr_text` · `ai` |
| `duplicate_of` | 1 | original file name |
| `human_confirmed` | 1 | true if a person filed it |
| `kind` | 2 | `site` · `district` · `admin` · `none` · `archive` |
| `district` | 2 | e.g. `Валдайский район` |
| `admin_category, person, organisation, year` | 2 | for administrative documents |
| `second_site_name, other_sites` | 2 | runner-up name; extra sites of a multi-site document |
| `new_site, site_status` | 2 | site created by the system; `register` / `new` / `confirmed` |
| `ai_used, summary` | 2 | whether the local AI was asked; its one-line summary |
| `original_path` | 2 | where the file came from |
| `photo_set` | 2 | name of the photo folder it moved with |
| `similar_to` | 2 | id of a near-identical photo, if any |
| `file_path` | 2.1 | full path of the sorted file now – use it for "Open" / "Show in folder" |
| (`id`) | 1 | is also the id to pass to the backend actions when a person re-files the file |

Colours: filed = green · reviewed = blue · review = amber · unsorted = red · duplicate = grey.

## Changing things from the UI
`report.json` is **read-only** for the UI – it is rebuilt from `output/heritage.db` (every 10 s while sorting,
and at the end of every run). The UI must **not** move files itself in Explorer: the database would no longer
match the folders, and the system would not learn from the correction. To re-file a file, call the backend's
actions (`hs/actions.py`: `file_to_site`, `file_to_district`, `file_to_admin`, `confirm_site`, ...),
through `hs/actions.py`; the local server (`server.py`, see "Local API" below) already exposes this as `POST /api/review`.

## Local API (server.py) – used by ui/HeritageArchive.html
`Start_Heritage_Archive.bat` runs `server.py` on **127.0.0.1:8765 only** (not reachable from the network).
| Call | Does |
|---|---|
| `GET /api/report` | the report.json above |
| `GET /api/status` | sorting idle/running/paused, progress `{done,total}`, logs, watcher on/off, AI/OCR/tools check, register size, paths |
| `GET /api/categories` · `GET /api/sites?q=` | document types, admin categories, districts · site search for re-filing |
| `POST /api/sort/start {source, no_ai}` · `/pause` · `/resume` · `/stop` | bulk sort of a folder (copy mode) |
| `POST /api/watcher/start` · `/stop` | Inbox watcher |
| `POST /api/review {id, how: site/new_site/admin/district/undo, ...}` | re-file a file (same actions as the review screen; the system learns) |
| `POST /api/register/import {file, fresh}` · `/api/reports/rebuild` · `/api/districts/fix` · `/api/selftest` | maintenance tasks |
| `POST /api/pick {kind: folder/file}` · `POST /api/open {path, select}` | native Windows folder/file dialog · open a file or show it in Explorer |
POST calls are refused unless they come from the page itself (Origin check).
