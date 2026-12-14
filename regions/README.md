# Region packs

The sorting engine knows nothing about any one region. Everything regional lives in one folder here:

| File | What it holds |
|---|---|
| `region.yaml` | Region and organisation name (for the AI prompt), main city, short forms like `В. Новгород`, phrases to ignore (the organisation's own address), register filter |
| `districts.csv` | `district,short,centre,aliases`, one row per district |
| `settlements.csv` | `settlement,district`, towns and villages (the imported register teaches many more) |
| `streets.csv` | `street,settlement`, streets that tell the town when an address has no town name |
| `ignore_phrases.txt` | Extra phrases to ignore, one per line |

`novgorod/` is the pack used at the NovSU Winter University 2026 for the Novgorod Region heritage inspectorate.
All of it is public geography: district names, towns, streets, common abbreviations.

## Add your region

1. Copy `_template/` to `regions/<your-region>/`.
2. Fill in `districts.csv` and `region.yaml` (the rest is optional).
3. In `config.yaml` set `region: regions/<your-region>`.
4. Import your register: `python import_register.py <export.csv>` (it keeps only rows of `register_region`).
5. Run `python tests/test_region_pack.py`, then try a dry run on a small folder.

The document categories (`data/categories.yaml`) are about the type of archive, not the region.
Change them to sort a different kind of archive, for example HR files, legal cases or university records.
