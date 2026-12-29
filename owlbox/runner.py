"""Async subprocess runner for streaming CLI tools inside Textual."""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Callable


class StreamRunner:
    """Manages a single running background CLI process with live output streaming."""

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self.running: bool = False

    async def run(
        self,
        argv: list[str],
        *,
        cwd: Path | None = None,
        on_line: Callable[[str], None],
        on_done: Callable[[int, float], None],
    ) -> None:
        """Execute `argv`, streaming combined stdout/stderr lines to `on_line`."""
        self.running = True
        start = time.perf_counter()
        env = os.environ.copy()
        env.setdefault("PYTHONUNBUFFERED", "1")
        env.setdefault("TERM", "xterm-256color")

        try:
            self._proc = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=str(cwd) if cwd else None,
                env=env,
            )
            assert self._proc.stdout is not None
            while True:
                line_bytes = await self._proc.stdout.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode("utf-8", errors="replace").rstrip("\r\n")
                # Handle carriage-return progress updates cleanly
                if "\r" in line:
                    line = line.split("\r")[-1]
                on_line(line)

            rc = await self._proc.wait()
        except asyncio.CancelledError:
            await self.terminate()
            rc = -15
        except Exception as exc:
            on_line(f"[ERROR] {exc}")
            rc = 1
        finally:
            self._proc = None
            self.running = False

        elapsed = time.perf_counter() - start
        on_done(rc, elapsed)

    async def terminate(self) -> None:
        """Gracefully terminate the running subprocess if active."""
        if self._proc is not None and self._proc.returncode is None:
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
