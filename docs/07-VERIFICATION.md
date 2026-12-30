# 07 — Verification

> Integrity verification procedure and latest results for `library/`. Part of the [documentation set](00-INDEX.md) · checker: [`../tools/verify.py`](../tools/verify.py) · index: [`../catalog/manifest.csv`](../catalog/manifest.csv)

## 1. How to run

```powershell
# full check — reads the first 5 bytes of every PDF (slow on a spinning disk; run when the archive changes)
python tools/verify.py

# fast check — skips the %PDF magic read (walks files, compares sizes and paths)
python tools/verify.py --no-headers

# also write the JSON summary atomically to a file
python tools/verify.py --json-out logs/verification.json
```

Optional flags: `--library-dir <path>`, `--manifest <path>`, `--max-errors N` (default 10 examples per category). Exit codes: `0` every check passed, `1` verification failures (offending paths listed), `2` setup error (missing manifest/library or bad manifest columns).

## 2. What is checked

| Check | Meaning |
|---|---|
| `catalog_rows` | Number of rows in `catalog/manifest.csv` (expected 4,550) |
| `status` | Breakdown: `downloaded`, `missing-server-404`, `duplicate-path` |
| `pdf_files_on_disk` | Actual PDF files under `library/` (expected 4,546) |
| `total_gb` | Sum of file sizes (expected 60.41) |
| `by_stage` | Unique files per stage — Primary 674 · Secondary 1,678 · SSC 1,299 · HSC 840 · Scholarship 55 |
| `missing_files` | Manifest rows whose `local_file` does not exist in `library/` |
| `size_mismatches` | On-disk size differs from the `bytes` column |
| `invalid_headers` | File does not start with `%PDF` |
| `part_files` | Leftover `.part` downloads |
| `non_pdf_files` | Any file under `library/` that is not `.pdf` |
| `unlisted_files` | PDF on disk that no manifest row points to |
| `empty_dirs` | Empty directories under `library/` |

## 3. Latest result — 2026-12-30 (after decryption)

Command: `python tools/verify.py --json-out logs/verification.json` (full header check) · exit code `0`. The JSON below is saved verbatim in [`../logs/verification.json`](../logs/verification.json).

```json
{
  "catalog_rows": 4550,
  "status": {
    "downloaded": 4546,
    "missing-server-404": 3,
    "duplicate-path": 1
  },
  "pdf_files_on_disk": 4546,
  "total_gb": 60.41,
  "by_stage": {
    "HSC": 840,
    "SSC": 1299,
    "Scholarship": 55,
    "Primary": 674,
    "Secondary": 1678
  },
  "missing_files": 0,
  "size_mismatches": 0,
  "invalid_headers": 0,
  "part_files": 0,
  "non_pdf_files": 0,
  "unlisted_files": 0,
  "empty_dirs": 0
}
```

| Stage | Files | Size (GB) |
|---|---|---|
| Primary | 674 | 3.03 |
| Secondary | 1,678 | 19.23 |
| SSC | 1,299 | 23.18 |
| HSC | 840 | 14.61 |
| Scholarship | 55 | 0.36 |
| **Total** | **4,546** | **60.41** |

The 3 `missing-server-404` rows have no `local_file` (dead URLs on the server, listed in [01 — Project Overview](01-PROJECT-OVERVIEW.md#unresolved-source-urls-3)). The `duplicate-path` row shares its file with the canonical `/books/` row and therefore adds no extra file.

**Password state:** all 4,546 PDFs open without a password. The 1,985 files that were AES-256 encrypted as downloaded were decrypted in place on 2026-12-30 (see [06 §7](06-DOWNLOAD-RECORD.md#7-password-recovery-and-decryption)); a separate full pass with `pikepdf.open()` (no password) confirmed **4,546 / 4,546 opened, 0 still encrypted, 0 failures, 114,606 pages total** (347 s, 4 workers) and the same page counts as recorded during decryption (`logs/decrypt_results.jsonl`).

## 4. Expected values (what "healthy" looks like)

| Field | Expected |
|---|---|
| `catalog_rows` | 4,550 |
| `status.downloaded` | 4,546 |
| `status.missing-server-404` | 3 |
| `status.duplicate-path` | 1 |
| `pdf_files_on_disk` | 4,546 |
| `total_gb` | 60.41 |
| `by_stage` | Primary 674 · Secondary 1,678 · SSC 1,299 · HSC 840 · Scholarship 55 |
| `missing_files` / `size_mismatches` / `invalid_headers` | 0 / 0 / 0 |
| `part_files` / `non_pdf_files` / `unlisted_files` / `empty_dirs` | 0 / 0 / 0 / 0 |

`tools/verify.py` does not inspect PDF encryption; a separate full pass with `pikepdf.open()` (no password) confirmed **0 encrypted PDFs** and **4,546 / 4,546 opened** (see §3).

If `missing_files` or `invalid_headers` is non-zero after a fresh download, re-run `python tools/download_all.py --token <fresh-token>` (valid files are skipped; only missing/corrupt ones are re-fetched), then re-run `verify.py`. If `unlisted_files` or `empty_dirs` is non-zero, the library was edited outside the manifest — reconcile with `tools/organize_library.py --dry-run` or remove the stray entries.

**After a fresh download:** the server still serves the 1,985 originally encrypted files, so `download_all.py` brings them back password-protected with their pre-decryption sizes (`logs/downloads_manifest.jsonl` `bytes`; mapped through `logs/organize_map.json`, and equal to the `before` field in `logs/decrypt_results.jsonl`). `catalog/manifest.csv` `bytes` holds the unlocked sizes, so `verify.py` will report **1,985 size mismatches** until those files are decrypted in place again (see [06 §7.4](06-DOWNLOAD-RECORD.md#74-reproducibility-note)).

## 5. Verification history

| Date | State | Result |
|---|---|---|
| 2026-12-30 02:06 | Raw server mirror (`pdfs/books/…`) before organization | 4,546 PDFs, 60.41 GB, 0 invalid headers, 0 `.part`, 0 failures beyond the 4 known rows |
| 2026-12-30 (after organization) | `library/` NCTB-aligned tree | 4,546 PDFs, 60.41 GB, 0 missing, 0 size mismatches, 0 invalid headers, 0 stray/unlisted, 0 empty dirs — **PASS** |
| 2026-12-30 (after docs move) | `library/` unchanged | `verify.py --no-headers` — PASS |
| 2026-12-30 20:31–20:50 | 1,985 AES-256 PDFs decrypted in place; manifest `bytes` refreshed | 1,985 / 1,985 OK; 4,546 PDFs open without a password (`pikepdf.open`, `is_encrypted == false`) |
| 2026-12-30 (after decryption) | `library/` unlocked, manifest updated | `verify.py --json-out logs/verification.json` → 4,546 PDFs, 60.41 GiB, 0 missing, 0 size mismatches, 0 invalid headers, 0 stray/unlisted, 0 empty dirs — **PASS** |
