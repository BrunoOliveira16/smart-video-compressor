"""Adaptador de saída visual rica usando a biblioteca `rich`."""

from __future__ import annotations

import subprocess
import threading
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Iterator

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
    WorkerView,
)

try:
    from rich import box
    from rich.console import Console, Group
    from rich.live import Live
    from rich.panel import Panel
    from rich.progress import (
        BarColumn,
        Progress,
        SpinnerColumn,
        TaskID,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )
    from rich.table import Table
    from rich.text import Text

    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False


class MultiWorkerDashboard:
    """Painel visual ao vivo com barra geral e cards independentes por worker."""

    def __init__(
        self,
        console: Console,
        initial_total_files: int,
        num_workers: int,
        device: str,
        watch_mode: bool = False,
    ) -> None:
        self.console = console
        self.total_files = initial_total_files
        self.num_workers = num_workers
        self.device = device
        self.watch_mode = watch_mode
        self.pending_copy_count = 0
        self._lock = threading.Lock()

        self.overall_progress = Progress(
            SpinnerColumn(spinner_name="dots"),
            TextColumn("[bold bright_cyan]Fila geral[/]"),
            BarColumn(bar_width=36, complete_style="bright_cyan", finished_style="green"),
            TextColumn("[bold]{task.completed:.0f}/{task.total:.0f}[/]"),
            TextColumn("[dim]|[/]"),
            TimeElapsedColumn(),
            console=console,
            expand=False,
        )
        self.overall_task = self.overall_progress.add_task(
            "Fila geral",
            total=max(initial_total_files, 0),
        )

        self.worker_progress: dict[int, Progress] = {}
        self.worker_task_ids: dict[int, TaskID] = {}
        self.views: dict[int, WorkerView] = {}

        for wid in range(1, num_workers + 1):
            prog = Progress(
                SpinnerColumn(spinner_name="dots"),
                TextColumn("[bold]{task.description}"),
                BarColumn(
                    bar_width=32,
                    complete_style="green" if device == "gpu" else "cyan",
                    finished_style="green",
                ),
                TaskProgressColumn(),
                TextColumn("[dim]|[/]"),
                TimeElapsedColumn(),
                TextColumn("[dim]rest:[/]"),
                TimeRemainingColumn(),
                console=console,
                expand=False,
            )
            tid = prog.add_task(f"[dim]Worker {wid} livre", total=100.0, start=False)
            self.worker_progress[wid] = prog
            self.worker_task_ids[wid] = tid
            self.views[wid] = WorkerView(worker_id=wid)

        self.live = Live(self._render(), console=console, refresh_per_second=6)

    def __enter__(self) -> MultiWorkerDashboard:
        self.live.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.live.__exit__(exc_type, exc, tb)

    def _render_worker(self, wid: int) -> Panel:
        v = self.views[wid]
        if not v.active:
            idle_msg = (
                "Monitorando input/ por novos arquivos (Ctrl+C para sair)..."
                if self.watch_mode
                else "Aguardando próximo arquivo..."
            )
            return Panel(
                Text(idle_msg, style="dim"),
                title=f"[dim]Worker {wid}[/]",
                border_style="dim",
                box=box.ROUNDED,
                padding=(0, 2),
            )

        meta = Text()
        meta.append("Original: ", style="bold yellow")
        meta.append(
            f"{format_size(v.orig_bytes)} ({v.resolution} | {format_duration(v.duration_seconds)})",
            style="white",
        )
        meta.append("   |   Alvo: ", style="bold yellow")
        meta.append(format_target_mb(v.target_mb), style="bold green")
        if v.target_tag:
            meta.append(f" ({v.target_tag})", style="dim")
        meta.append("   |   Vídeo: ", style="bold yellow")
        meta.append(f"{v.video_bitrate_kbps} kbps", style="white")

        m = v.metrics
        telemetry = Text()
        telemetry.append("Posição: ", style="bold dim")
        telemetry.append(
            f"{format_duration(m.out_seconds)} / {format_duration(v.duration_seconds)}",
            style="bold white",
        )
        telemetry.append("   |   Vel: ", style="bold dim")
        telemetry.append(m.speed, style="bold cyan")
        telemetry.append("   |   FPS: ", style="bold dim")
        telemetry.append(m.fps, style="bold magenta")
        if v.show_size:
            telemetry.append("   |   Gerado: ", style="bold dim")
            size_txt = format_size(m.total_size_bytes) if m.total_size_bytes > 0 else "..."
            telemetry.append(size_txt, style="bold green")
            if m.bitrate and m.bitrate != "...":
                telemetry.append(f" ({m.bitrate})", style="dim")

        items: list[object] = [meta]
        if v.warning:
            items.append(Text(f"Aviso: {v.warning}", style="bold yellow"))
        items.append(self.worker_progress[wid])
        items.append(telemetry)

        border = "green" if self.device == "gpu" else "bright_blue"
        return Panel(
            Group(*items),
            title=(
                f"[bold cyan]Worker {wid}[/] [bold white][{v.file_index}/{self.total_files}][/] "
                f"[bold bright_white]{v.filename}[/]"
            ),
            border_style=border,
            box=box.ROUNDED,
            padding=(0, 2),
        )

    def _render(self) -> Group:
        overall_items: list[object] = [self.overall_progress]
        if self.pending_copy_count > 0:
            overall_items.append(
                Text(
                    f"  Detectado(s) {self.pending_copy_count} novo(s) arquivo(s) em input/ "
                    "— aguardando término da cópia...",
                    style="yellow",
                )
            )
        elif self.watch_mode:
            overall_items.append(
                Text(
                    "  Modo --watch ativo: adicione arquivos em input/ a qualquer momento (Ctrl+C para encerrar).",
                    style="dim cyan",
                )
            )

        blocks: list[object] = [
            Panel(Group(*overall_items), border_style="cyan", box=box.ROUNDED, padding=(0, 2))
        ]
        for wid in range(1, self.num_workers + 1):
            blocks.append(self._render_worker(wid))
        return Group(*blocks)

    def set_pending_copy_count(self, count: int) -> None:
        with self._lock:
            if self.pending_copy_count != count:
                self.pending_copy_count = count
                self.live.update(self._render())

    def add_dynamic_file(self, new_total: int, file_index: int, filename: str) -> None:
        with self._lock:
            self.total_files = new_total
            self.overall_progress.update(self.overall_task, total=new_total)
            self.live.console.print(
                f"[bold cyan]+ Fila[/] Novo arquivo detectado [{file_index}/{new_total}]: [white]{filename}[/]"
            )
            self.live.update(self._render())

    def _replace_worker_task(self, wid: int, stage_label: str, total: float) -> None:
        """Recria a task do worker para limpar `stop_time` e reiniciar o cronômetro do zero."""
        prog = self.worker_progress[wid]
        old_tid = self.worker_task_ids[wid]
        prog.remove_task(old_tid)
        self.worker_task_ids[wid] = prog.add_task(
            stage_label,
            total=max(total, 0.1),
            completed=0.0,
            start=True,
        )

    def start_file(
        self,
        wid: int,
        file_index: int,
        filename: str,
        orig_bytes: int,
        info: MediaInfo,
        plan: EncodingPlan,
        stage_label: str,
        show_size: bool,
    ) -> None:
        with self._lock:
            self.views[wid] = WorkerView(
                worker_id=wid,
                active=True,
                file_index=file_index,
                filename=filename,
                orig_bytes=orig_bytes,
                duration_seconds=info.duration_seconds,
                resolution=info.resolution_label,
                target_mb=plan.target_mb,
                target_tag=plan.target_tag,
                video_bitrate_kbps=plan.video_bitrate_kbps,
                stage_label=stage_label,
                show_size=show_size,
                metrics=LiveMetrics(),
                warning=plan.warning,
            )
            self._replace_worker_task(wid, stage_label, info.duration_seconds)
            self.live.update(self._render())

    def switch_stage(self, wid: int, stage_label: str, duration_seconds: float, show_size: bool) -> None:
        with self._lock:
            v = self.views[wid]
            v.stage_label = stage_label
            v.show_size = show_size
            v.metrics = LiveMetrics()
            self._replace_worker_task(wid, stage_label, duration_seconds)
            self.live.update(self._render())

    def update_metrics(self, wid: int, metrics: LiveMetrics) -> None:
        with self._lock:
            v = self.views[wid]
            v.metrics = LiveMetrics(
                out_seconds=metrics.out_seconds,
                speed=metrics.speed,
                fps=metrics.fps,
                bitrate=metrics.bitrate,
                total_size_bytes=metrics.total_size_bytes,
                done=metrics.done,
            )
            prog = self.worker_progress[wid]
            tid = self.worker_task_ids[wid]
            prog.update(tid, completed=metrics.out_seconds)
            self.live.update(self._render())

    def finish_file(self, wid: int, message: str | None = None) -> None:
        with self._lock:
            self.views[wid].active = False
            prog = self.worker_progress[wid]
            tid = self.worker_task_ids[wid]
            prog.stop_task(tid)
            self.overall_progress.advance(self.overall_task, 1)
            if message:
                self.live.console.print(message)
            self.live.update(self._render())

    def advance_skipped(self, message: str) -> None:
        with self._lock:
            self.overall_progress.advance(self.overall_task, 1)
            self.live.console.print(message)
            self.live.update(self._render())


class RichObserver:
    """Implementa `ConversionObserver` com painéis coloridos e dashboard interativo Rich."""

    def __init__(self, console: Console | None = None) -> None:
        self.console = console or Console()
        self._dashboard: MultiWorkerDashboard | None = None

    def on_error(self, message: str) -> None:
        if "\n" in message:
            self.console.print(Panel(message, title="[bold red]Erro[/]", border_style="red", box=box.ROUNDED))
        else:
            self.console.print(f"[bold red]Erro:[/] {message}")

    def on_warning(self, message: str) -> None:
        self.console.print(f"[bold yellow]Aviso:[/] {message}")

    def on_info(self, message: str) -> None:
        self.console.print(f"[yellow]{message}[/]")

    def on_header(
        self,
        env: ExecutionEnvironment,
        config: ConversionConfig,
        initial_files: int,
    ) -> None:
        res_label = f"{config.max_height}p máx." if config.max_height else "Original"
        accel_label = f"GPU ({env.gpu_name or 'NVIDIA NVENC'})" if env.device == "gpu" else "CPU (Software)"
        mode_label = (
            "Simulação (--dry-run)"
            if config.dry_run
            else ("NVENC Multipass Fullres (silencioso)" if env.device == "gpu" else "CPU 2-Pass")
        )
        if config.delete_input and not config.dry_run:
            mode_label = f"{mode_label} | [bold yellow]Excluir origem[/]"
        threads_txt = f"{env.cpu_threads}/worker" if env.cpu_threads else "auto"
        target_header_txt = (
            f"Fixo (~{config.target_mb:g} MB)"
            if config.target_mb is not None
            else f"Auto ({config.mb_per_min:g} MB/min @ 1080p)"
        )
        queue_txt = (
            f"{initial_files} inicial(is) + monitoramento contínuo (--watch)"
            if config.watch
            else f"{initial_files} arquivo(s) (fila dinâmica ativa)"
        )

        grid = Table.grid(padding=(0, 2))
        grid.add_column(style="bold cyan", justify="right")
        grid.add_column(style="white")
        grid.add_column(style="bold cyan", justify="right")
        grid.add_column(style="white")

        grid.add_row(
            "Motor:",
            f"[bold green]{accel_label}[/]" if env.device == "gpu" else f"[yellow]{accel_label}[/]",
            "Tamanho alvo:",
            f"[bold green]{target_header_txt}[/]",
        )
        grid.add_row(
            "Vídeo:",
            f"{env.video_encoder} ({env.preset}) | Res: {res_label}",
            "Áudio:",
            f"{config.audio_codec.upper()} {config.audio_bitrate} kbps",
        )
        grid.add_row(
            "Paralelismo:",
            f"[bold]{env.workers}[/] worker(s) | Threads CPU: {threads_txt}",
            "Fila:",
            queue_txt,
        )
        grid.add_row(
            "Entrada:",
            str(config.input_dir),
            "Modo:",
            f"[yellow]{mode_label}[/]" if config.dry_run else mode_label,
        )
        grid.add_row(
            "Saída:",
            str(config.output_dir),
            "FFmpeg:",
            Path(env.ffmpeg).name,
        )

        self.console.print(
            Panel(
                grid,
                title="[bold bright_cyan]Smart Video Compressor[/]",
                border_style="cyan",
                box=box.ROUNDED,
                padding=(1, 2),
            )
        )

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
        dry_grid = Table.grid(padding=(0, 2))
        dry_grid.add_column(style="bold cyan")
        dry_grid.add_column(style="white")
        dry_grid.add_row(
            "Original:",
            f"{format_size(orig_bytes)} | {format_duration(info.duration_seconds)} | {info.resolution_label}",
        )
        dry_grid.add_row(
            "Plano:",
            f"{format_target_mb(plan.target_mb)} ({plan.target_tag}) | {env.video_encoder} ({env.preset}) "
            f"{plan.video_bitrate_kbps} kbps | {config.audio_codec.upper()} {config.audio_bitrate} kbps "
            f"({info.audio_streams}x)",
        )
        if plan.warning:
            dry_grid.add_row("Aviso:", Text(plan.warning, style="bold yellow"))
        for lbl, cmd in cmds:
            dry_grid.add_row(f"{lbl}:", Text(subprocess.list2cmdline(cmd), style="dim"))

        self.console.print(
            Panel(
                dry_grid,
                title=f"[cyan][Simulação {file_index}/{total_files}][/] {video_path.name}",
                border_style="cyan",
                box=box.ROUNDED,
            )
        )

    @contextmanager
    def live_session(
        self,
        initial_total_files: int,
        env: ExecutionEnvironment,
        config: ConversionConfig,
    ) -> Iterator[None]:
        dashboard = MultiWorkerDashboard(
            console=self.console,
            initial_total_files=initial_total_files,
            num_workers=env.workers,
            device=env.device,
            watch_mode=config.watch,
        )
        self._dashboard = dashboard
        try:
            with dashboard:
                yield
        finally:
            self._dashboard = None

    def on_pending_copy_count(self, count: int) -> None:
        if self._dashboard:
            self._dashboard.set_pending_copy_count(count)

    def on_dynamic_file_added(self, new_total: int, file_index: int, filename: str) -> None:
        if self._dashboard:
            self._dashboard.add_dynamic_file(new_total, file_index, filename)

    def on_file_skipped(
        self,
        file_index: int,
        total_files: int,
        filename: str,
        output_path: Path,
    ) -> None:
        msg = f"[yellow][Pulando][/] [{file_index}/{total_files}] {filename} — já existe em output/"
        if self._dashboard:
            self._dashboard.advance_skipped(msg)
        else:
            self.console.print(msg)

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
        if self._dashboard:
            styled_stage = f"[bright_green]{stage_label}" if show_size else f"[cyan]{stage_label}"
            self._dashboard.start_file(
                wid=worker_id,
                file_index=file_index,
                filename=filename,
                orig_bytes=orig_bytes,
                info=info,
                plan=plan,
                stage_label=styled_stage,
                show_size=show_size,
            )

    def on_stage_switched(
        self,
        worker_id: int,
        stage_label: str,
        duration_seconds: float,
        show_size: bool,
    ) -> None:
        if self._dashboard:
            styled_stage = f"[bright_green]{stage_label}" if show_size else f"[cyan]{stage_label}"
            self._dashboard.switch_stage(worker_id, styled_stage, duration_seconds, show_size)

    def on_metrics(self, worker_id: int, metrics: LiveMetrics) -> None:
        if self._dashboard:
            self._dashboard.update_metrics(worker_id, metrics)

    def on_file_finished(
        self,
        worker_id: int,
        total_files: int,
        result: ConversionResult,
    ) -> None:
        if result.status == ConversionStatus.ERROR:
            msg = f"[bold red]ERRO[/] [{result.index}/{total_files}] {result.filename}: {result.detail}"
        else:
            final_size = result.final_bytes or 0
            red_label = format_reduction(result.orig_bytes, final_size)
            delete_suffix = ""
            if result.input_deleted:
                delete_suffix = " [dim](origem removida)[/]"
            elif result.detail:
                delete_suffix = f" [yellow]({result.detail})[/]"
            msg = (
                f"[bold green]OK[/] [{result.index}/{total_files}] {result.filename}  "
                f"[dim]{format_size(result.orig_bytes)}[/] -> [bold green]{format_size(final_size)}[/] "
                f"([bold cyan]{red_label}[/]) em [magenta]{format_duration(result.elapsed_seconds)}[/]"
                f"{delete_suffix}"
            )
        if self._dashboard:
            self._dashboard.finish_file(worker_id, msg)
        else:
            self.console.print(msg)

    def on_cancelled(self) -> None:
        self.console.print("\n[bold yellow]Conversão cancelada pelo usuário. Processos encerrados.[/]")

    def on_summary(self, results: list[ConversionResult], total_elapsed: float) -> None:
        if not results:
            return

        ordered = sorted(results, key=lambda r: r.index)
        total_orig = sum(r.orig_bytes for r in ordered if r.status == ConversionStatus.CONVERTED)
        total_final = sum(r.final_bytes or 0 for r in ordered if r.status == ConversionStatus.CONVERTED)
        saved = max(0, total_orig - total_final)

        table = Table(
            title="[bold bright_cyan]Resumo da Conversão[/]",
            box=box.ROUNDED,
            border_style="cyan",
            show_lines=False,
        )
        table.add_column("Arquivo", style="white", overflow="fold")
        table.add_column("Status", justify="center")
        table.add_column("Original", justify="right", style="dim")
        table.add_column("Final", justify="right", style="bold green")
        table.add_column("Redução", justify="right", style="bold cyan")
        table.add_column("Tempo", justify="right", style="magenta")

        status_styles = {
            ConversionStatus.CONVERTED: "[bold green]Convertido[/]",
            ConversionStatus.SKIPPED: "[yellow]Pulado[/]",
            ConversionStatus.SIMULATED: "[cyan]Simulado[/]",
            ConversionStatus.ERROR: "[bold red]Erro[/]",
        }

        for r in ordered:
            orig_txt = format_size(r.orig_bytes)
            if r.final_bytes is not None and r.orig_bytes > 0:
                final_txt = format_size(r.final_bytes)
                red_txt = format_reduction(r.orig_bytes, r.final_bytes)
            else:
                final_txt = "-"
                red_txt = "-"
            time_txt = format_duration(r.elapsed_seconds) if r.elapsed_seconds > 0 else "-"
            table.add_row(
                r.filename,
                status_styles.get(r.status, r.status.value),
                orig_txt,
                final_txt,
                red_txt,
                time_txt,
            )

        self.console.print()
        self.console.print(table)

        if total_orig > 0:
            pct = (saved / total_orig) * 100.0
            self.console.print(
                Panel(
                    f"[bold green]Espaço economizado:[/] [bold white]{format_size(saved)}[/] "
                    f"([bold cyan]-{pct:.1f}%[/])   |   "
                    f"[bold magenta]Tempo total de relógio:[/] [bold white]{format_duration(total_elapsed)}[/]",
                    border_style="green",
                    box=box.ROUNDED,
                )
            )
