"""Descoberta de binários FFmpeg/FFprobe, detecção de GPU e resolução de fallback."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from video_compressor.domain.models import ConversionConfig, ExecutionEnvironment
from video_compressor.infrastructure.ffmpeg.commands import resolve_preset, resolve_video_encoder


def find_ffmpeg_binaries(project_root: Path | None = None) -> tuple[str | None, str | None]:
    """Localiza executáveis do ffmpeg e ffprobe no PATH, pastas comuns ou imageio-ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")

    if not ffmpeg:
        base_dir = project_root or Path(__file__).resolve().parents[3]
        candidates = [
            base_dir / "ffmpeg" / "bin" / "ffmpeg.exe",
            Path("C:/ffmpeg/bin/ffmpeg.exe"),
            Path.home() / "scoop" / "shims" / "ffmpeg.exe",
        ]
        winget_pkgs = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
        if winget_pkgs.exists():
            candidates.extend(winget_pkgs.glob("*FFmpeg*/**/bin/ffmpeg.exe"))

        for candidate in candidates:
            if candidate.is_file():
                ffmpeg = str(candidate)
                sibling_probe = candidate.with_name("ffprobe.exe")
                if not ffprobe and sibling_probe.is_file():
                    ffprobe = str(sibling_probe)
                break

    if not ffmpeg:
        try:
            import imageio_ffmpeg  # type: ignore

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass

    if ffmpeg and not ffprobe:
        probe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        sibling = Path(ffmpeg).with_name(probe_name)
        if sibling.is_file():
            ffprobe = str(sibling)

    return ffmpeg, ffprobe


def detect_gpu_name() -> str | None:
    """Retorna o nome da GPU NVIDIA via nvidia-smi, se disponível."""
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return None
    try:
        res = subprocess.run(
            [nvidia_smi, "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        if res.returncode == 0:
            return next((ln.strip() for ln in res.stdout.splitlines() if ln.strip()), None)
    except Exception:
        pass
    return None


def test_nvenc_encoder(ffmpeg: str, encoder: str) -> bool:
    """Valida rapidamente se o encoder NVENC selecionado funciona na GPU atual."""
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=256x144:r=24:d=0.2",
        "-c:v",
        encoder,
        "-f",
        "null",
        os.devnull,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return res.returncode == 0
    except Exception:
        return False


def resolve_execution_environment(
    config: ConversionConfig,
    ffmpeg: str,
    ffprobe: str | None,
) -> tuple[ExecutionEnvironment, list[str]]:
    """
    Resolve dispositivo, codec, encoder, preset, workers e threads com fallback automático:
    - GPU AV1 -> GPU H.265 -> CPU H.265.
    Retorna `(ExecutionEnvironment, lista_de_avisos)`.
    """
    warnings: list[str] = []
    device = config.device
    codec = config.codec or ("av1" if device == "gpu" else "h265")
    gpu_name = detect_gpu_name() if device == "gpu" else None
    video_encoder = resolve_video_encoder(device, codec)

    if device == "gpu" and not config.dry_run:
        if not test_nvenc_encoder(ffmpeg, video_encoder):
            if codec == "av1" and test_nvenc_encoder(ffmpeg, "hevc_nvenc"):
                warnings.append(
                    "Encoder GPU 'av1_nvenc' não é suportado nesta placa. "
                    "Usando automaticamente 'hevc_nvenc' (H.265 na GPU)."
                )
                codec = "h265"
                video_encoder = "hevc_nvenc"
            else:
                warnings.append(
                    f"Encoder GPU '{video_encoder}' não está disponível nesta máquina. "
                    "Voltando automaticamente para modo CPU (libx265)."
                )
                device = "cpu"
                if codec == "av1":
                    codec = "h265"
                video_encoder = resolve_video_encoder("cpu", codec)

    preset = resolve_preset(device, config.preset)
    workers = config.workers if (config.workers and config.workers >= 1) else (2 if device == "gpu" else 1)
    cpu_threads = config.threads if config.threads is not None else (4 if device == "gpu" else None)

    env = ExecutionEnvironment(
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        gpu_name=gpu_name,
        device=device,
        codec=codec,
        video_encoder=video_encoder,
        preset=preset,
        workers=workers,
        cpu_threads=cpu_threads,
    )
    return env, warnings
