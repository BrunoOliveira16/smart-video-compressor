"""Caso de uso responsável por processar e converter um único arquivo de vídeo."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Callable

from video_compressor.application.observer import ConversionObserver
from video_compressor.domain.bitrate import build_encoding_plan
from video_compressor.domain.models import (
    ConversionConfig,
    ConversionResult,
    ConversionStatus,
    EncodingPlan,
    ExecutionEnvironment,
    MediaInfo,
)
from video_compressor.infrastructure.ffmpeg.commands import (
    build_cpu_pass_commands,
    build_gpu_command,
)
from video_compressor.infrastructure.ffmpeg.probe import probe_media
from video_compressor.infrastructure.ffmpeg.runner import ProcessRegistry, run_ffmpeg_command


class VideoProcessor:
    """Executa o fluxo completo de um arquivo: skip, probe, plano, codificação e rename atômico."""

    def __init__(
        self,
        env: ExecutionEnvironment,
        config: ConversionConfig,
        registry: ProcessRegistry,
        observer: ConversionObserver,
    ) -> None:
        self.env = env
        self.config = config
        self.registry = registry
        self.observer = observer

    def process(
        self,
        video_path: Path,
        file_index: int,
        get_total_files: Callable[[], int],
        worker_id: int,
    ) -> ConversionResult:
        self.config.output_dir.mkdir(parents=True, exist_ok=True)
        output_path = self.config.output_dir / f"{video_path.stem}.mkv"
        temp_output_path = self.config.output_dir / f"{video_path.stem}.tmp.mkv"
        orig_size = video_path.stat().st_size

        if output_path.exists() and not self.config.overwrite:
            self.observer.on_file_skipped(file_index, get_total_files(), video_path.name, output_path)
            return ConversionResult(
                index=file_index,
                filename=video_path.name,
                status=ConversionStatus.SKIPPED,
                orig_bytes=orig_size,
                final_bytes=output_path.stat().st_size,
                output_path=output_path,
            )

        info = probe_media(video_path, self.env.ffmpeg, self.env.ffprobe)
        plan = build_encoding_plan(info, orig_size, self.config, self.env.device)

        if self.env.device == "gpu":
            gpu_cmd = build_gpu_command(video_path, temp_output_path, self.env, self.config, plan)
            cmds_preview = [("GPU NVENC", gpu_cmd)]
            p1_cmd, p2_cmd = [], []
        else:
            p1_cmd, p2_cmd = build_cpu_pass_commands(
                video_path, temp_output_path, self.env, self.config, plan
            )
            cmds_preview = [("Passo 1", p1_cmd), ("Passo 2", p2_cmd)]
            gpu_cmd = []

        if self.config.dry_run:
            self.observer.on_dry_run_file(
                file_index=file_index,
                total_files=get_total_files(),
                video_path=video_path,
                orig_bytes=orig_size,
                info=info,
                plan=plan,
                env=self.env,
                config=self.config,
                cmds=cmds_preview,
            )
            return ConversionResult(
                index=file_index,
                filename=video_path.name,
                status=ConversionStatus.SIMULATED,
                orig_bytes=orig_size,
            )

        return self._execute_encoding(
            video_path=video_path,
            output_path=output_path,
            temp_output_path=temp_output_path,
            orig_size=orig_size,
            file_index=file_index,
            get_total_files=get_total_files,
            worker_id=worker_id,
            info=info,
            plan=plan,
            gpu_cmd=gpu_cmd,
            p1_cmd=p1_cmd,
            p2_cmd=p2_cmd,
        )

    def _execute_encoding(
        self,
        video_path: Path,
        output_path: Path,
        temp_output_path: Path,
        orig_size: int,
        file_index: int,
        get_total_files: Callable[[], int],
        worker_id: int,
        info: MediaInfo,
        plan: EncodingPlan,
        gpu_cmd: list[str],
        p1_cmd: list[str],
        p2_cmd: list[str],
    ) -> ConversionResult:
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix=f"mkv_w{worker_id}_") as tmpdir:
                if self.env.device == "gpu":
                    self.observer.on_file_started(
                        worker_id=worker_id,
                        file_index=file_index,
                        filename=video_path.name,
                        orig_bytes=orig_size,
                        info=info,
                        plan=plan,
                        stage_label=f"GPU {self.env.codec.upper()} (NVENC)",
                        show_size=True,
                    )
                    run_ffmpeg_command(
                        cmd=gpu_cmd,
                        duration_seconds=info.duration_seconds,
                        label=f"W{worker_id} GPU",
                        cwd=tmpdir,
                        registry=self.registry,
                        low_priority=self.config.low_priority,
                        on_metrics=lambda m: self.observer.on_metrics(worker_id, m),
                    )
                else:
                    self.observer.on_file_started(
                        worker_id=worker_id,
                        file_index=file_index,
                        filename=video_path.name,
                        orig_bytes=orig_size,
                        info=info,
                        plan=plan,
                        stage_label="CPU Passo 1/2 (Análise)",
                        show_size=False,
                    )
                    run_ffmpeg_command(
                        cmd=p1_cmd,
                        duration_seconds=info.duration_seconds,
                        label=f"W{worker_id} Passo 1/2",
                        cwd=tmpdir,
                        registry=self.registry,
                        low_priority=self.config.low_priority,
                        on_metrics=lambda m: self.observer.on_metrics(worker_id, m),
                    )
                    self.observer.on_stage_switched(
                        worker_id=worker_id,
                        stage_label="CPU Passo 2/2 (Codif.)",
                        duration_seconds=info.duration_seconds,
                        show_size=True,
                    )
                    run_ffmpeg_command(
                        cmd=p2_cmd,
                        duration_seconds=info.duration_seconds,
                        label=f"W{worker_id} Passo 2/2",
                        cwd=tmpdir,
                        registry=self.registry,
                        low_priority=self.config.low_priority,
                        on_metrics=lambda m: self.observer.on_metrics(worker_id, m),
                    )

            if temp_output_path.exists():
                temp_output_path.replace(output_path)

            final_bytes = output_path.stat().st_size
            input_deleted, delete_detail = self._delete_input_if_requested(video_path, output_path, final_bytes)

            result = ConversionResult(
                index=file_index,
                filename=video_path.name,
                status=ConversionStatus.CONVERTED,
                orig_bytes=orig_size,
                final_bytes=final_bytes,
                elapsed_seconds=time.monotonic() - started,
                output_path=output_path,
                input_deleted=input_deleted,
                detail=delete_detail,
            )
            self.observer.on_file_finished(worker_id, get_total_files(), result)
            return result
        except KeyboardInterrupt:
            if temp_output_path.exists():
                temp_output_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            if temp_output_path.exists():
                temp_output_path.unlink(missing_ok=True)
            result = ConversionResult(
                index=file_index,
                filename=video_path.name,
                status=ConversionStatus.ERROR,
                orig_bytes=orig_size,
                elapsed_seconds=time.monotonic() - started,
                detail=str(exc),
            )
            self.observer.on_file_finished(worker_id, get_total_files(), result)
            return result

    def _delete_input_if_requested(
        self,
        video_path: Path,
        output_path: Path,
        final_bytes: int,
    ) -> tuple[bool, str]:
        """Remove o arquivo de origem somente se a saída foi validada e for distinta da origem."""
        if not self.config.delete_input:
            return False, ""
        if final_bytes <= 0 or not output_path.exists():
            return False, "origem mantida: arquivo de saída inválido"
        if video_path.resolve() == output_path.resolve():
            return False, "origem mantida: entrada e saída apontam para o mesmo arquivo"
        try:
            video_path.unlink()
            return True, ""
        except OSError as exc:
            return False, f"falha ao remover origem: {exc}"
