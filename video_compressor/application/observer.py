"""Contrato (Port) de observação de eventos entre a camada de aplicação e as UIs."""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

from video_compressor.domain.models import (
    ConversionConfig,
    ConversionResult,
    EncodingPlan,
    ExecutionEnvironment,
    LiveMetrics,
    MediaInfo,
)


class ConversionObserver(Protocol):
    """Interface implementada por qualquer adaptador de saída (Rich, Plain, Web, GUI...)."""

    def on_error(self, message: str) -> None: ...

    def on_warning(self, message: str) -> None: ...

    def on_info(self, message: str) -> None: ...

    def on_header(
        self,
        env: ExecutionEnvironment,
        config: ConversionConfig,
        initial_files: int,
    ) -> None: ...

    def on_dry_run_file(
        self,
        file_index: int,
        total_files: int,
        video_path: Path,
        orig_bytes: int,
        info: MediaInfo,
        plan: EncodingPlan,
        env: ExecutionEnvironment,
        config: ConversionConfig,
        cmds: list[tuple[str, list[str]]],
    ) -> None: ...

    def live_session(
        self,
        initial_total_files: int,
        env: ExecutionEnvironment,
        config: ConversionConfig,
    ) -> AbstractContextManager[None]: ...

    def on_pending_copy_count(self, count: int) -> None: ...

    def on_dynamic_file_added(self, new_total: int, file_index: int, filename: str) -> None: ...

    def on_file_skipped(
        self,
        file_index: int,
        total_files: int,
        filename: str,
        output_path: Path,
    ) -> None: ...

    def on_file_started(
        self,
        worker_id: int,
        file_index: int,
        filename: str,
        orig_bytes: int,
        info: MediaInfo,
        plan: EncodingPlan,
        stage_label: str,
        show_size: bool,
    ) -> None: ...

    def on_stage_switched(
        self,
        worker_id: int,
        stage_label: str,
        duration_seconds: float,
        show_size: bool,
    ) -> None: ...

    def on_metrics(self, worker_id: int, metrics: LiveMetrics) -> None: ...

    def on_file_finished(
        self,
        worker_id: int,
        total_files: int,
        result: ConversionResult,
    ) -> None: ...

    def on_cancelled(self) -> None: ...

    def on_summary(self, results: list[ConversionResult], total_elapsed: float) -> None: ...
