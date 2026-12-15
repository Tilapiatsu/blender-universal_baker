from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from datetime import datetime
from pathlib import Path

from ..event import LogEvent
from ..severity import Severity
from .base import BaseSink


class FileSink(BaseSink):
    """File logging that must never get in the way of the addon.

    Every filesystem problem (locked file, read-only folder, full disk, another Blender instance
    holding the log) degrades gracefully: keep appending, use a per-process file, or stop file
    logging. Nothing here raises into the caller.
    """

    DEFAULT_MAX_BYTES = 5 * 512 * 512
    ROTATION_RETRY_SECONDS = 60.0
    MAX_CONSECUTIVE_FAILURES = 3

    def __init__(
        self,
        directory: str | Path | None = None,
        filename: str = "addon.log",
        level: Severity = Severity.INFO,
        max_files: int = 10,
        max_bytes: int | None = DEFAULT_MAX_BYTES,
        flush: bool = True,
    ):
        super().__init__(level)

        if max_files < 1:
            raise ValueError("max_files must be at least 1")

        if max_bytes is not None and max_bytes < 1:
            raise ValueError("max_bytes must be positive or None")

        self.directory = Path(directory) if directory is not None else Path(tempfile.gettempdir()) / "blender_addons"
        self.filename = filename
        self.max_files = max_files
        self.max_bytes = max_bytes
        self.flush = flush

        self._primary_path = self.directory / filename
        self.path = self._primary_path
        self._file = None
        self._current_size = 0
        self._disabled = False
        self._failures = 0
        self._warned = False
        self._rotation_retry_at = 0.0

        self._start()  # never raises

    # ------------------------------------------------------------------ diagnostics

    def _warn(self, message: str) -> None:
        """Report once on the real stderr. Never use the logger itself here (recursion)."""
        if self._warned:
            return
        self._warned = True
        try:
            stream = sys.__stderr__
            if stream is not None:
                print(f"[UniversalBaker] log: {message}", file=stream)
        except Exception:
            pass

    # ------------------------------------------------------------------ opening

    def _start(self) -> None:
        """Open the primary log, or the first fallback that works. Disable file logging if none does."""
        pid_name = f"{self._primary_path.stem}.pid{os.getpid()}{self._primary_path.suffix}"
        candidates = (
            self._primary_path,
            self._primary_path.with_name(pid_name),
            Path(tempfile.gettempdir()) / pid_name,
        )

        for candidate in candidates:
            try:
                candidate.parent.mkdir(parents=True, exist_ok=True)
                self.path = candidate
                self.directory = candidate.parent
                self._prune_archives()
                self._open()
                if candidate != self._primary_path:
                    self._warn(f"{self._primary_path.name} is not writable, logging to {candidate}")
                return
            except OSError as exc:
                self._warn(f"cannot use {candidate}: {exc}")
                self._file = None

        self._disabled = True

    def _open(self) -> None:
        self._file = self.path.open("ab")
        try:
            self._current_size = self.path.stat().st_size
        except OSError:
            self._current_size = 0

    def _close_file(self) -> None:
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            handle.flush()
        except Exception:
            pass
        try:
            handle.close()
        except Exception:
            pass

    def close(self) -> None:
        self._close_file()

    def flush_file(self) -> None:
        try:
            if self._file is not None:
                self._file.flush()
        except Exception:
            pass

    # ------------------------------------------------------------------ rotation

    def _archive_path(self, index: int) -> Path:
        return self.path.with_name(f"{self.path.stem}_{index:02d}{self.path.suffix}")

    def _prune_archives(self) -> None:
        pattern = re.compile(rf"^{re.escape(self.path.stem)}_(\d+){re.escape(self.path.suffix)}$")

        try:
            candidates = list(self.directory.iterdir())
        except OSError:
            return

        for candidate in candidates:
            match = pattern.match(candidate.name)
            if match and int(match.group(1)) >= self.max_files:
                try:
                    candidate.unlink()
                except OSError:
                    pass  # best effort

    def _rotate_by_copy(self) -> None:
        """Fallback when the file cannot be renamed (another handle keeps it open on Windows)."""
        shutil.copyfile(self.path, self._archive_path(1))
        with self.path.open("r+b") as handle:
            handle.truncate(0)

    def _rotate(self) -> None:
        """Best effort. Never raises, and always leaves the sink either writable or disabled."""
        self._close_file()

        try:
            self._prune_archives()

            if self.max_files == 1:
                self.path.unlink(missing_ok=True)
            else:
                for index in range(self.max_files - 1, 1, -1):
                    source = self._archive_path(index - 1)
                    if source.exists():
                        os.replace(source, self._archive_path(index))

                if self.path.exists():
                    try:
                        os.replace(self.path, self._archive_path(1))
                    except OSError:
                        self._rotate_by_copy()
        except OSError as exc:
            self._rotation_retry_at = time.monotonic() + self.ROTATION_RETRY_SECONDS
            self._warn(f"rotation skipped ({exc}); appending to {self.path.name}")

        try:
            self._open()
        except OSError:
            self._file = None

    # ------------------------------------------------------------------ writing

    def format_event(self, event: LogEvent) -> str:
        timestamp = datetime.fromtimestamp(event.timestamp).astimezone().strftime("%Y-%m-%d %H:%M:%S")

        parts = [timestamp, f"[{event.severity.name}]"]

        if event.addon:
            parts.append(f"[{event.addon}]")

        if event.category:
            parts.append(f"[{event.category}]")

        if event.scope:
            parts.append(f"[{' > '.join(map(str, event.scope))}]")

        line = " ".join(parts) + f" {event.message}"

        if event.traceback_text:
            line += "\n" + event.traceback_text
        elif event.exception is not None:
            line += "\n" + "".join(
                traceback.format_exception(
                    type(event.exception),
                    event.exception,
                    event.exception.__traceback__,
                )
            )

        return line

    def write(self, event: LogEvent) -> None:
        if self._disabled:
            return

        try:
            if self._file is None:
                self._open()

            payload = (self.format_event(event) + "\n").encode("utf-8", errors="replace")

            if (
                self.max_bytes is not None
                and self._current_size > 0
                and self._current_size + len(payload) > self.max_bytes
                and time.monotonic() >= self._rotation_retry_at
            ):
                self._rotate()
                if self._file is None:
                    self._start()
                    if self._disabled:
                        return

            self._file.write(payload)
            self._current_size += len(payload)

            if self.flush:
                self._file.flush()

            self._failures = 0

        except Exception as exc:
            self._close_file()  # reopened on the next write
            self._failures += 1
            if self._failures >= self.MAX_CONSECUTIVE_FAILURES:
                self._disabled = True
                self._warn(f"file logging disabled after repeated failures ({exc})")
