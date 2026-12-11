"""Adaptador de saída em texto simples (`--plain` ou fallback quando `rich` não está instalado)."""

from __future__ import annotations

import subprocess
import threading
import time
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

from video_compressor.domain.formatters import (
    format_duration,
    format_reduction,
    format_size,
    format_target_mb,
)
from video_compressor.domain.models import (
    ConversionConfig,
    ConversionResult,
    ConversionStatus,
    EncodingPlan,
    ExecutionEnvironment,
    LiveMetrics,
    MediaInfo,
)


class PlainObserver:
    """Implementa `ConversionObserver` imprimindo saída limpa em texto puro."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stage_labels: dict[int, str] = {}
        self._durations: dict[int, float] = {}
        self._start_times: dict[int, float] = {}
        self._single_worker = True

    def on_error(self, message: str) -> None:
        print(f"Erro: {message}")

    def on_warning(self, message: str) -> None:
        print(f"Aviso: {message}")

    def on_info(self, message: str) -> None:
        print(message)

    def on_header(
        self,
        env: ExecutionEnvironment,
        config: ConversionConfig,
        initial_files: int,
    ) -> None:
        accel = f"GPU ({env.gpu_name or 'NVIDIA NVENC'})" if env.device == "gpu" else "CPU (Software)"
        target_txt = (
            f"Fixo (~{config.target_mb:g} MB)"
            if config.target_mb is not None
            else f"Auto ({config.mb_per_min:g} MB/min @ 1080p)"
        )
        queue_txt = (
            f"{initial_files} inicial(is) + monitoramento contínuo (--watch)"
            if config.watch
            else f"{initial_files} arquivo(s) (fila dinâmica ativa)"
        )
        print(f"FFmpeg : {env.ffmpeg}")
        if env.ffprobe:
            print(f"FFprobe: {env.ffprobe}")
        print(f"Motor  : {accel} | Encoder: {env.video_encoder} ({env.preset}) | Workers: {env.workers}")
        print(f"Alvo   : {target_txt}")
        print(f"Fila   : {queue_txt} em '{config.input_dir}'")
        if config.delete_input and not config.dry_run:
            print("Origem : Excluir após conversão concluída (--delete-input)")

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
    ) -> None:
        print(f"\nArquivo [{file_index}/{total_files}]: {video_path.name}")
        print(
            f"Original: {format_size(orig_bytes)} | Duração: {format_duration(info.duration_seconds)} "
            f"| Res: {info.resolution_label}"
        )
        print(
            f"Plano   : {format_target_mb(plan.target_mb)} ({plan.target_tag}) | "
            f"{env.video_encoder} ({env.preset}) {plan.video_bitrate_kbps} kbps | "
            f"{config.audio_codec.upper()} {config.audio_bitrate} kbps ({info.audio_streams}x)"
        )
        if plan.warning:
            print(f"Aviso   : {plan.warning}")
        for label, cmd in cmds:
            print(f"  [Dry-run] {label}: {subprocess.list2cmdline(cmd)}")

    def live_session(
        self,
        initial_total_files: int,
        env: ExecutionEnvironment,
        config: ConversionConfig,
    ) -> AbstractContextManager[None]:
        self._single_worker = env.workers == 1
        return nullcontext()

    def on_pending_copy_count(self, count: int) -> None:
        return None

    def on_dynamic_file_added(self, new_total: int, file_index: int, filename: str) -> None:
        with self._lock:
            print(f"\n[+ Fila] Novo arquivo detectado [{file_index}/{new_total}]: {filename}")

    def on_file_skipped(
        self,
        file_index: int,
        total_files: int,
        filename: str,
        output_path: Path,
    ) -> None:
        with self._lock:
            print(f"[Pulando] [{file_index}/{total_files}] Já existe: {output_path.name} (use --overwrite)")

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
    ) -> None:
        with self._lock:
            self._stage_labels[worker_id] = stage_label
            self._durations[worker_id] = info.duration_seconds
            self._start_times[worker_id] = time.monotonic()
            print(
                f"\n[W{worker_id}] [{file_index}] {filename} "
                f"({format_size(orig_bytes)} -> {format_target_mb(plan.target_mb)} [{plan.target_tag}])"
            )
            if plan.warning:
                print(f"  Aviso: {plan.warning}")

    def on_stage_switched(
        self,
        worker_id: int,
        stage_label: str,
        duration_seconds: float,
        show_size: bool,
    ) -> None:
        with self._lock:
            self._stage_labels[worker_id] = stage_label
            self._durations[worker_id] = duration_seconds
            self._start_times[worker_id] = time.monotonic()

    def on_metrics(self, worker_id: int, metrics: LiveMetrics) -> None:
        if not self._single_worker:
            return
        with self._lock:
            duration = self._durations.get(worker_id, 0.0)
            label = self._stage_labels.get(worker_id, f"W{worker_id}")
            elapsed = format_duration(time.monotonic() - self._start_times.get(worker_id, time.monotonic()))
            if metrics.done:
                print(f"\r  {label} [{'#' * 24}] 100.0% | tempo: {elapsed}            ")
                return
            pct = min(100.0, (metrics.out_seconds / duration) * 100.0) if duration > 0 else 0.0
            filled = int(24 * pct / 100.0)
            bar = "#" * filled + "-" * (24 - filled)
            print(
                f"\r  {label} [{bar}] {pct:5.1f}% | vel: {metrics.speed:>6} | tempo: {elapsed}",
                end="",
                flush=True,
            )

    def on_file_finished(
        self,
        worker_id: int,
        total_files: int,
        result: ConversionResult,
    ) -> None:
        with self._lock:
            if result.status == ConversionStatus.ERROR:
                print(f"\nErro [{result.index}/{total_files}] {result.filename}: {result.detail}")
                return
            final_size = result.final_bytes or 0
            red_label = format_reduction(result.orig_bytes, final_size)
            delete_suffix = ""
            if result.input_deleted:
                delete_suffix = " [origem removida]"
            elif result.detail:
                delete_suffix = f" [{result.detail}]"
            print(
                f"Concluído [{result.index}/{total_files}] {result.filename} "
                f"em {format_duration(result.elapsed_seconds)}: "
                f"{format_size(result.orig_bytes)} -> {format_size(final_size)} ({red_label}){delete_suffix}"
            )

    def on_cancelled(self) -> None:
        print("\nConversão cancelada pelo usuário. Processos encerrados.")

    def on_summary(self, results: list[ConversionResult], total_elapsed: float) -> None:
        if not results:
            return
        ordered = sorted(results, key=lambda r: r.index)
        total_orig = sum(r.orig_bytes for r in ordered if r.status == ConversionStatus.CONVERTED)
        total_final = sum(r.final_bytes or 0 for r in ordered if r.status == ConversionStatus.CONVERTED)
        saved = max(0, total_orig - total_final)

        print("\n=== Resumo ===")
        for r in ordered:
            final_txt = format_size(r.final_bytes) if r.final_bytes is not None else "-"
            red_txt = format_reduction(r.orig_bytes, r.final_bytes) if r.final_bytes is not None else "-"
            print(f"  {r.filename}: {r.status.value} | {format_size(r.orig_bytes)} -> {final_txt} ({red_txt})")
        if total_orig > 0:
            pct = (saved / total_orig) * 100.0
            print(
                f"Espaço economizado: {format_size(saved)} (-{pct:.1f}%) | "
                f"Tempo total: {format_duration(total_elapsed)}"
            )
