#!/usr/bin/env python3
"""Migrate a raw server mirror (``pdfs/books/...``) into the NCTB-aligned library tree.

Context
-------
The first downloader wrote every PDF into a mirror of the app's server layout::

    pdfs/books/<server-folder>/<original-file-name>.pdf

This script moves and renames those files into ``library/`` using the canonical
mapping in :mod:`library_map` (the same function the downloader uses), records
the complete old -> new mapping in ``logs/organize_map.json`` and finally
removes the emptied source tree.

Safety model
------------
* **Plan first, move second.** ``--dry-run`` builds the complete plan and prints
  diagnostics without touching anything.
* **Strict by default.** Unknown files, unmapped folders and target conflicts
  abort ``--execute`` *before* a single file is moved. ``--allow-unmatched``
  permits files missing from the catalog (mapped with an empty title).
* **Collision handling.** If two source files clean to the same target name,
  the second gets `` (2)``, the third `` (3)``, … (case-insensitive, matching
  Windows semantics).
* **Atomic provenance file.** The old -> new map is written via temp file +
  ``os.replace`` *before* moving, so the mapping is never lost.
* **Non-destructive cleanup.** Only empty directories are removed; any
  unexpected file keeps its directory alive and is reported.

Inputs / outputs
----------------
* Input : ``pdfs/books/`` (raw mirror) + ``catalog/pdf-catalog.json`` (titles/paths)
* Output: ``library/<mapped path>``, ``logs/organize_map.json``

Exit codes
----------
* ``0`` — success (dry-run planned cleanly, or execute moved everything).
* ``1`` — one or more moves failed during ``--execute``.
* ``2`` — setup/planning error (missing input, unmatched files, conflicts).

Usage
-----
    python tools/organize_library.py --dry-run
    python tools/organize_library.py --execute
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Import the canonical mapping from the sibling module (works from any CWD).
# ---------------------------------------------------------------------------
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS_DIR)
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
import library_map as lm  # noqa: E402

# ---------------------------------------------------------------------------
# Default paths
# ---------------------------------------------------------------------------
DEFAULT_SOURCE_DIR = os.path.join(ROOT, "pdfs", "books")
DEFAULT_LIBRARY_DIR = os.path.join(ROOT, "library")
DEFAULT_CATALOG = os.path.join(ROOT, "catalog", "pdf-catalog.json")
DEFAULT_MAP_OUT = os.path.join(ROOT, "logs", "organize_map.json")


# ---------------------------------------------------------------------------
# Small filesystem helpers
# ---------------------------------------------------------------------------

def long_path(path: str) -> str:
    """Return an absolute path with the Windows long-path prefix when needed."""
    path = os.path.abspath(path)
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        return "\\\\?\\" + path
    return path


def write_json_atomic(path: str, payload: Any) -> None:
    """Write JSON via a temp file in the same directory and ``os.replace``."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".organize-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=0)
            handle.write("\n")
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PlanItem:
    """One planned move: an existing source file and its library destination."""

    source: str        # absolute source path (in the raw mirror)
    old_local: str     # path relative to pdfs/ (e.g. "books/class9/.../file.pdf")
    target_rel: str    # path relative to library/ (forward slashes)
    pdf_path: str      # catalog pdf_path (provenance)
    title: str         # catalog chapter title (used for generic numbered files)
    size: int          # source file size in bytes


@dataclass
class PlanDiagnostics:
    """Non-fatal findings collected while building the plan."""

    ignored_non_pdf: list[str] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
    collisions: int = 0
    missing_titles: int = 0


# ---------------------------------------------------------------------------
# Catalog loading
# ---------------------------------------------------------------------------

def load_catalog(catalog_path: str) -> list[dict[str, Any]]:
    """Load and validate ``pdf-catalog.json`` (a list of dicts with pdf_path)."""
    if not os.path.isfile(catalog_path):
        raise FileNotFoundError(f"catalog not found: {catalog_path}")
    with open(catalog_path, "r", encoding="utf-8") as handle:
        rows = json.load(handle)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"catalog is not a non-empty JSON list: {catalog_path}")
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get("pdf_path"), str):
            raise ValueError(f"catalog row {index} has no string pdf_path")
    return rows


def build_legacy_index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map legacy mirror path (relative to ``pdfs/``) -> catalog row.

    ``library_map.legacy_mirror_relpath`` reproduces the exact sanitisation the
    original downloader applied, so on-disk mirror paths match this index. Two
    catalog rows mapping to the same mirror path would be ambiguous and raise.
    """
    index: dict[str, dict[str, Any]] = {}
    for row in rows:
        legacy = lm.legacy_mirror_relpath(row["pdf_path"])
        previous = index.get(legacy)
        if previous is not None and previous["pdf_path"] != row["pdf_path"]:
            raise ValueError(
                f"ambiguous legacy path {legacy!r}: {previous['pdf_path']!r} vs {row['pdf_path']!r}"
            )
        index[legacy] = row
    return index


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

def build_plan(
    source_dir: str,
    catalog_path: str,
    allow_unmatched: bool = False,
) -> tuple[list[PlanItem], PlanDiagnostics]:
    """Walk *source_dir* and compute the complete move plan.

    Only ``.pdf`` files are planned; other files (``.part`` leftovers, notes)
    are collected in ``diagnostics.ignored_non_pdf`` and left untouched.
    """
    rows = load_catalog(catalog_path)
    legacy_index = build_legacy_index(rows)

    plan: list[PlanItem] = []
    diagnostics = PlanDiagnostics()
    used_targets: dict[str, str] = {}  # lower-cased target -> old_local

    # Deterministic order: sorted directory names, sorted file names.
    for dirpath, dirnames, filenames in os.walk(source_dir):
        dirnames.sort()
        for filename in sorted(filenames):
            source = os.path.join(dirpath, filename)
            relative = os.path.relpath(source, source_dir).replace("\\", "/")

            if not filename.lower().endswith(".pdf"):
                diagnostics.ignored_non_pdf.append(relative)
                continue

            old_local = "books/" + relative
            row = legacy_index.get(old_local)
            if row is None:
                diagnostics.unmatched.append(old_local)
                if not allow_unmatched:
                    continue
                # Fallback: treat the relative path as a server path with no title.
                pdf_path = lm.BOOKS_PREFIX + relative
                title = ""
            else:
                pdf_path = row["pdf_path"]
                title = row.get("title") or ""
                if not title:
                    diagnostics.missing_titles += 1

            try:
                target_rel = lm.target_relpath(pdf_path, title)
            except (KeyError, ValueError) as exc:
                diagnostics.errors.append((old_local, str(exc)))
                continue

            # Resolve case-insensitive name collisions with " (2)", " (3)", ...
            base, ext = os.path.splitext(target_rel)
            candidate = target_rel
            suffix = 1
            while candidate.lower() in used_targets:
                suffix += 1
                candidate = f"{base} ({suffix}){ext}"
            if suffix > 1:
                diagnostics.collisions += 1
            used_targets[candidate.lower()] = old_local

            try:
                size = os.path.getsize(source)
            except OSError:
                size = -1

            plan.append(PlanItem(source=source, old_local=old_local, target_rel=candidate,
                                 pdf_path=pdf_path, title=title, size=size))

    return plan, diagnostics


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def print_summary(plan: list[PlanItem], diagnostics: PlanDiagnostics, max_samples: int = 8) -> None:
    """Print the human-readable plan summary (identical for dry-run and execute)."""
    directories = collections.Counter(os.path.dirname(item.target_rel) for item in plan)
    max_length = max((len(item.target_rel) for item in plan), default=0)
    top_level = sorted({item.target_rel.split("/", 1)[0] for item in plan})

    print(f"files: {len(plan)}  target dirs: {len(directories)}  collisions resolved: {diagnostics.collisions}")
    print(f"longest target relpath: {max_length} chars")
    print(f"top-level: {top_level}")
    print(f"ignored non-PDF files: {len(diagnostics.ignored_non_pdf)}  "
          f"unmatched files: {len(diagnostics.unmatched)}  "
          f"mapping errors: {len(diagnostics.errors)}  "
          f"rows without title: {diagnostics.missing_titles}")
    if plan:
        print("sample targets:")
        for item in plan[:max_samples]:
            print("  ", item.target_rel)
    for relative in diagnostics.ignored_non_pdf[:5]:
        print("  ignored non-PDF:", relative)
    for relative in diagnostics.unmatched[:5]:
        print("  unmatched:", relative)
    for old_local, error in diagnostics.errors[:5]:
        print(f"  error: {old_local} :: {error}")


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def remove_empty_tree(root: str) -> bool:
    """Remove *root* and all empty directories below it, bottom-up.

    Returns True if *root* itself was removed. Non-empty directories are kept
    intact (so unexpected files are never deleted).
    """
    if not os.path.isdir(root):
        return False
    for dirpath, _dirnames, _filenames in os.walk(root, topdown=False):
        try:
            os.rmdir(dirpath)  # only succeeds when the directory is empty
        except OSError:
            pass
    return not os.path.exists(root)


def execute_plan(
    plan: list[PlanItem],
    library_dir: str,
    source_root: str,
    map_out: str,
) -> tuple[int, list[tuple[str, str]], bool]:
    """Move every planned file and write the provenance map.

    Returns ``(moved_count, failures, aborted)``:
      * ``aborted`` is True when a pre-flight check failed (nothing was moved);
      * otherwise ``failures`` lists ``(old_local, error)`` for individual moves
        that failed while the rest completed.
    Preconditions (all validated before the first move):
      * no destination already exists,
      * the provenance map is written atomically.
    """
    # ---- Pre-flight: refuse to overwrite anything ---------------------------
    conflicts: list[str] = []
    for item in plan:
        destination = os.path.join(library_dir, *item.target_rel.split("/"))
        if os.path.exists(long_path(destination)):
            conflicts.append(item.target_rel)
    if conflicts:
        print(f"error: {len(conflicts)} target file(s) already exist; nothing moved. First: {conflicts[0]}",
              file=sys.stderr)
        return 0, [(conflict, "target exists") for conflict in conflicts], True

    os.makedirs(library_dir, exist_ok=True)

    # ---- Persist provenance BEFORE moving (atomic) ---------------------------
    mapping = {item.old_local: item.target_rel for item in plan}
    write_json_atomic(map_out, mapping)

    # ---- Move ----------------------------------------------------------------
    moved = 0
    failures: list[tuple[str, str]] = []
    for item in plan:
        destination = os.path.join(library_dir, *item.target_rel.split("/"))
        try:
            os.makedirs(os.path.dirname(long_path(destination)), exist_ok=True)
            os.rename(long_path(item.source), long_path(destination))
            moved += 1
        except OSError as exc:
            failures.append((item.old_local, f"{exc.__class__.__name__}: {exc}"))

    # ---- Clean up empty source directories ------------------------------------
    source_removed = remove_empty_tree(source_root)
    print(f"moved {moved} files; failures: {len(failures)}; mapping: {map_out}; "
          f"source tree removed: {source_removed}")
    for old_local, error in failures[:10]:
        print(f"  FAILED: {old_local} :: {error}")
    return moved, failures, False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Migrate pdfs/books/... into the NCTB-aligned library/ tree.",
        epilog="Exit codes: 0 = success, 1 = move failures, 2 = setup/planning error.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="build and print the plan without moving anything")
    mode.add_argument("--execute", action="store_true", help="perform the moves after validation")
    parser.add_argument("--source-dir", default=DEFAULT_SOURCE_DIR, help="raw mirror directory (default: ../pdfs/books)")
    parser.add_argument("--library-dir", default=DEFAULT_LIBRARY_DIR, help="target library (default: ../library)")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG, help="catalog JSON (default: ../catalog/pdf-catalog.json)")
    parser.add_argument("--map-out", default=DEFAULT_MAP_OUT, help="old->new map output (default: ../logs/organize_map.json)")
    parser.add_argument("--allow-unmatched", action="store_true",
                        help="map files that are not in the catalog instead of aborting")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    source_dir = os.path.abspath(args.source_dir)
    if not os.path.isdir(source_dir):
        print(f"error: source directory not found: {source_dir}", file=sys.stderr)
        return 2

    try:
        plan, diagnostics = build_plan(source_dir, args.catalog, allow_unmatched=args.allow_unmatched)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print_summary(plan, diagnostics)

    # Strict mode: any unmatched file or mapping error blocks execution.
    blocking = bool(diagnostics.unmatched and not args.allow_unmatched) or bool(diagnostics.errors)
    if blocking:
        print("error: plan has unmatched files or mapping errors; nothing moved. "
              "Fix the mirror or pass --allow-unmatched.", file=sys.stderr)
        return 2
    if args.dry_run:
        return 0

    # ``source_root`` is the parent of ``books`` (i.e. ``pdfs/``) so the emptied
    # ``books`` directory and the ``pdfs`` directory itself are cleaned up.
    source_root = os.path.dirname(source_dir)
    moved, failures, aborted = execute_plan(plan, os.path.abspath(args.library_dir), source_root, args.map_out)
    if aborted:
        return 2
    if failures:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
