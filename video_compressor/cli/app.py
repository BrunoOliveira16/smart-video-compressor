"""Composition Root da aplicação CLI: conecta configuração, infraestrutura, casos de uso e UI."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Sequence

from video_compressor.application.observer import ConversionObserver
from video_compressor.application.processor import VideoProcessor
from video_compressor.application.queue_runner import DynamicQueueRunner
from video_compressor.cli.parser import parse_config
from video_compressor.domain.models import ConversionResult, ConversionStatus
from video_compressor.infrastructure.ffmpeg.discovery import (
    find_ffmpeg_binaries,
    resolve_execution_environment,
)
from video_compressor.infrastructure.ffmpeg.runner import ProcessRegistry
from video_compressor.infrastructure.filesystem import list_input_videos
from video_compressor.ui.plain_ui import PlainObserver
from video_compressor.ui.rich_ui import RICH_AVAILABLE, RichObserver


def _create_observer(plain: bool) -> ConversionObserver:
    if RICH_AVAILABLE and not plain:
        return RichObserver()
    return PlainObserver()


def main(argv: Sequence[str] | None = None) -> int:
    project_root = Path(__file__).resolve().parents[2]
    config = parse_config(argv=argv, base_dir=project_root)
    observer = _create_observer(config.plain)

    if config.mb_per_min <= 0:
        observer.on_error("O valor de --mb-per-min deve ser maior que zero.")
        return 1
    if config.target_mb is not None and config.target_mb <= 0:
        observer.on_error("O valor de --target-mb deve ser maior que zero.")
        return 1

    ffmpeg, ffprobe = find_ffmpeg_binaries(project_root=project_root)
    if not ffmpeg:
        observer.on_error(
            "FFmpeg não encontrado no sistema.\n\n"
            "Instale usando uma das opções abaixo:\n"
            "  Opção 1 (recomendada): winget install Gyan.FFmpeg\n"
            "  Opção 2 (via Python) : pip install -r requirements.txt"
        )
        return 1

    if not config.input_dir.exists():
        if config.watch:
            config.input_dir.mkdir(parents=True, exist_ok=True)
        else:
            observer.on_error(f"Pasta de entrada não encontrada: {config.input_dir}")
            return 1

    videos = list_input_videos(config.input_dir)
    if not videos and not config.watch:
        observer.on_info(f"Nenhum arquivo de vídeo encontrado em: {config.input_dir}")
        return 0

    try:
        env, warnings = resolve_execution_environment(config, ffmpeg, ffprobe)
    except ValueError as exc:
        observer.on_error(str(exc))
        return 1

    for warn in warnings:
        observer.on_warning(warn)

    observer.on_header(env, config, len(videos))

    registry = ProcessRegistry()
    processor = VideoProcessor(env=env, config=config, registry=registry, observer=observer)
    runner = DynamicQueueRunner(
        processor=processor,
        env=env,
        config=config,
        registry=registry,
        observer=observer,
    )

    started_all = time.monotonic()
    results: list[ConversionResult] = []
    try:
        results = runner.run(videos)
    except KeyboardInterrupt:
        registry.terminate_all()
        observer.on_cancelled()
        observer.on_summary(results, time.monotonic() - started_all)
        return 130

    observer.on_summary(results, time.monotonic() - started_all)
    return 0 if all(r.status != ConversionStatus.ERROR for r in results) else 1
