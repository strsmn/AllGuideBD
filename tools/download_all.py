#!/usr/bin/env python3
"""Guide Book BD — resumable bulk PDF downloader that writes straight into ``library/``.

Overview
--------
Reads ``catalog/pdf-catalog.json`` and downloads every PDF to its NCTB-aligned
path under ``library/`` (computed by :func:`library_map.target_relpath` — the
same function used by ``organize_library.py``). Files that already exist and
are valid PDFs are skipped, so the script is fully resumable.

Reliability guarantees
----------------------
* **Atomic writes** — each download streams into ``<dest>.part``, is validated
  (size >= 512 bytes and ``%PDF`` magic), then moved into place with
  ``os.replace``. A crash can never leave a half-written ``.pdf``.
* **Retries** — transient failures (network errors, HTTP 429/5xx, truncated
  bodies) are retried up to ``--max-attempts`` with exponential backoff; HTTP
  404 is treated as permanent and not retried.
* **Truncation detection** — when the server sends a ``Content-Length`` and no
  content encoding, the received byte count must match it.
* **Token-expiry guard** — 15 consecutive HTTP 401/403 responses trip a global
  stop flag, so an expired token does not burn through the whole catalog.
* **Thread safety** — one ``requests.Session`` per worker thread, a re-entrant
  lock around shared counters, the JSONL manifest and the log writer. Logging
  never happens while holding the lock.
* **Graceful interrupt** — Ctrl+C sets the stop flag; in-flight files finish,
  the summary is printed and the exit code is 2.

Outputs
-------
* ``<library-dir>/...pdf`` — downloaded files
* ``<log-dir>/download.log`` — human-readable run log (append)
* ``<log-dir>/downloads_manifest.jsonl`` — one JSON object per attempted file:
  ``{"t": epoch, "status": "ok|skip|fail|stop", "path": pdf_path,
  "local": library-relative path, "bytes": n, "err": message}``

Exit codes
----------
* ``0`` — every row succeeded or was already present (no failures).
* ``1`` — run completed but at least one file failed.
* ``2`` — aborted (token rejected / interrupted) or configuration error.

Credentials
-----------
Three request headers are required by the API and none is stored in this
repository:

* ``--token``      — ``x-access-token`` (24 h device token) — env ``GB_TOKEN``
* ``--api-key``    — ``x-api-key`` (public app key)       — env ``GB_API_KEY``
* ``--device-id``  — ``x-device-id`` (approved device ID) — env ``GB_DEVICE_ID``

Usage
-----
    python tools/download_all.py --token <x-access-token> --api-key <app-key> --device-id <device-id>
    python tools/download_all.py --token <x-access-token> [--workers 8] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter

# ---------------------------------------------------------------------------
# Make the sibling library_map module importable from any working directory.
# ---------------------------------------------------------------------------
TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS_DIR)
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
import library_map as lm  # noqa: E402

# ---------------------------------------------------------------------------
# Defaults and constants
# ---------------------------------------------------------------------------
DEFAULT_BASE_URL = "https://bdguidebook.tammustudio.top"
DEFAULT_CATALOG = os.path.join(ROOT, "catalog", "pdf-catalog.json")
DEFAULT_LIBRARY_DIR = os.path.join(ROOT, "library")
DEFAULT_LOG_DIR = os.path.join(ROOT, "logs")

#: Download validation thresholds.
PDF_MAGIC = b"%PDF"
MIN_PDF_BYTES = 512
CHUNK_SIZE = 256 * 1024  # 256 KiB streaming chunks

#: After this many consecutive 401/403 responses the run is stopped.
AUTH_FAILURE_THRESHOLD = 15

#: Defaults for retry/backoff/timeout behaviour.
DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_CONNECT_TIMEOUT = 20.0
DEFAULT_READ_TIMEOUT = 120.0
DEFAULT_PROGRESS_EVERY = 25
MAX_BACKOFF_SECONDS = 30.0
MAX_RETRY_AFTER_SECONDS = 60.0


# ---------------------------------------------------------------------------
# Filesystem helper
# ---------------------------------------------------------------------------

def long_path(path: str) -> str:
    """Return an absolute path with the Windows ``\\\\?\\`` prefix when needed."""
    path = os.path.abspath(path)
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        return "\\\\?\\" + path
    return path


# ---------------------------------------------------------------------------
# Configuration / result records
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Config:
    """Immutable run configuration built from CLI arguments."""

    token: str
    api_key: str
    device_id: str
    base_url: str = DEFAULT_BASE_URL
    catalog_path: str = DEFAULT_CATALOG
    library_dir: str = DEFAULT_LIBRARY_DIR
    log_dir: str = DEFAULT_LOG_DIR
    workers: int = 8
    limit: int = 0
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT
    read_timeout: float = DEFAULT_READ_TIMEOUT
    progress_every: int = DEFAULT_PROGRESS_EVERY


@dataclass(frozen=True)
class Result:
    """Outcome of one catalog row."""

    status: str          # "ok" | "skip" | "fail" | "stop"
    row: dict[str, Any]
    relpath: str         # library-relative path ("" when mapping failed)
    size: int            # bytes written (0 for skip/fail/stop)
    error: str = ""


# ---------------------------------------------------------------------------
# Thread-safe logger
# ---------------------------------------------------------------------------

class RunLogger:
    """Append-only logger writing to stdout and ``download.log``.

    Uses its own re-entrant lock so it can never deadlock with the downloader's
    state lock (the downloader never calls the logger while holding that lock).
    Log lines keep the ``[HH:MM:SS] message`` format of the original run log.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._lock = threading.RLock()
        self._handle = open(path, "a", encoding="utf-8")

    def log(self, message: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] {message}"
        with self._lock:
            print(line, flush=True)
            self._handle.write(line + "\n")
            self._handle.flush()

    def close(self) -> None:
        with self._lock:
            try:
                self._handle.close()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Downloader
# ---------------------------------------------------------------------------

class Downloader:
    """Downloads catalog rows concurrently with retries, validation and logging."""

    def __init__(self, config: Config) -> None:
        self.config = config
        os.makedirs(config.library_dir, exist_ok=True)
        os.makedirs(config.log_dir, exist_ok=True)

        self.logger = RunLogger(os.path.join(config.log_dir, "download.log"))
        self.manifest_path = os.path.join(config.log_dir, "downloads_manifest.jsonl")
        self._manifest = open(self.manifest_path, "a", encoding="utf-8")

        # Re-entrant lock protects counters, auth counter, sessions list and manifest writes.
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._stats: dict[str, int] = {"ok": 0, "skip": 0, "fail": 0, "stop": 0, "bytes": 0, "done": 0}
        self._auth_failures = 0
        self._sessions: list[requests.Session] = []
        self._thread_local = threading.local()
        self._start = time.monotonic()
        self._total = 0  # set by run(); used by the progress logger

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        """Close the manifest handle, every worker session and the logger."""
        with self._lock:
            try:
                self._manifest.close()
            except OSError:
                pass
            for session in self._sessions:
                try:
                    session.close()
                except Exception:
                    pass
            self._sessions.clear()
        self.logger.close()

    def request_stop(self) -> None:
        """Ask workers to stop after their current attempt (used by Ctrl+C)."""
        self._stop.set()

    # -- logging / stats helpers --------------------------------------------

    def log(self, message: str) -> None:
        self.logger.log(message)

    def _bump(self, key: str, amount: int = 1) -> int:
        """Increment a counter under the lock and return the new value."""
        with self._lock:
            self._stats[key] += amount
            return self._stats[key]

    def _snapshot(self) -> dict[str, int]:
        with self._lock:
            return dict(self._stats)

    # -- HTTP session per thread --------------------------------------------

    def _session(self) -> requests.Session:
        """Return this worker thread's ``requests.Session`` (created lazily)."""
        session = getattr(self._thread_local, "session", None)
        if session is None:
            session = requests.Session()
            adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4, max_retries=0)
            session.mount("https://", adapter)
            session.mount("http://", adapter)
            session.headers.update({
                "x-api-key": self.config.api_key,
                "x-device-id": self.config.device_id,
                "x-access-token": self.config.token,
                "User-Agent": "Dart/3.9 (dart:io)",
                "Accept": "application/pdf,*/*",
            })
            self._thread_local.session = session
            with self._lock:
                self._sessions.append(session)
        return session

    # -- path / URL helpers ---------------------------------------------------

    def _destination(self, row: dict[str, Any]) -> tuple[str, str]:
        """Return ``(library-relative path, absolute path)`` for a catalog row."""
        relpath = lm.target_relpath(row["pdf_path"], row.get("title", ""))
        absolute = os.path.join(self.config.library_dir, *relpath.split("/"))
        return relpath, absolute

    def _url_for(self, row: dict[str, Any]) -> str:
        """Build the fully percent-encoded request URL for a catalog row."""
        normalized = lm.normalize_pdf_path(row["pdf_path"])  # also fixes the /bookus/ typo
        # Keep URL path delimiters and common sub-delims readable; encode spaces,
        # Bengali/Arabic text and any other non-ASCII byte as UTF-8 percent escapes.
        return self.config.base_url.rstrip("/") + quote(normalized, safe="/()@!$&'*+,;=:~")

    @staticmethod
    def _valid_pdf(path: str) -> bool:
        """True if *path* exists, is at least 512 bytes and starts with ``%PDF``."""
        try:
            if os.path.getsize(path) < MIN_PDF_BYTES:
                return False
            with open(long_path(path), "rb") as handle:
                return handle.read(len(PDF_MAGIC)) == PDF_MAGIC
        except OSError:
            return False

    @staticmethod
    def _content_length(response: requests.Response) -> int | None:
        """Return the declared Content-Length, or None when absent/not comparable."""
        encoding = (response.headers.get("Content-Encoding") or "").strip().lower()
        if encoding not in ("", "identity"):
            return None  # body may be transparently decoded; length would be misleading
        raw = response.headers.get("Content-Length")
        if not raw or not raw.strip().isdigit():
            return None
        return int(raw.strip())

    def _sleep_backoff(self, attempt: int, retry_after: str | None = None) -> None:
        """Sleep before the next attempt (honours Retry-After, capped, interruptible)."""
        delay: float | None = None
        if retry_after:
            try:
                delay = min(MAX_RETRY_AFTER_SECONDS, max(0.0, float(retry_after)))
            except ValueError:
                delay = None
        if delay is None:
            delay = min(MAX_BACKOFF_SECONDS, (2 ** (attempt - 1)) + random.uniform(0.0, 1.5))
        self._stop.wait(delay)  # returns immediately if a stop was requested

    def _record_auth_failure(self, message: str) -> bool:
        """Count a 401/403; return True if the run should stop (threshold reached)."""
        with self._lock:
            self._auth_failures += 1
            if self._auth_failures >= AUTH_FAILURE_THRESHOLD and not self._stop.is_set():
                self._stop.set()
                return True
        return False

    def _reset_auth_failures(self) -> None:
        with self._lock:
            self._auth_failures = 0

    # -- progress / manifest --------------------------------------------------

    def _log_progress(self, force: bool = False) -> None:
        """Log a progress line every N completed rows (and on the final row)."""
        with self._lock:
            stats = dict(self._stats)
        done = stats["done"]
        total = self._total
        if done == 0:
            return
        if not force and done % self.config.progress_every != 0 and done != total:
            return
        elapsed = max(time.monotonic() - self._start, 1e-6)
        megabytes = stats["bytes"] / (1024 * 1024)
        rate = megabytes / elapsed
        eta_hours = (total - done) * (elapsed / done) / 3600
        self.log(
            f"progress {done}/{total} ok={stats['ok']} skip={stats['skip']} fail={stats['fail']} "
            f"downloaded={megabytes / 1024:.2f} GB rate={rate:.1f} MB/s eta={eta_hours:.1f}h"
        )

    def _write_manifest(self, result: Result) -> None:
        """Append one JSON line describing the outcome of a row (thread-safe)."""
        record = {
            "t": int(time.time()),
            "status": result.status,
            "path": result.row.get("pdf_path", ""),
            "local": result.relpath,
            "bytes": result.size,
            "err": result.error,
        }
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            self._manifest.write(line + "\n")
            self._manifest.flush()

    # -- single file ------------------------------------------------------------

    def _download_one(self, session: requests.Session, index: int, total: int, row: dict[str, Any]) -> Result:
        """Download one row with retries. Never raises for network/HTTP errors."""
        relpath, destination = self._destination(row)

        if self._stop.is_set():
            return Result("stop", row, relpath, 0, "stopped")

        # Already present and valid -> skip without touching the network.
        if self._valid_pdf(destination):
            try:
                existing_size = os.path.getsize(destination)
            except OSError:
                existing_size = 0
            with self._lock:
                self._stats["skip"] += 1
                self._stats["done"] += 1
            self._log_progress()
            return Result("skip", row, relpath, existing_size, "exists")

        os.makedirs(os.path.dirname(long_path(destination)), exist_ok=True)
        part_path = destination + ".part"
        url = self._url_for(row)
        last_error = "no attempt made"

        for attempt in range(1, self.config.max_attempts + 1):
            if self._stop.is_set():
                return Result("stop", row, relpath, 0, "stopped")
            try:
                with session.get(url, stream=True, timeout=(self.config.connect_timeout, self.config.read_timeout)) as response:
                    status = response.status_code

                    if status == 200:
                        content_type = (response.headers.get("Content-Type") or "").lower()
                        if "pdf" not in content_type and "octet-stream" not in content_type:
                            last_error = f"bad content-type {content_type!r}"
                            self._sleep_backoff(attempt)
                            continue

                        self._reset_auth_failures()
                        expected = self._content_length(response)
                        received = 0
                        with open(long_path(part_path), "wb") as handle:
                            for chunk in response.iter_content(CHUNK_SIZE):
                                if chunk:
                                    handle.write(chunk)
                                    received += len(chunk)

                        # A partial body must never be promoted to a .pdf.
                        if expected is not None and received != expected:
                            last_error = f"truncated download: got {received} of {expected} bytes"
                            self._remove_part(part_path)
                            self._sleep_backoff(attempt)
                            continue

                        if received < MIN_PDF_BYTES or not self._valid_pdf(part_path):
                            last_error = f"invalid PDF ({received} bytes)"
                            self._remove_part(part_path)
                            self._sleep_backoff(attempt)
                            continue

                        os.replace(long_path(part_path), long_path(destination))
                        with self._lock:
                            self._stats["ok"] += 1
                            self._stats["bytes"] += received
                            self._stats["done"] += 1
                        self._log_progress()
                        return Result("ok", row, relpath, received, "")

                    if status in (401, 403):
                        snippet = (response.text or "")[:120]
                        last_error = f"HTTP {status} {snippet}".strip()
                        if self._record_auth_failure(last_error):
                            # Logged outside the state lock to avoid any lock-order issue.
                            self.log("AUTH FAILURES: stopping run (token rejected). " + last_error)
                        self._sleep_backoff(attempt)
                        continue

                    if status == 404:
                        last_error = "HTTP 404"
                        break  # permanent: do not retry

                    if status == 429 or status >= 500:
                        last_error = f"HTTP {status}"
                        self._sleep_backoff(attempt, response.headers.get("Retry-After"))
                        continue

                    last_error = f"HTTP {status} {(response.text or '')[:100]}".strip()
                    break  # other 4xx: permanent

            except (requests.RequestException, OSError) as exc:
                last_error = f"{exc.__class__.__name__}: {str(exc)[:140]}"
                self._sleep_backoff(attempt)
                continue

        # All attempts exhausted (or a permanent error).
        self._remove_part(part_path)
        with self._lock:
            self._stats["fail"] += 1
            self._stats["done"] += 1
        self._log_progress()
        self.log(f"FAIL [{index}/{total}] {url} :: {last_error}")
        return Result("fail", row, relpath, 0, last_error)

    @staticmethod
    def _remove_part(path: str) -> None:
        try:
            if os.path.exists(long_path(path)):
                os.remove(long_path(path))
        except OSError:
            pass

    # -- worker wrapper ---------------------------------------------------------

    def _worker(self, index: int, total: int, row: dict[str, Any]) -> str:
        """Thread-pool task: download one row, record the manifest, never raise."""
        relpath = ""
        try:
            relpath, _ = self._destination(row)
            result = self._download_one(self._session(), index, total, row)
        except Exception as exc:  # defensive: a single bad row must not kill the run
            message = f"{exc.__class__.__name__}: {exc}"
            if not relpath:
                try:
                    relpath, _ = self._destination(row)
                except Exception:
                    relpath = ""
            with self._lock:
                self._stats["fail"] += 1
                self._stats["done"] += 1
            self._log_progress()
            self.log(f"FAIL [{index}/{total}] {row.get('pdf_path', '?')} :: {message}")
            result = Result("fail", row, relpath, 0, message)
        if result.status == "stop":
            # Rows skipped because of an auth/interrupt stop are counted separately.
            with self._lock:
                self._stats["stop"] += 1
        self._write_manifest(result)
        return result.status

    # -- run --------------------------------------------------------------------

    def run(self, rows: list[dict[str, Any]]) -> int:
        """Download all *rows*; return the process exit code (0/1/2)."""
        self._total = len(rows)
        self._start = time.monotonic()
        self.log(f"start: {self._total} PDFs, workers={self.config.workers}")

        with ThreadPoolExecutor(max_workers=self.config.workers, thread_name_prefix="gbdl") as pool:
            futures = [pool.submit(self._worker, i + 1, self._total, row) for i, row in enumerate(rows)]
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as exc:  # pragma: no cover - _worker already guards
                    self.log(f"worker crashed: {exc.__class__.__name__}: {exc}")

        stats = self._snapshot()
        elapsed_hours = max(time.monotonic() - self._start, 1e-6) / 3600
        self.log(
            f"DONE: ok={stats['ok']} skip={stats['skip']} fail={stats['fail']} "
            f"downloaded={stats['bytes'] / (1024 ** 3):.2f} GB in {elapsed_hours:.2f}h"
        )

        if self._stop.is_set():
            self.log(f"Run was stopped before completing all rows "
                     f"({stats['stop']} rows not processed; token rejected or interrupted).")
            return 2
        if stats["fail"] > 0:
            self.log("Re-run the script to retry failed items (valid files are skipped).")
            return 1
        return 0


# ---------------------------------------------------------------------------
# Catalog loading & CLI
# ---------------------------------------------------------------------------

def load_rows(catalog_path: str, limit: int = 0) -> list[dict[str, Any]]:
    """Load the catalog JSON list, optionally limited to the first *limit* rows."""
    if not os.path.isfile(catalog_path):
        raise FileNotFoundError(f"catalog not found: {catalog_path}")
    with open(catalog_path, "r", encoding="utf-8") as handle:
        rows = json.load(handle)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"catalog is not a non-empty JSON list: {catalog_path}")
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get("pdf_path"), str):
            raise ValueError(f"catalog row {index} has no string pdf_path")
    return rows[:limit] if limit > 0 else rows


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download every Guide Book BD catalog PDF into library/ (resumable).",
        epilog="Exit codes: 0 = success, 1 = some files failed, 2 = aborted (auth/interrupt) or setup error.",
    )
    parser.add_argument("--token", default=os.environ.get("GB_TOKEN", ""),
                        help="x-access-token issued to the approved device (24 h lifetime); env GB_TOKEN")
    parser.add_argument("--api-key", default=os.environ.get("GB_API_KEY", ""),
                        help="x-api-key value required by the API; env GB_API_KEY")
    parser.add_argument("--device-id", default=os.environ.get("GB_DEVICE_ID", ""),
                        help="x-device-id of the approved device; env GB_DEVICE_ID")
    parser.add_argument("--workers", type=int, default=8, help="concurrent download threads (1–64, default 8)")
    parser.add_argument("--limit", type=int, default=0, help="only process the first N catalog rows (0 = all)")
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS, help="attempts per file (default 5)")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default {DEFAULT_BASE_URL})")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG, help="catalog JSON (default ../catalog/pdf-catalog.json)")
    parser.add_argument("--library-dir", default=DEFAULT_LIBRARY_DIR, help="target library (default ../library)")
    parser.add_argument("--log-dir", default=DEFAULT_LOG_DIR, help="log directory (default ../logs)")
    parser.add_argument("--progress-every", type=int, default=DEFAULT_PROGRESS_EVERY, help="progress log interval (default 25)")
    parser.add_argument("--connect-timeout", type=float, default=DEFAULT_CONNECT_TIMEOUT, help="connect timeout seconds")
    parser.add_argument("--read-timeout", type=float, default=DEFAULT_READ_TIMEOUT, help="read timeout seconds")
    return parser.parse_args(argv)


def validate_args(args: argparse.Namespace) -> str | None:
    """Return an error message for invalid CLI values, else None."""
    if not args.token or not args.token.strip():
        return "--token must not be empty (or set GB_TOKEN)"
    if not args.api_key or not args.api_key.strip():
        return "--api-key must not be empty (or set GB_API_KEY)"
    if not args.device_id or not args.device_id.strip():
        return "--device-id must not be empty (or set GB_DEVICE_ID)"
    if not (1 <= args.workers <= 64):
        return "--workers must be between 1 and 64"
    if args.limit < 0:
        return "--limit must be >= 0"
    if args.max_attempts < 1:
        return "--max-attempts must be >= 1"
    if args.progress_every < 1:
        return "--progress-every must be >= 1"
    if args.connect_timeout <= 0 or args.read_timeout <= 0:
        return "timeouts must be > 0"
    return None


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    error = validate_args(args)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    try:
        rows = load_rows(args.catalog, args.limit)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    config = Config(
        token=args.token.strip(),
        api_key=args.api_key.strip(),
        device_id=args.device_id.strip(),
        base_url=args.base_url,
        catalog_path=os.path.abspath(args.catalog),
        library_dir=os.path.abspath(args.library_dir),
        log_dir=os.path.abspath(args.log_dir),
        workers=args.workers,
        limit=args.limit,
        max_attempts=args.max_attempts,
        connect_timeout=args.connect_timeout,
        read_timeout=args.read_timeout,
        progress_every=args.progress_every,
    )

    downloader = Downloader(config)

    # Ctrl+C: ask workers to stop after the current file instead of dying hard.
    def _handle_interrupt(_signum: int, _frame: Any) -> None:
        downloader.log("interrupt received — stopping after current files…")
        downloader.request_stop()

    try:
        signal.signal(signal.SIGINT, _handle_interrupt)
    except (ValueError, OSError):  # not in main thread / unsupported platform
        pass

    try:
        return downloader.run(rows)
    finally:
        downloader.close()


if __name__ == "__main__":
    sys.exit(main())
