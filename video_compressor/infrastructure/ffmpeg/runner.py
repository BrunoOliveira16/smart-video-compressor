"""Execução de processos FFmpeg com leitura em tempo real de telemetria e cancelamento limpo."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from typing import Callable

from video_compressor.domain.constants import WINDOWS_BELOW_NORMAL_PRIORITY
from video_compressor.domain.models import LiveMetrics


class ProcessRegistry:
    """Rastreia processos FFmpeg ativos para encerramento limpo em caso de Ctrl+C."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._procs: set[subprocess.Popen[str]] = set()
        self.cancelled = threading.Event()

    def register(self, proc: subprocess.Popen[str]) -> None:
        with self._lock:
            self._procs.add(proc)

    def unregister(self, proc: subprocess.Popen[str]) -> None:
        with self._lock:
            self._procs.discard(proc)

    def terminate_all(self) -> None:
        self.cancelled.set()
        with self._lock:
            procs = list(self._procs)
        for proc in procs:
            try:
                proc.terminate()
            except Exception:
                pass


def run_ffmpeg_command(
    cmd: list[str],
    duration_seconds: float,
    label: str,
    cwd: str,
    registry: ProcessRegistry,
    low_priority: bool,
    on_metrics: Callable[[LiveMetrics], None] | None = None,
) -> None:
    """Executa um comando FFmpeg lendo `-progress pipe:1` sem risco de deadlock em stderr."""
    if registry.cancelled.is_set():
        raise KeyboardInterrupt

    popen_kwargs: dict[str, object] = {
        "cwd": cwd,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    if os.name == "nt" and low_priority:
        popen_kwargs["creationflags"] = WINDOWS_BELOW_NORMAL_PRIORITY

    process: subprocess.Popen[str] = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[arg-type]
    registry.register(process)

    stderr_lines: list[str] = []

    def _drain_stderr() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            stderr_lines.append(line)

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    metrics = LiveMetrics()
    last_emit = 0.0

    try:
        assert process.stdout is not None
        for raw_line in process.stdout:
            if registry.cancelled.is_set():
                break
            line = raw_line.strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip()

            if key == "speed" and value and value != "N/A":
                metrics.speed = value
            elif key == "fps" and value and value != "N/A":
                metrics.fps = value
            elif key == "bitrate" and value and value != "N/A":
                metrics.bitrate = value
            elif key == "total_size":
                try:
                    metrics.total_size_bytes = max(0, int(value))
                except ValueError:
                    pass
            elif key == "out_time_us":
                try:
                    metrics.out_seconds = min(duration_seconds, max(0.0, int(value) / 1_000_000.0))
                except ValueError:
                    continue
            elif key == "progress":
                now = time.monotonic()
                if value == "end":
                    metrics.out_seconds = duration_seconds
                    metrics.done = True
                    if on_metrics:
                        on_metrics(metrics)
                elif now - last_emit >= 0.2:
                    if on_metrics:
                        on_metrics(metrics)
                    last_emit = now

        return_code = process.wait()
        stderr_thread.join(timeout=5)
    finally:
        registry.unregister(process)

    if registry.cancelled.is_set():
        raise KeyboardInterrupt

    if return_code != 0:
        err_tail = "".join(stderr_lines[-20:]).strip()
        raise RuntimeError(f"FFmpeg falhou em '{label}' (código {return_code}):\n{err_tail}")
