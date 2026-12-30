# 05 — Catalog & Data Reference

> Data dictionary and file reference for everything outside `library/`: `catalog/`, `curriculum/`, `logs/` and `tools/`.
> Part of the [documentation set](00-INDEX.md) · related: [03 — Library Organization](03-LIBRARY-ORGANIZATION.md) · [06 — Download Record](06-DOWNLOAD-RECORD.md) · [07 — Verification](07-VERIFICATION.md)

## 1. Data flow

```
Guide Book BD app (Hive DB)
        │  parse chapters.hive / books.hive / categories.hive
        ▼
catalog/pdf-catalog.json ──► catalog/pdf-sources.txt   (4,550 URLs)
        │                └──► catalog/pdf-sources.csv   (metadata table)
        │
        │  tools/download_all.py --token … --api-key … --device-id …   (downloads to library/ via tools/library_map.py)
        ▼
library/<NCTB-aligned tree>/…pdf   ◄── tools/organize_library.py (one-off move from pdfs/books mirror)
        │
        │  GET /api/chapters/{id}/password → pdfPassword (XOR 0x5A) → pikepdf decrypt in place (1,985 files; see 06 §7)
        ▼
library/ (unlocked: 4,546 plain PDFs) ──► logs/decrypt_results.jsonl (pages, before/after bytes)
        │
        ├──► catalog/manifest.csv          (authoritative index: 4,550 rows → local_file, bytes, status)
        ├──► logs/organize_map.json        (old path → new path for all 4,546 files)
        └──► tools/verify.py               (integrity check against manifest.csv)
```

## 2. `catalog/`

| File | Size | Description |
|---|---|---|
| `manifest.csv` | 3.6 MB | Authoritative index — one row per catalog entry (4,550 rows), with resolved library path, file size and status |
| `pdf-catalog.json` | 5.5 MB | Structured catalog extracted from the app (raw chapter records: title, paths, thumbnail, pages, order, description) |
| `pdf-sources.txt` | 1.4 MB | 4,550 source URLs, one per line |
| `pdf-sources.csv` | 2.7 MB | URL + title + thumbnail + size_mb + pages + order |
| `raw/books.hive` | 215 KB | Raw app Hive box (books table) |
| `raw/categories.hive` | 9.9 MB | Raw app Hive box (categories table) |
| `raw/chapters.hive` | 3.7 MB | Raw app Hive box (chapter records — source of the 4,550 PDF paths) |

### 2.1 `manifest.csv` columns

| Column | Example | Description |
|---|---|---|
| `stage` | `HSC` | Library stage: `Primary`, `Secondary`, `SSC`, `HSC`, `Scholarship`; empty for the 3 dead rows |
| `class_level` | `HSC Board QA` | Class (`Class 01` … `Class 10`) or exam/resource family (`SSC 2026`, `SSC 2027 Supplement`, `SSC 2027 Test Papers`, `HSC Board QA`, `HSC Test Papers`, `Class 05 Scholarship 2026`, `Class 08 Scholarship`) |
| `section` | `Business_Studies` | Curriculum group (`Common`, `Science`, `Business_Studies`, `Humanities`, `Optional`) or stream (`Madrasa_Ibtedayi`, `Madrasa_Dakhil`, `Religion_and_Moral_Education`, `Dakhil`) |
| `subject` | `Accounting_1st_Paper` | Subject folder (nested part for religion/madrasa subjects is stored in `subject` as `Religion_and_Moral_Education/Islam`) |
| `resource` | `Test_Papers/Questions` | Series or resource subfolder below the subject (`Panjeree`, `Newton`, `Lecture`, `Test_Papers/Answers`, `Made_Easy_Test_Paper`, …); empty if PDFs sit directly in the subject folder |
| `local_file` | `04_HSC/HSC_Board_QA/Business_Studies/Accounting_1st_Paper/01 - হিসাববিজ্ঞান পরিচিতি.pdf` | Path relative to `library/`; empty for dead rows |
| `bytes` | `11482011` | Actual file size on disk (verified; post-decryption for the 1,985 unlocked files — see [06 §7](06-DOWNLOAD-RECORD.md#7-password-recovery-and-decryption)); empty for dead rows |
| `status` | `downloaded` | `downloaded` (4,546) · `missing-server-404` (3) · `duplicate-path` (1) |
| `title` | `হিসাববিজ্ঞান পরিচিতি` | Chapter/paper title from the app database (also used to name generic files) |
| `pdf_path` | `/uploads/pdfs/books/accounting1_boardqa/acc1.pdf` | Original server path from the catalog (kept for provenance) |
| `pdf_url` | `https://bdguidebook.tammustudio.top/uploads/pdfs/books/accounting1_boardqa/acc1.pdf` | Percent-encoded source URL |
| `pages` | `11.0` | Page count reported by the app (may be `0.0` when unknown) |
| `size_mb` | `34.0` | App-reported size field (metadata only; **not** the actual file size — use `bytes`) |
| `order` | `1.0` | Chapter order within the book as recorded by the app |
| `thumbnail` | `/uploads/images/books/boardqa/HSC_Exam_2027_Preparation_Poster.png` | Cover/thumbnail path from the app |

Status values:

- `downloaded` — file present in `library/`, size verified, `%PDF` header verified.
- `duplicate-path` — row with the `/bookus/` typo; points to the same local file as the canonical `/books/` row (class 1 Ad-durusul Arabiyyah, পাঠ ২).
- `missing-server-404` — server returns 404 for the URL; no file exists (3 rows, all `class8/bangla2nd8_lecture`).

### 2.2 `pdf-catalog.json` fields

| Field | Description |
|---|---|
| `title` | Chapter/paper title |
| `pdf_path` | Server path under `/uploads/pdfs/…` |
| `pdf_url` | Percent-encoded absolute URL |
| `pdf_url_raw` | Absolute URL without encoding |
| `thumbnail` | Thumbnail path |
| `size_mb` | App-reported size metadata |
| `pages` | App-reported page count |
| `order` | Chapter order |
| `desc` | Description text from the app |

## 3. `curriculum/`

| File | Description |
|---|---|
| `nctb_curriculum_2026.json` | Machine-readable NCTB 2026 reference (schema v2.0, 12 top-level keys) — twin of [02 — NCTB Curriculum 2026](02-NCTB-CURRICULUM-2026.md) |

Top-level keys: `meta` (sources, method) · `quick_facts` · `education_system` (stages summary, 11 boards, public exams, grading) · `stages` · `class_textbooks_2026` (Class 1–9-10, Bangla + English versions) · `madrasa_stream_2026` (Ibtedayi 1–5, Dakhil 6–10) · `technical_stream_2026` (Class 6–10) · `ethnic_minority_2026` · `ssc` (groups, codes, exam 2026/2027) · `hsc` (groups, codes, NCTB 2026–27 books) · `grading` · `library_coverage` (archive crosswalk).

## 4. `logs/`

| File | Size | Description |
|---|---|---|
| `download.log` | 19 KB | Timestamped run log of the original download (start, progress every 25 files, failures, DONE) |
| `downloads_manifest.jsonl` | 1.6 MB | Per-file download outcomes (one JSON object per line: `t`, `status`, `path`, `local`, `bytes`, `err`); `bytes` is the download-time size (pre-decryption for the 1,985 unlocked files) and `local` is the raw-mirror path (`pdfs\books\…`) of the original run — map it to `library/` through `organize_map.json`; the current `download_all.py` writes the library-relative path instead |
| `organize_map.json` | 1.3 MB | Old relative path (`books/…`) → new library path for all 4,546 moved files |
| `decrypt_results.jsonl` | 470 KB | Per-file decryption outcomes for the 1,985 originally encrypted PDFs: `rel`, `status` (`OK`), `pages`, `before`, `after`, `sec` |
| `verification.json` | 445 B | Latest machine-readable output of `tools/verify.py` (after decryption) |

## 5. `tools/`

| Script | Purpose | Usage |
|---|---|---|
| `library_map.py` | Canonical mapping: `FOLDER_MAP` (274 entries), `CLASS5_SCHOLARSHIP_FILES`, `normalize_pdf_path()`, `split_pdf_path()`, `legacy_mirror_relpath()`, `clean_title()`, `clean_filename()`, `target_relpath(pdf_path, title)`, `validate_mapping()`; pure functions, strict errors, built-in self-test | `python tools/library_map.py` (runs the self-test) · imported by the other scripts |
| `organize_library.py` | Migrates a raw server mirror (`pdfs/books/…`) using `catalog/pdf-catalog.json`; strict pre-flight validation, case-insensitive collision handling, atomic `logs/organize_map.json`, empty-tree cleanup; exits 0 success / 1 move failure / 2 planning error | `python tools/organize_library.py --dry-run` · `--execute` · options `--source-dir`, `--library-dir`, `--catalog`, `--map-out`, `--allow-unmatched` |
| `download_all.py` | Resumable bulk downloader; thread-safe (`RLock`, one session per worker), atomic `.part` + `%PDF` + Content-Length validation, exponential backoff with `Retry-After`, 15-strike auth stop, graceful Ctrl+C; writes straight into `library/` via `library_map.target_relpath()`; credentials come from flags or env vars and are never stored; exits 0 success / 1 failures / 2 aborted or config error | `python tools/download_all.py --token <x-access-token> --api-key <app-api-key> --device-id <device-id> [--workers 8] [--limit N] [--max-attempts 5] [--base-url …] [--catalog …] [--library-dir …] [--log-dir …]` (env: `GB_TOKEN`, `GB_API_KEY`, `GB_DEVICE_ID`) |
| `verify.py` | Integrity check of `library/` against `catalog/manifest.csv`; unique-file dedupe (no double counting), path-traversal guard, missing/size/header checks, `.part`/stray/unlisted/empty-dir detection, atomic `--json-out`; exits 0 pass / 1 failures / 2 setup error | `python tools/verify.py` · `--no-headers` · `--json-out <path>` · `--library-dir`, `--manifest`, `--max-errors` |

`download_all.py` request headers: `x-api-key` (app key, passed via `--api-key`), `x-device-id` (approved device ID, passed via `--device-id`), `x-access-token` (device token, passed via `--token`, 24 h lifetime), `User-Agent: Dart/3.9 (dart:io)`, `Accept: application/pdf,*/*`. None of these credentials is stored in the repository. Base URL: `https://bdguidebook.tammustudio.top`.

## 6. Quick sanity queries

```powershell
# counts by status and stage (PowerShell)
Import-Csv catalog\manifest.csv | Group-Object status | Select-Object Name, Count
Import-Csv catalog\manifest.csv | Where-Object { $_.local_file } | Group-Object stage | Select-Object Name, Count

# list a class folder
Get-ChildItem library\02_Secondary\Class_09\Mathematics\Newton | Select-Object -First 5 Name

# show one manifest row
Import-Csv catalog\manifest.csv | Where-Object { $_.local_file -like '*Accounting_1st_Paper*' } | Select-Object -First 1
```
