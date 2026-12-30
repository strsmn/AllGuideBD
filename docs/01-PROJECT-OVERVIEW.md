# 01 — Project Overview

> Executive summary of the Guide Book BD archive: what was extracted, what is in the repository, how it was done and how it is verified.
> Part of the [documentation set](00-INDEX.md) · next: [02 — NCTB Curriculum 2026](02-NCTB-CURRICULUM-2026.md)

## 1. Result

| Metric | Value |
|---|---|
| Source app | Guide Book BD — `com.tammustudio.bdguidebook` v1.0.35 (version code 36) |
| API base | `https://bdguidebook.tammustudio.top` |
| Catalog rows (chapters with a PDF source) | 4,550 |
| Unique PDF files on disk | **4,546** |
| Total size | **60.41 GB** |
| Library folders | 453 directories · 299 folders holding PDFs (292 terminal) · 0 empty |
| Invalid PDF headers / partial / stray / unlisted files | 0 / 0 / 0 / 0 |
| Dead source URLs (HTTP 404 on the server) | 3 |
| Duplicate-path row (`/bookus/` typo → `/books/`) | 1 |
| Password-protected PDFs (as downloaded → after unlock) | 1,985 → **0** (all 4,546 open without a password) |
| Download time | 4.33 h (8 workers, 4.0–4.8 MB/s) |
| Decryption time | 18.3 min (1,985 files, 20.34 GB, 2 workers, in place) |

### Files by stage

| Stage | Files | Size (GB) | Location |
|---|---|---|---|
| Primary (Class 1–5) | 674 | 3.03 | `library/01_Primary/` |
| Secondary (Class 6–10) | 1,678 | 19.23 | `library/02_Secondary/` |
| SSC (2026 · 2027 Supplement · 2027 Test Papers) | 1,299 | 23.18 | `library/03_SSC/` |
| HSC (Board QA · Test Papers) | 840 | 14.61 | `library/04_HSC/` |
| Scholarship (Class 5 · Class 8) | 55 | 0.36 | `library/05_Scholarship/` |
| **Total** | **4,546** | **60.41** | `library/` |

### Unresolved source URLs (3)

These catalog rows point to files that no longer exist on the server (HTTP 404); their newer `(২)` editions in the same folder are present:

- `/uploads/pdfs/books/class8/bangla2nd8_lecture/Class 8- বাংলা ২য় - ক বিভাগ: ব্যাকরণ অংশ (বহুনির্বাচনী) - ২০২৫.pdf`
- `/uploads/pdfs/books/class8/bangla2nd8_lecture/Class 8- বাংলা ২য় - খ বিভাগ: নির্মিতি (রচনামূলক) - ২০২৫.pdf`
- `/uploads/pdfs/books/class8/bangla2nd8_lecture/Class 8- বাংলা ২য় - স্পেশাল মডেল টেস্ট - ২০২৫.pdf`

The fourth failure in the original log (`/uploads/pdfs/bookus/class1/…` — a typo in the app's database) was resolved: the file exists at `/uploads/pdfs/books/class1/…` (392,996 bytes on the server; the unlocked on-disk copy is 390,037 bytes) and is already on disk; the row is marked `duplicate-path` in the manifest.

## 2. What is in the repository

```
guidebookbd/
├── README.md              short landing page
├── docs/                  numbered documentation 00–07 (this set)
├── library/               4,546 PDFs, 60.41 GB, NCTB-aligned tree
├── catalog/               manifest.csv, pdf-sources.txt/.csv, pdf-catalog.json, raw/ Hive DB
├── curriculum/            nctb_curriculum_2026.json (machine-readable twin of doc 02)
├── tools/                 library_map.py · organize_library.py · download_all.py · verify.py
└── logs/                  download.log · downloads_manifest.jsonl · organize_map.json · decrypt_results.jsonl · verification.json
```

The archive contains **study guides, test papers, board-question analyses, supplements and scholarship booklets** that follow the NCTB curriculum — not the NCTB textbooks themselves. See [02 — NCTB Curriculum 2026](02-NCTB-CURRICULUM-2026.md) for the curriculum reference and coverage crosswalk.

## 3. How it was obtained

1. **Static analysis** — the APK splits were decompiled with JADX/Apktool and the API was mapped. Catalog endpoints require three headers (`x-api-key`, `x-device-id`, `x-access-token`); device access is gated by Play Integrity attestation (`playIntegrityMode: enforce`).
2. **Device attestation** — the Play-signed app was run in an isolated Android test environment whose client-side device checks passed and whose Play Integrity attestation was accepted; the server approved the test device and issued a device token.
3. **Catalog extraction** — the app's Hive database (`books.hive`, `categories.hive`, `chapters.hive`) was pulled and its binary records parsed: 5,223 chapter records → 4,550 unique `/uploads/pdfs/books/...pdf` paths. Raw boxes are kept in `catalog/raw/`.
4. **Token recovery** — the 24-hour `x-access-token` was held only in the app's process memory (not on disk); it was recovered from the running process and used for the download. No credentials are stored in this repository.
5. **Download** — 8 workers, 5 retries, `.part` + `%PDF` validation, 4.33 h: 4,543 downloaded (+3 smoke-test files), 60.39 GB; 4 failures (3 dead 404s + 1 `/bookus/` typo). Details: [06 — Download Record](06-DOWNLOAD-RECORD.md).
6. **Organization** — 4,546 files moved from the raw server mirror into the NCTB-aligned tree and renamed; manifest, tools and docs regenerated. Rules: [03 — Library Organization](03-LIBRARY-ORGANIZATION.md); full tree: [04 — Library Tree](04-LIBRARY-TREE.md).
7. **Verification** — walked all 4,546 files: 0 missing, 0 size mismatches, 0 invalid headers, 0 stray/partial/unlisted files, 0 empty folders. Details: [07 — Verification](07-VERIFICATION.md).
8. **Unlocking** — 1,985 of the 4,546 PDFs were AES-256 (R6) encrypted. The app's `/api/chapters/{id}/password` service returns a `pdfPassword` per chapter as a comma-separated, XOR-obfuscated byte string; the device token recovered in step 4 was used to query it. The responses yielded four distinct passwords covering all 1,985 files (973 · 316 · 331 · 365). Every encrypted file was decrypted in place with pikepdf/qpdf, verified to open without a password and to keep its page count, and `catalog/manifest.csv` `bytes` was refreshed to the post-decryption on-disk sizes. Per-file outcomes: [`../logs/decrypt_results.jsonl`](../logs/decrypt_results.jsonl); method: [06 §7](06-DOWNLOAD-RECORD.md#7-password-recovery-and-decryption). A fresh `tools/download_all.py` run fetches the server's still-encrypted originals — see the reproducibility note in [06 §7.4](06-DOWNLOAD-RECORD.md#74-reproducibility-note).

## 4. Quick commands

```powershell
# integrity check (full header check; --no-headers skips reading the first 5 bytes of every file)
python tools/verify.py

# inspect / re-apply the organization mapping to a raw server mirror in pdfs/books/ (normally not needed)
python tools/organize_library.py --dry-run
python tools/organize_library.py --execute

# re-download / resume straight into library/ — credentials are supplied at runtime and never stored
# (alternatively set GB_TOKEN, GB_API_KEY and GB_DEVICE_ID in the environment)
python tools/download_all.py --token <x-access-token> --api-key <app-api-key> --device-id <device-id> --workers 8
```

## 5. Documentation map

| Doc | Read it for |
|---|---|
| [00 — Index](00-INDEX.md) | Document map and conventions |
| [01 — Project Overview](01-PROJECT-OVERVIEW.md) | This summary |
| [02 — NCTB Curriculum 2026](02-NCTB-CURRICULUM-2026.md) | Curriculum structure, textbook lists, groups, codes, grading, streams, coverage |
| [03 — Library Organization](03-LIBRARY-ORGANIZATION.md) | Folder hierarchy, naming rules, mapping, special cases |
| [04 — Library Tree](04-LIBRARY-TREE.md) | Complete folder tree with PDF counts |
| [05 — Catalog & Data](05-CATALOG-AND-DATA.md) | Data dictionary, logs, tools, data flow |
| [06 — Download Record](06-DOWNLOAD-RECORD.md) | Run timeline, totals, failures |
| [07 — Verification](07-VERIFICATION.md) | Checks, latest results, expected values |
