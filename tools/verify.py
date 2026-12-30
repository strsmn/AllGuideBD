#!/usr/bin/env python3
"""Verify the Guide Book BD library against ``catalog/manifest.csv``.

What this script proves
-----------------------
For every row in the manifest it checks the *resolved* library file, and it
walks the whole library tree to find anything that is not accounted for:

======================================  =====================================================
Check                                   Pass condition
======================================  =====================================================
``missing_files``                       every ``downloaded`` / ``duplicate-path`` row has a file
``size_mismatches``                     on-disk byte size equals the manifest ``bytes`` column
``invalid_headers``                     every PDF starts with the ``%PDF`` magic bytes
``part_files``                          no leftover ``*.part`` downloads
``non_pdf_files``                       no stray non-PDF files in ``library/``
``unlisted_files``                      every PDF on disk is referenced by the manifest
``empty_dirs``                          no empty directories under ``library/``
======================================  =====================================================

Output
------
A JSON summary on stdout (schema kept stable for the documentation and CI) plus
up to ``--max-errors`` example paths per failing category. Use ``--json-out`` to
write the same summary to a file atomically.

Exit codes
----------
* ``0`` — all checks passed.
* ``1`` — verification failed (at least one counter is non-zero).
* ``2`` — usage or setup error (missing manifest/library, bad manifest schema).

Usage
-----
    python tools/verify.py                      # full check incl. %PDF header read
    python tools/verify.py --no-headers         # fast path/size check only
    python tools/verify.py --json-out logs/verification.json
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import sys
import tempfile
from typing import Any

# ---------------------------------------------------------------------------
# Paths (all resolved relative to the repository root, never to the CWD)
# ---------------------------------------------------------------------------
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS_DIR)
DEFAULT_LIBRARY = os.path.join(ROOT, "library")
DEFAULT_MANIFEST = os.path.join(ROOT, "catalog", "manifest.csv")

#: Manifest statuses whose rows must point to an existing file.
PRESENT_STATUSES = frozenset({"downloaded", "duplicate-path"})

#: Required manifest columns — fail fast with a clear message if missing.
REQUIRED_COLUMNS = ("status", "local_file", "bytes", "stage")

#: How many example paths to print per failing category.
DEFAULT_MAX_ERRORS = 10

#: Magic bytes at the start of every valid PDF.
PDF_MAGIC = b"%PDF"


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------

def long_path(path: str) -> str:
    """Return an absolute path usable with Windows' long-path API.

    ``os.path.abspath`` alone breaks on paths longer than 260 characters unless
    they are prefixed with ``\\\\?\\``. On POSIX the path is returned unchanged.
    """
    path = os.path.abspath(path)
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        return "\\\\?\\" + path
    return path


def _norm(path: str) -> str:
    """Normalise a path for case-insensitive set membership on Windows.

    ``os.path.normcase`` lowercases on Windows and is a no-op on POSIX, which is
    exactly the comparison semantics of the host filesystem.
    """
    return os.path.normcase(os.path.abspath(path))


def _is_within(path: str, directory: str) -> bool:
    """True if *path* is *directory* itself or lives underneath it.

    Guards against a malformed manifest row such as ``../../secret.pdf``.
    Uses ``commonpath`` (not ``startswith``) so ``library2`` does not match
    ``library``.
    """
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(directory)]) == os.path.abspath(directory)
    except ValueError:  # different drives on Windows
        return False


# ---------------------------------------------------------------------------
# Manifest loading
# ---------------------------------------------------------------------------

def load_manifest(path: str) -> list[dict[str, str]]:
    """Read ``manifest.csv`` (UTF-8 with optional BOM) and validate its columns.

    Raises ``FileNotFoundError`` / ``ValueError`` so ``main`` can exit with code 2.
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(f"manifest not found: {path}")

    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"manifest is empty: {path}")
        missing = [column for column in REQUIRED_COLUMNS if column not in reader.fieldnames]
        if missing:
            raise ValueError(f"manifest is missing required columns {missing}: {path}")
        return list(reader)


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def verify(library_dir: str, manifest_path: str, check_headers: bool = True) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """Run all checks and return ``(summary, details)``.

    ``summary`` is the stable JSON schema; ``details`` maps a category name to
    the list of offending paths (relative to ``library/`` where applicable).
    """
    rows = load_manifest(manifest_path)

    status: collections.Counter[str] = collections.Counter()
    stages: collections.Counter[str] = collections.Counter()

    missing: list[str] = []
    size_bad: list[str] = []
    header_bad: list[str] = []

    # A file may be referenced by more than one manifest row (the known
    # ``duplicate-path`` row shares its file with the canonical row). Every
    # physical file must be measured, checked and counted exactly once.
    checked_files: set[str] = set()
    listed_files: set[str] = set()  # normalised absolute paths referenced by the manifest
    total_bytes = 0

    for row in rows:
        row_status = (row.get("status") or "").strip()
        status[row_status] += 1

        if row_status not in PRESENT_STATUSES:
            # ``missing-server-404`` rows intentionally have no local_file.
            continue

        local_file = (row.get("local_file") or "").strip().replace("\\", "/")
        if not local_file:
            missing.append("<empty local_file>")
            continue

        absolute = os.path.abspath(os.path.join(library_dir, *local_file.split("/")))

        # Security/integrity: the resolved path must stay inside library/.
        if not _is_within(absolute, library_dir):
            missing.append(f"{local_file} (outside library/)")
            continue

        listed_files.add(_norm(absolute))

        # Already measured via another row (duplicate-path) -> do not double count.
        # The key is the normalised absolute path, so even two spellings that
        # resolve to the same Windows file are measured only once.
        file_key = _norm(absolute)
        if file_key in checked_files:
            continue
        checked_files.add(file_key)

        if not os.path.isfile(absolute):
            missing.append(local_file)
            continue

        try:
            size = os.path.getsize(absolute)
        except OSError as exc:  # unreadable file
            missing.append(f"{local_file} ({exc.__class__.__name__})")
            continue

        total_bytes += size
        stages[(row.get("stage") or "").strip()] += 1

        try:
            expected_size = int(str(row.get("bytes") or "").strip())
        except ValueError:
            expected_size = -1  # invalid/empty bytes column always mismatches
        if size != expected_size:
            size_bad.append(local_file)

        if check_headers:
            try:
                with open(long_path(absolute), "rb") as handle:
                    if handle.read(len(PDF_MAGIC)) != PDF_MAGIC:
                        header_bad.append(local_file)
            except OSError:
                header_bad.append(local_file)

    # -----------------------------------------------------------------------
    # Walk the library tree and compare it with what the manifest lists.
    # -----------------------------------------------------------------------
    # norm-case absolute path -> original-case library-relative path
    on_disk_pdfs: dict[str, str] = {}
    part_files: list[str] = []
    stray_files: list[str] = []

    for dirpath, _dirnames, filenames in os.walk(library_dir):
        for filename in filenames:
            absolute = os.path.join(dirpath, filename)
            relative = os.path.relpath(absolute, library_dir).replace("\\", "/")
            lower = filename.lower()
            if lower.endswith(".pdf"):
                on_disk_pdfs[_norm(absolute)] = relative
            elif lower.endswith(".part"):
                part_files.append(relative)
            else:
                stray_files.append(relative)

    unlisted = sorted(on_disk_pdfs[key] for key in (set(on_disk_pdfs) - listed_files))

    # An empty directory is a leaf directory containing neither files nor
    # subdirectories. Walking top-down and checking ``not dirnames and not filenames``
    # catches every empty leaf; the library root itself is never reported.
    empty_dirs: list[str] = []
    library_abs = os.path.abspath(library_dir)
    for dirpath, dirnames, filenames in os.walk(library_dir):
        if os.path.abspath(dirpath) == library_abs:
            continue
        if not dirnames and not filenames:
            empty_dirs.append(os.path.relpath(dirpath, library_dir).replace("\\", "/"))
    empty_dirs.sort()

    summary: dict[str, Any] = {
        "catalog_rows": len(rows),
        "status": dict(status),
        "pdf_files_on_disk": len(on_disk_pdfs),
        "total_gb": round(total_bytes / (1024 ** 3), 2),
        "by_stage": dict(sorted(stages.items())),
        "missing_files": len(missing),
        "size_mismatches": len(size_bad),
        "invalid_headers": len(header_bad),
        "part_files": len(part_files),
        "non_pdf_files": len(stray_files),
        "unlisted_files": len(unlisted),
        "empty_dirs": len(empty_dirs),
    }
    details = {
        "missing": missing,
        "size_bad": size_bad,
        "header_bad": header_bad,
        "part": part_files,
        "stray": stray_files,
        "unlisted": unlisted,
        "empty_dirs": empty_dirs,
    }
    return summary, details


def is_clean(summary: dict[str, Any]) -> bool:
    """True when every failure counter in *summary* is zero."""
    failure_keys = (
        "missing_files", "size_mismatches", "invalid_headers",
        "part_files", "non_pdf_files", "unlisted_files", "empty_dirs",
    )
    return all(summary.get(key, 0) == 0 for key in failure_keys)


def write_json_atomic(path: str, payload: dict[str, Any]) -> None:
    """Write *payload* as UTF-8 JSON via a temp file + ``os.replace``.

    Avoids a half-written report if the process is interrupted.
    """
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".verify-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify the library against catalog/manifest.csv.",
        epilog="Exit codes: 0 = pass, 1 = verification failure, 2 = setup error.",
    )
    parser.add_argument("--no-headers", action="store_true", help="skip the %%PDF magic-byte read (faster)")
    parser.add_argument("--library-dir", default=DEFAULT_LIBRARY, help="library directory (default: ../library)")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST, help="manifest CSV (default: ../catalog/manifest.csv)")
    parser.add_argument("--json-out", default="", help="also write the JSON summary to this path (atomic)")
    parser.add_argument("--max-errors", type=int, default=DEFAULT_MAX_ERRORS,
                        help="how many example paths to print per failing category (default: 10)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if not os.path.isdir(args.library_dir):
        print(f"error: library directory not found: {args.library_dir}", file=sys.stderr)
        return 2

    try:
        summary, details = verify(args.library_dir, args.manifest, check_headers=not args.no_headers)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(summary, indent=2, ensure_ascii=False))

    limit = max(0, args.max_errors)
    for name, items in details.items():
        if items:
            shown = items[:limit]
            print(f"{name}: {shown}" + (f" … (+{len(items) - len(shown)} more)" if len(items) > len(shown) else ""))

    if args.json_out:
        try:
            write_json_atomic(args.json_out, summary)
        except OSError as exc:
            print(f"error: could not write {args.json_out}: {exc}", file=sys.stderr)
            return 2

    return 0 if is_clean(summary) else 1


if __name__ == "__main__":
    sys.exit(main())
