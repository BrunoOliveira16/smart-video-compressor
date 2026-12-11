"""Modelos tipados do domínio (sem dependências de I/O, FFmpeg ou UI)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class ConversionStatus(str, Enum):
    CONVERTED = "Convertido"
    SKIPPED = "Pulado"
    SIMULATED = "Simulado"
    ERROR = "Erro"


@dataclass(frozen=True)
class ConversionConfig:
    """Configuração validada proveniente da CLI ou de um chamador programático."""

    input_dir: Path
    output_dir: Path
    mb_per_min: float = 6.3
    target_mb: float | None = None
    device: str = "gpu"
    workers: int | None = None
    codec: str | None = None
    preset: str | None = None
    max_height: int | None = None
    audio_codec: str = "aac"
    audio_bitrate: int = 128
    threads: int | None = None
    watch: bool = False
    ten_bit: bool = False
    keep_subtitles: bool = True
    keep_attachments: bool = True
    overwrite: bool = False
    delete_input: bool = False
    dry_run: bool = False
    low_priority: bool = True
    plain: bool = False


@dataclass(frozen=True)
class ExecutionEnvironment:
    """Ambiente de execução efetivo após detecção de FFmpeg/GPU e fallbacks."""

    ffmpeg: str
    ffprobe: str | None
    gpu_name: str | None
    device: str
    codec: str
    video_encoder: str
    preset: str
    workers: int
    cpu_threads: int | None


@dataclass(frozen=True)
class MediaInfo:
    """Metadados essenciais extraídos de um arquivo de vídeo."""

    duration_seconds: float
    audio_streams: int
    subtitle_bytes: int
    attachment_bytes: int
    width: int | None = None
    height: int | None = None

    @property
    def resolution_label(self) -> str:
        if self.width and self.height:
            return f"{self.width}x{self.height}"
        return "?"


@dataclass(frozen=True)
class EncodingPlan:
    """Plano calculado de tamanho alvo e bitrate para um vídeo específico."""

    target_mb: float
    target_tag: str
    video_bitrate_kbps: int
    warning: str | None = None


@dataclass
class LiveMetrics:
    """Telemetria em tempo real emitida pelo FFmpeg durante a codificação."""

    out_seconds: float = 0.0
    speed: str = "..."
    fps: str = "..."
    bitrate: str = "..."
    total_size_bytes: int = 0
    done: bool = False


@dataclass(frozen=True)
class ConversionResult:
    """Resultado consolidado do processamento de um arquivo."""

    index: int
    filename: str
    status: ConversionStatus
    orig_bytes: int
    final_bytes: int | None = None
    elapsed_seconds: float = 0.0
    output_path: Path | None = None
    input_deleted: bool = False
    detail: str = ""


@dataclass
class WorkerView:
    """Estado visual de um worker individual no dashboard."""

    worker_id: int
    active: bool = False
    file_index: int = 0
    filename: str = ""
    orig_bytes: int = 0
    duration_seconds: float = 0.0
    resolution: str = "?"
    target_mb: float = 0.0
    target_tag: str = ""
    video_bitrate_kbps: int = 0
    stage_label: str = "Aguardando..."
    show_size: bool = True
    metrics: LiveMetrics = field(default_factory=LiveMetrics)
    warning: str | None = None
