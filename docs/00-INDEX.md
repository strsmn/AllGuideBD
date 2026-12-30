# Guide Book BD — Documentation Index

> Master index for the project documentation. All narrative documentation lives in `docs/`; data, tools and logs stay in their own folders.

## Documents

| # | Document | What it covers |
|---|---|---|
| 00 | [`00-INDEX.md`](00-INDEX.md) | This index — document map, repository map, conventions |
| 01 | [`01-PROJECT-OVERVIEW.md`](01-PROJECT-OVERVIEW.md) | Executive summary, final result, method, provenance, quick commands |
| 02 | [`02-NCTB-CURRICULUM-2026.md`](02-NCTB-CURRICULUM-2026.md) | Full NCTB curriculum reference for 2026 — stages, class-wise textbooks (Bangla & English versions), SSC/HSC groups and subject codes, grading, madrasa/technical/ethnic streams, library coverage crosswalk |
| 03 | [`03-LIBRARY-ORGANIZATION.md`](03-LIBRARY-ORGANIZATION.md) | How `library/` is structured: hierarchy rules, naming conventions, group taxonomy, series vocabulary, server-folder mapping, file-renaming rules, special cases, re-run instructions |
| 04 | [`04-LIBRARY-TREE.md`](04-LIBRARY-TREE.md) | Complete folder tree of `library/` — 453 directories, 299 folders holding PDFs (292 terminal), PDF count per folder |
| 05 | [`05-CATALOG-AND-DATA.md`](05-CATALOG-AND-DATA.md) | Data reference: `manifest.csv` dictionary, `pdf-catalog.json`, source lists, raw Hive DB, curriculum JSON, logs, tools, data flow |
| 06 | [`06-DOWNLOAD-RECORD.md`](06-DOWNLOAD-RECORD.md) | Download run record: parameters, timeline, totals, failures, dead URLs, resolution notes, password recovery & decryption |
| 07 | [`07-VERIFICATION.md`](07-VERIFICATION.md) | Verification procedure, checks performed, latest results, expected values, remediation |

## Repository map

| Path | Kind | Contents |
|---|---|---|
| `library/` | data | 4,546 PDFs · 60.41 GB · 453 directories |
| `catalog/` | data | `manifest.csv`, `pdf-sources.txt`, `pdf-sources.csv`, `pdf-catalog.json`, `raw/` (app Hive DB) |
| `curriculum/` | data | `nctb_curriculum_2026.json` — machine-readable twin of doc 02 |
| `logs/` | data | `download.log`, `downloads_manifest.jsonl`, `organize_map.json`, `decrypt_results.jsonl`, `verification.json` |
| `tools/` | code | `library_map.py`, `organize_library.py`, `download_all.py`, `verify.py` |
| `docs/` | docs | This numbered documentation set (00–07) |
| `README.md` | docs | Short landing page at the repository root |

## Conventions

- **Numbered docs:** every document is prefixed `NN-` in reading order; `00-INDEX.md` is the entry point.
- **Single source of narrative:** Markdown lives only in `docs/` (plus the short root `README.md`). Data folders contain no prose docs.
- **Cross-links:** documents link to each other by relative filename (`03-LIBRARY-ORGANIZATION.md`); data and tools are referenced by repository-relative path (`../catalog/manifest.csv`).
- **Generated artifacts:** `04-LIBRARY-TREE.md` is generated from the filesystem; `07-VERIFICATION.md` records the output of `tools/verify.py`; `06-DOWNLOAD-RECORD.md` records `logs/download.log`.
- **Machine-readable twin:** doc 02 has a JSON twin at `../curriculum/nctb_curriculum_2026.json` (schema v2.0).
