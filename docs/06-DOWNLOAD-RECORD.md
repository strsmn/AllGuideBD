# 06 — Download Record

> Record of the original bulk download run (2026-12-29 21:45 → 2026-12-30 02:05) that fetched the 4,546-PDF archive.
> Part of the [documentation set](00-INDEX.md) · raw log: [`../logs/download.log`](../logs/download.log) · per-file outcomes: [`../logs/downloads_manifest.jsonl`](../logs/downloads_manifest.jsonl)

## 1. Run configuration

| Parameter | Value |
|---|---|
| Catalog | `catalog/pdf-catalog.json` — 4,550 rows |
| Workers | 8 concurrent threads |
| Retries | up to 5 attempts per file (exponential backoff + jitter) |
| Timeouts | connect 20 s · read 120 s |
| Integrity | stream to `.part`, require `%PDF` magic + ≥ 512 bytes, atomic rename |
| Auth headers | `x-api-key` (app key), `x-device-id` (approved device ID), `x-access-token` (device token, 24 h lifetime) — supplied at runtime, never stored in the repository |
| Base URL | `https://bdguidebook.tammustudio.top` |
| Smoke test | 3 files, 2 workers — 3/3 ok, 0.03 GB, 8 s (21:45:14 → 21:45:22) |
| Main run | start 21:45:27 · DONE 02:05:23 · 4.33 h |

## 2. Result

| Metric | Value |
|---|---|
| Rows processed | 4,550 |
| Downloaded in run (`ok`) | 4,543 |
| Skipped (`skip`, valid files from the smoke test) | 3 |
| Failed (`fail`) | 4 |
| Downloaded in run | 60.39 GB (60.41 GB on disk after the 3 smoke-test files) |
| Average rate | 4.0–4.8 MB/s (4.0 MB/s at the end) |
| Manifest after cleanup | 4,546 `downloaded` · 3 `missing-server-404` · 1 `duplicate-path` |

## 3. Timeline

| Time | Files done | OK | Fail | GB | Rate (MB/s) | ETA |
|---|---|---|---|---|---|---|
| 21:46:45 | 25 | 22 | 0 | 0.29 | 3.8 | 3.9 h |
| 21:52:28 | 100 | 97 | 0 | 1.22 | 3.0 | 5.2 h |
| 22:00:18 | 250 | 247 | 0 | 3.74 | 4.3 | 4.3 h |
| 22:15:04 | 500 | 497 | 0 | 7.72 | 4.4 | 4.0 h |
| 22:21:06 | 750 | 747 | 0 | 9.34 | 4.5 | 3.0 h |
| 22:24:51 | 1,000 | 997 | 0 | 10.27 | 4.4 | 2.3 h |
| 22:35:58 | 1,500 | 1,497 | 0 | 13.71 | 4.6 | 1.7 h |
| 22:47:06 | 2,000 | 1,994 | 3 | 17.21 | 4.8 | 1.3 h |
| 23:17:45 | 2,500 | 2,494 | 3 | 23.91 | 4.4 | 1.3 h |
| 23:53:52 | 3,000 | 2,994 | 3 | 32.96 | 4.4 | 1.1 h |
| 00:33:46 | 3,500 | 3,494 | 3 | 41.44 | 4.2 | 0.8 h |
| 01:05:49 | 4,000 | 3,994 | 3 | 49.21 | 4.2 | 0.5 h |
| 01:29:02 | 4,250 | 4,244 | 3 | 53.88 | 4.1 | 0.3 h |
| 01:59:31 | 4,500 | 4,494 | 3 | 59.31 | 4.0 | 0.0 h |
| 02:03:41 | 4,525 | 4,519 | 3 | 59.83 | 4.0 | 0.0 h |
| 02:05:23 | 4,550 | 4,543 | 4 | 60.39 | 4.0 | 0.0 h |

Notes: the 3 `skip` entries are the smoke-test files already on disk; they are counted in the 25-file progress steps from the start. The failure count rose from 0 to 3 at 22:46 (the three dead `class8` URLs) and to 4 at 02:05 (the `/bookus/` typo row).

## 4. Failures (4 rows)

| # | Time | Catalog path | Result | Resolution |
|---|---|---|---|---|
| 1 | 22:46:36 | `/uploads/pdfs/books/class8/bangla2nd8_lecture/Class 8- বাংলা ২য় - ক বিভাগ: ব্যাকরণ অংশ (বহুনির্বাচনী) - ২০২৫.pdf` | HTTP 404 | Dead URL on server; newer `(২)` edition present and downloaded |
| 2 | 22:46:37 | `/uploads/pdfs/books/class8/bangla2nd8_lecture/Class 8- বাংলা ২য় - খ বিভাগ: নির্মিতি (রচনামূলক) - ২০২৫.pdf` | HTTP 404 | Same — newer `(২)` edition present |
| 3 | 22:46:38 | `/uploads/pdfs/books/class8/bangla2nd8_lecture/Class 8- বাংলা ২য় - স্পেশাল মডেল টেস্ট - ২০২৫.pdf` | HTTP 404 | Same — newer `(২)` edition present |
| 4 | 02:05:07 | `/uploads/pdfs/bookus/class1/আদদুরুসুলআরাবিয়্যাহ/Class 1- আদদুরুসুল আরাবিয়্যাহ - পাঠ ২.pdf` | HTTP 404 (`bookus` typo) | Corrected to `/uploads/pdfs/books/…` → `200 application/pdf`, 392,996 bytes; file already existed from the canonical `/books/` row → manifest `duplicate-path` |

Manifest status totals after reconciliation: `downloaded` 4,546 · `missing-server-404` 3 · `duplicate-path` 1 = 4,550 rows.

## 5. Token & session notes

- The device token was issued to the approved test device after the app's device gate passed (Play Integrity attestation accepted). Its payload carries `deviceId`, `role: "device"`, `integrityVerified`, `exp`, `iat` and `nonce` claims.
- Token lifetime: 24 h from issue; at run start 23.7 h remained. It was recovered from the app's process memory, because the app does not persist it to disk.
- **No credentials are stored in this repository.** `tools/download_all.py` requires `--token`, `--api-key` and `--device-id` (or the `GB_TOKEN`, `GB_API_KEY`, `GB_DEVICE_ID` environment variables) for any re-download.
- PDF requests require all three headers (`x-api-key`, `x-device-id`, `x-access-token`); without them `/uploads/pdfs/*` returns `403 {"message":"Access denied"}`.
- No authentication failures occurred during the run (`AUTH FAILURES` guard never triggered).

## 6. Post-run reconciliation

1. Verified the 4,546 files on disk against the catalog (all `%PDF`, sizes match).
2. Resolved the `/bookus/` row by probing the corrected `/books/` URL (200, 392,996 bytes); recorded as `duplicate-path` because the target file was already present.
3. Confirmed the three 404 URLs with and without variant spellings (`:` removed / replaced) — all 404 on the server.
4. Rebuilt `catalog/manifest.csv` with resolved `local_file`, `bytes`, `status`; re-ran `tools/verify.py` → 0 missing, 0 size mismatches, 0 invalid headers, 0 stray files, 0 empty folders.

## 7. Password recovery and decryption

> 2026-12-30 20:31–20:50 · 1,985 encrypted PDFs (20.34 GB) decrypted in place · per-file outcomes: [`../logs/decrypt_results.jsonl`](../logs/decrypt_results.jsonl)

### 7.1 What was encrypted

- Encryption scan of all 4,546 PDFs: **1,985 encrypted** (AES-256, `/V 5 /R 6 /AESV3`) and **2,561 plain**. Encrypted total: **20.34 GB**.
- The app fetches a per-chapter password from `GET /api/chapters/{id}/password` (same three auth headers as the PDF download). The response field `pdfPassword` is a comma-separated list of decimal bytes, each XORed with `0x5A`; the app's `secure_passwords.hive` cache stores the same encoded value under the chapter id and `file_<sha256(url)>.dat`. The passwords themselves are not published here — after decryption they are no longer needed.
- Chapters with no custom password return an empty string (their PDFs are plain); chapters without a stored password fall back to a default 16-character password in the app.

### 7.2 Recovery

- Chapter ids for the library files were resolved from `catalog/raw/chapters.hive` (5,223 records → 4,551 distinct PDF paths; 4,540 matched to `library/` after normalising `:`/space variants in the source paths).
- The 24 h device token recovered from the running app (§5) was used to query `/api/chapters/{id}/password`. The endpoint is rate-limited (about 60 requests/min); a 200-response sample of chapter-password queries returned **four distinct passwords**, and testing them against the 1,985 encrypted files opened **1,985 / 1,985**:

| Password group | Files opened |
|---|---:|
| A (default) | 973 |
| B | 316 |
| C | 331 |
| D | 365 |
| **Total** | **1,985** |

### 7.3 Decryption

- Tool: **pikepdf** (qpdf). For each file: open with its password → `save(..., encryption=False)` to a sibling `.unlocked.tmp` → verify the copy opens without a password and has the same page count → atomically replace the original.
- 2 workers, **18.3 min** (1,097 s), 20.34 GB: **1,985 OK · 0 failed · 0 skipped** (`logs/decrypt_results.jsonl`).
- `catalog/manifest.csv` `bytes` was refreshed to the post-decryption on-disk sizes (4,546 files; unique-file total 64,859,834,894 bytes = **60.41 GiB**).
- Post-decryption checks: `tools/verify.py` → **PASS** (0 missing, 0 size mismatches, 0 invalid headers, 0 stray/unlisted, 0 empty folders); every one of the 4,546 PDFs opens without a password with `pikepdf.open()` and reports `is_encrypted == false` — **4,546 / 4,546 opened, 0 still encrypted, 0 failures, 114,606 pages total** (see [07 §3](07-VERIFICATION.md#3-latest-result--2026-12-30-after-decryption)).

### 7.4 Reproducibility note

`tools/download_all.py` fetches the server's original files, so a fresh rebuild brings back the 1,985 PDFs **password-protected and with their pre-decryption sizes** (recorded per file in `logs/downloads_manifest.jsonl`, mapped to library paths through `logs/organize_map.json`; the decrypt log's `before` field matches). `catalog/manifest.csv` `bytes` describes the unlocked library, so `tools/verify.py` will report size mismatches on those rows after a fresh download until the files are decrypted again.
