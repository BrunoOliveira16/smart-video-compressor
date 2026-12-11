"""Orquestração da fila dinâmica multi-worker com monitoramento de novos arquivos e --watch."""

from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

from video_compressor.application.observer import ConversionObserver
from video_compressor.application.processor import VideoProcessor
from video_compressor.domain.constants import STABILITY_SECONDS
from video_compressor.domain.models import ConversionConfig, ConversionResult, ExecutionEnvironment
from video_compressor.infrastructure.ffmpeg.runner import ProcessRegistry
from video_compressor.infrastructure.filesystem import can_read_file, list_input_videos


class DynamicQueueRunner:
    """Executa workers em paralelo enquanto monitora `input/` por novos arquivos."""

    def __init__(
        self,
        processor: VideoProcessor,
        env: ExecutionEnvironment,
        config: ConversionConfig,
        registry: ProcessRegistry,
        observer: ConversionObserver,
    ) -> None:
        self.processor = processor
        self.env = env
        self.config = config
        self.registry = registry
        self.observer = observer

    def run(self, initial_videos: list[Path]) -> list[ConversionResult]:
        if self.config.dry_run:
            return self._run_dry(initial_videos)

        with self.observer.live_session(len(initial_videos), self.env, self.config):
            return self._run_workers(initial_videos)

    def _run_dry(self, videos: list[Path]) -> list[ConversionResult]:
        total = len(videos)
        return [
            self.processor.process(
                video_path=video,
                file_index=idx,
                get_total_files=lambda t=total: t,
                worker_id=1,
            )
            for idx, video in enumerate(videos, start=1)
        ]

    def _run_workers(self, initial_videos: list[Path]) -> list[ConversionResult]:
        task_queue: queue.Queue[tuple[int, Path] | None] = queue.Queue()
        state_lock = threading.Lock()
        results: list[ConversionResult] = []

        known_files: set[Path] = set()
        pending_copy: dict[Path, tuple[int, float]] = {}
        total_files = 0
        active_workers = 0

        def get_total_files() -> int:
            with state_lock:
                return total_files

        for video in initial_videos:
            known_files.add(video.resolve())
            total_files += 1
            task_queue.put((total_files, video))

        def _worker_loop(wid: int) -> None:
            nonlocal active_workers
            while not self.registry.cancelled.is_set():
                try:
                    item = task_queue.get(timeout=0.4)
                except queue.Empty:
                    continue
                if item is None:
                    task_queue.task_done()
                    break

                file_index, video_path = item
                with state_lock:
                    active_workers += 1
                try:
                    res = self.processor.process(
                        video_path=video_path,
                        file_index=file_index,
                        get_total_files=get_total_files,
                        worker_id=wid,
                    )
                    with state_lock:
                        results.append(res)
                except KeyboardInterrupt:
                    break
                finally:
                    with state_lock:
                        active_workers -= 1
                    task_queue.task_done()

        threads = [
            threading.Thread(target=_worker_loop, args=(wid,), name=f"worker-{wid}", daemon=True)
            for wid in range(1, self.env.workers + 1)
        ]
        for thread in threads:
            thread.start()

        def _scan_for_new_files() -> None:
            nonlocal total_files
            now = time.monotonic()
            current_paths: set[Path] = set()

            for path in list_input_videos(self.config.input_dir):
                resolved = path.resolve()
                if resolved in known_files:
                    continue
                current_paths.add(resolved)
                try:
                    size = path.stat().st_size
                except OSError:
                    continue
                if size <= 0:
                    continue

                prev = pending_copy.get(resolved)
                if prev is None or prev[0] != size:
                    pending_copy[resolved] = (size, now)
                elif (now - prev[1]) >= STABILITY_SECONDS and can_read_file(path):
                    pending_copy.pop(resolved, None)
                    known_files.add(resolved)
                    with state_lock:
                        total_files += 1
                        new_idx = total_files
                        new_total = total_files
                    self.observer.on_dynamic_file_added(new_total, new_idx, path.name)
                    task_queue.put((new_idx, path))

            for stale in list(pending_copy.keys()):
                if stale not in current_paths:
                    pending_copy.pop(stale, None)

            if self.config.delete_input:
                known_files.difference_update(p for p in known_files if not p.exists())

            self.observer.on_pending_copy_count(len(pending_copy))

        try:
            while not self.registry.cancelled.is_set():
                _scan_for_new_files()
                with state_lock:
                    idle = active_workers == 0 and task_queue.empty() and len(pending_copy) == 0
                if idle and not self.config.watch:
                    break
                time.sleep(0.6)
        finally:
            for _ in threads:
                task_queue.put(None)
            for thread in threads:
                thread.join(timeout=3.0)

        return results
