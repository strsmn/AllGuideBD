<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/guidebookbd-logo-white.png">
    <img src="docs/assets/guidebookbd-logo-dark.png" alt="Guide Book BD" width="420">
  </picture>
</p>

# AllGuideBD — Guide Book BD Archive Index & Toolkit

Catalog, NCTB-curriculum reference, documentation and reproducible tooling for the **Guide Book BD** PDF archive (`com.tammustudio.bdguidebook` v1.0.35, API `https://bdguidebook.tammustudio.top`).

The archive itself is **4,546 unique PDFs · 60.41 GB**, indexed across 4,550 catalog rows and organized into an NCTB-2026-aligned library tree. The PDFs are **not stored in this repository** (GitHub cannot host a 60 GB library — see [Library & repository scope](#library--repository-scope)); this repository is the complete index, curriculum reference, documentation set and toolchain that describes, rebuilds and verifies it.

Every PDF in the library now opens without a password: the **1,985 files that shipped encrypted** in the app (AES-256, revision 6) were decrypted in place — see [06 §7 — Password recovery and decryption](docs/06-DOWNLOAD-RECORD.md#7-password-recovery-and-decryption).

## Archive at a glance

| Metric | Value |
|---|---|
| Catalog rows (chapters/books with a PDF source) | 4,550 |
| Unique PDF files | **4,546** |
| Total size | **60.41 GB** |
| Library folders | 453 directories · 299 folders holding PDFs (292 terminal) · 0 empty |
| Dead source URLs (HTTP 404 on the server) | 3 |
| Duplicate-path row (`/bookus/` typo → `/books/`) | 1 |
| Integrity check | 0 missing · 0 size mismatches · 0 invalid headers · 0 stray files — **PASS** |
| Password-protected PDFs (as downloaded → after unlock) | 1,985 → **0** (all 4,546 open without a password) |

| Stage | Files | Size (GB) | Library path |
|---|---|---|---|
| Primary (Class 1–5) | 674 | 3.03 | `library/01_Primary/` |
| Secondary (Class 6–10) | 1,678 | 19.23 | `library/02_Secondary/` |
| SSC (2026 · 2027 Supplement · 2027 Test Papers) | 1,299 | 23.18 | `library/03_SSC/` |
| HSC (Board QA · Test Papers) | 840 | 14.61 | `library/04_HSC/` |
| Scholarship (Class 5 · Class 8) | 55 | 0.36 | `library/05_Scholarship/` |
| **Total** | **4,546** | **60.41** | `library/` |

## Repository layout

```
.
├── README.md            this landing page
├── docs/                numbered documentation 00–07
├── catalog/             manifest.csv, pdf-sources.*, pdf-catalog.json, raw/ Hive DB
├── curriculum/          nctb_curriculum_2026.json (schema v2.0)
├── tools/               library_map.py · organize_library.py · download_all.py · verify.py
├── logs/                download.log · downloads_manifest.jsonl · organize_map.json · decrypt_results.jsonl · verification.json
└── library/             4,546 PDFs — git-ignored, rebuilt with tools/download_all.py
```

## Documentation

All narrative documentation lives in [`docs/`](docs/00-INDEX.md):

| # | Document | What it covers |
|---|---|---|
| 00 | [Documentation Index](docs/00-INDEX.md) | Document map, repository map, conventions |
| 01 | [Project Overview](docs/01-PROJECT-OVERVIEW.md) | Result, method, provenance, quick commands |
| 02 | [NCTB Curriculum 2026](docs/02-NCTB-CURRICULUM-2026.md) | 506 textbooks / 27 classes, class-wise textbook lists (Bangla & English versions), SSC/HSC groups & subject codes, grading, madrasa/technical/ethnic streams, library coverage crosswalk |
| 03 | [Library Organization](docs/03-LIBRARY-ORGANIZATION.md) | Hierarchy rules, naming conventions, group taxonomy, 274-entry server mapping, special cases |
| 04 | [Library Tree](docs/04-LIBRARY-TREE.md) | Complete 453-folder tree with PDF counts per folder |
| 05 | [Catalog & Data](docs/05-CATALOG-AND-DATA.md) | `manifest.csv` data dictionary, JSON fields, logs, tools, data flow |
| 06 | [Download Record](docs/06-DOWNLOAD-RECORD.md) | Run timeline, totals, failures, dead URLs, reconciliation, password recovery & decryption |
| 07 | [Verification](docs/07-VERIFICATION.md) | Checks, latest results, expected values, remediation |

## Library organization

The library follows the NCTB stages and the group system restored for 2026:

```
library/
├── 01_Primary/            Class_01 … Class_05   → Subject → [Series]
├── 02_Secondary/          Class_06 … Class_10   → Subject → Series
├── 03_SSC/
│   ├── SSC_2026/                               → Group → Subject → [Series]
│   ├── SSC_2027_Supplement/                    → Group → Subject
│   └── SSC_2027_Test_Papers/                   → Group → Subject → Test_Papers|Lecture_Test_Papers → Questions|Answers
├── 04_HSC/
│   ├── HSC_Board_QA/                           → Group → Subject
│   └── HSC_Test_Papers/                        → Group → Subject
└── 05_Scholarship/
    ├── Class_05_Scholarship_2026/              → Subject
    └── Class_08_Scholarship/                   → Subject
```

- **Groups (SSC/HSC):** `Common`, `Science`, `Business_Studies`, `Humanities`, `Optional` (Agriculture Studies, Home Science).
- **Series:** Panjeree, Lecture, Newton, Young_Learner, Perfection, Byakoron, Bashaniti, Edition_1/2, Suggestion, plus exam resources (`Test_Papers`, `Math_Supplement_2026`, `SSC_500_MCQ`, …).
- **File names:** timestamps and redundant prefixes stripped; generic numbered files (`acc1.pdf`, `q_01.pdf`, …) renamed from their catalog chapter titles (`01 - হিসাববিজ্ঞান পরিচিতি.pdf`); SSC 2027 test papers split into `Questions/` (`q_*`) and `Answers/` (`a_*`).
- Full rules, examples and the 274-entry server-folder map: [03 — Library Organization](docs/03-LIBRARY-ORGANIZATION.md) · `tools/library_map.py`.
- Complete folder tree: [04 — Library Tree](docs/04-LIBRARY-TREE.md).

## NCTB curriculum reference

[`docs/02-NCTB-CURRICULUM-2026.md`](docs/02-NCTB-CURRICULUM-2026.md) and its machine-readable twin [`curriculum/nctb_curriculum_2026.json`](curriculum/nctb_curriculum_2026.json) document the researched NCTB structure for 2026:

- **506 textbooks across 27 classes** — Pre-Primary 4; Class 1–2: 6 each; Class 3–5: 18 each; Class 6–8: 44 each; Class 9–10: 66; HSC NCTB 2026–27 list: 5; Madrasa 106; Technical 123; ethnic minority 4.
- **Class-wise textbook lists** (Bangla and English versions) for every class, Pre-Primary through Class 10.
- **SSC & HSC groups** (Science, Business Studies, Humanities) with subject codes, compulsory/optional rules, SSC 2026 abbreviated-syllabus mark distribution and the full 2027 Science-group mark table.
- **Assessment & grading** — GPA scale (A+ 80–100 = 5.00 … F 0–32 = 0.00), 33-mark pass rule, fourth-subject rule; PEC/PSC and JSC/JDC discontinued.
- **Education boards** (11, with SMS codes and websites) and public exams (SSC/Dakhil/SSC Vocational, HSC/Alim/HSC Vocational).
- **Full madrasa book lists** (Ibtedayi 1–5, Dakhil 6–10), **technical** Class 6–10 trade books, and **ethnic-minority** mother-tongue books.
- **Archive coverage crosswalk** — what the library holds for every class/exam against the NCTB structure.

## Data & catalog

| Path | Description |
|---|---|
| `catalog/manifest.csv` | Authoritative index — 4,550 rows: `stage`, `class_level`, `section`, `subject`, `resource`, `local_file`, `bytes`, `status`, `title`, `pdf_path`, `pdf_url`, `pages`, `size_mb`, `order`, `thumbnail` |
| `catalog/pdf-catalog.json` | Raw structured catalog extracted from the app (chapter records) |
| `catalog/pdf-sources.txt` / `.csv` | All 4,550 source URLs (one per line / metadata table) |
| `catalog/raw/` | Raw app Hive database (`books.hive`, `categories.hive`, `chapters.hive`) — source of the 4,550 paths |
| `logs/download.log` | Original run log (4.33 h, 8 workers, 4.0–4.8 MB/s) |
| `logs/downloads_manifest.jsonl` | Per-file download outcomes (`ok`, `skip`, `fail`, `stop`) |
| `logs/organize_map.json` | Old mirror path → library path for all 4,546 moved files |
| `logs/decrypt_results.jsonl` | Per-file decryption outcomes for the 1,985 originally encrypted PDFs (`pages`, `before`, `after`) |
| `logs/verification.json` | Latest machine-readable `tools/verify.py` summary |

Full data dictionary: [05 — Catalog & Data](docs/05-CATALOG-AND-DATA.md).

## Tools

| Tool | Purpose |
|---|---|
| `tools/library_map.py` | Canonical server-path → library-path mapping (274 folder entries), filename cleanup, path validation, self-test |
| `tools/organize_library.py` | Migrates a raw `pdfs/books/…` mirror into `library/` (strict pre-flight, collision handling, atomic provenance map) |
| `tools/download_all.py` | Resumable concurrent downloader with retries, `.part` + `%PDF` + Content-Length validation, auth-failure guard, graceful interrupt |
| `tools/verify.py` | Integrity check of `library/` against `catalog/manifest.csv` (missing, size, header, stray/part/unlisted, empty dirs) |

```bash
# self-test the mapping module
python tools/library_map.py

# verify a local library/ (full header check; --no-headers for the fast path)
python tools/verify.py
python tools/verify.py --no-headers

# rebuild a raw mirror into the organized tree (dry-run first)
python tools/organize_library.py --dry-run
python tools/organize_library.py --execute

# download / resume straight into library/ — credentials are supplied at runtime, never stored
python tools/download_all.py \
  --token <x-access-token> --api-key <app-api-key> --device-id <device-id> \
  --workers 8
# or via environment variables: GB_TOKEN, GB_API_KEY, GB_DEVICE_ID
```

All tools are pure Python 3 (standard library; `download_all.py` additionally needs `requests`), have built-in `--help`, validate their arguments, and use exit codes `0` success / `1` failures / `2` setup or abort.

## Library & repository scope

- **What is committed:** documentation, catalog data, raw app Hive DB, curriculum reference, tooling and run logs (~30 MB).
- **What is not committed:** `library/` — 4,546 PDFs, 60.41 GB. GitHub repositories are limited to ~1 GB recommended (2 GB per push; 100 MB per file), so the PDFs are kept local and the folder is listed in `.gitignore`.
- **How to rebuild `library/`:** run `tools/download_all.py` with a valid device token, app key and device ID (24 h token lifetime); files land directly in the NCTB-aligned tree via `tools/library_map.py`. Then confirm with `tools/verify.py` against `catalog/manifest.csv` (expected: 4,546 files, 60.41 GB, 0 failures). **Caveat:** the server still serves the 1,985 originally encrypted files, so a fresh download brings them back password-protected with pre-decryption sizes; the manifest `bytes` describe the unlocked library, so expect 1,985 size mismatches until they are decrypted again (see [06 §7.4](docs/06-DOWNLOAD-RECORD.md#74-reproducibility-note)).
- **Password-protected PDFs:** 1,985 of the 4,546 files were AES-256 (R6) encrypted when downloaded. Their per-chapter passwords were recovered from the app's password service and all 1,985 files were decrypted in place (qpdf/pikepdf, same page count, verified to open without a password). `catalog/manifest.csv` `bytes` and `logs/decrypt_results.jsonl` record the post-decryption sizes. Details: [06 §7](docs/06-DOWNLOAD-RECORD.md#7-password-recovery-and-decryption).
- **Unresolved sources:** 3 catalog URLs return HTTP 404 on the server (their newer editions are present); 1 row carries a `/bookus/` typo and resolves to the existing `/books/` file. Details: [01 — Project Overview](docs/01-PROJECT-OVERVIEW.md) and [06 — Download Record](docs/06-DOWNLOAD-RECORD.md).
- **Credentials:** no API key, device ID or access token is stored in this repository; `download_all.py` accepts them only via flags or environment variables.

## Verification

Latest full run of `python tools/verify.py` (see [07 — Verification](docs/07-VERIFICATION.md)):

```json
{
  "catalog_rows": 4550,
  "status": { "downloaded": 4546, "missing-server-404": 3, "duplicate-path": 1 },
  "pdf_files_on_disk": 4546,
  "total_gb": 60.41,
  "by_stage": { "HSC": 840, "Primary": 674, "SSC": 1299, "Scholarship": 55, "Secondary": 1678 },
  "missing_files": 0,
  "size_mismatches": 0,
  "invalid_headers": 0,
  "part_files": 0,
  "non_pdf_files": 0,
  "unlisted_files": 0,
  "empty_dirs": 0
}
```

All 4,546 PDFs also open without a password (verified with pikepdf/qpdf after the in-place decryption of the 1,985 originally encrypted files).
