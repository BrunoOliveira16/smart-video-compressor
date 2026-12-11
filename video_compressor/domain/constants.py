"""Constantes de domínio e tabelas de mapeamento do conversor."""

from __future__ import annotations

VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {".mkv", ".mp4", ".mov", ".avi", ".webm", ".m4v", ".ts", ".flv"}
)

BYTES_PER_MIB: int = 1024 * 1024
WINDOWS_BELOW_NORMAL_PRIORITY: int = 0x00004000
STABILITY_SECONDS: float = 2.0

DEFAULT_MB_PER_MIN: float = 6.3
DEFAULT_AUDIO_BITRATE_KBPS: int = 128
MIN_VIDEO_BITRATE_KBPS: int = 150

GPU_OVERHEAD_FACTOR: float = 0.95
CPU_OVERHEAD_FACTOR: float = 0.975

# (pixels_minimos, fator_de_escala_video, rotulo) — ordenado do maior para o menor
RESOLUTION_TIERS: tuple[tuple[int, float, str], ...] = (
    (5_000_000, 1.75, "4K"),
    (2_500_000, 1.35, "1440p"),
    (1_400_000, 1.00, "1080p"),
    (600_000, 0.65, "720p"),
    (0, 0.45, "SD"),
)

GPU_PRESET_MAP: dict[str, str] = {
    "ultrafast": "p1",
    "superfast": "p2",
    "veryfast": "p3",
    "faster": "p4",
    "fast": "p5",
    "medium": "p6",
    "slow": "p7",
    "slower": "p7",
    "p1": "p1",
    "p2": "p2",
    "p3": "p3",
    "p4": "p4",
    "p5": "p5",
    "p6": "p6",
    "p7": "p7",
}

CPU_PRESET_MAP: dict[str, str] = {
    "p1": "ultrafast",
    "p2": "superfast",
    "p3": "veryfast",
    "p4": "faster",
    "p5": "fast",
    "p6": "medium",
    "p7": "slow",
    "ultrafast": "ultrafast",
    "superfast": "superfast",
    "veryfast": "veryfast",
    "faster": "faster",
    "fast": "fast",
    "medium": "medium",
    "slow": "slow",
    "slower": "slower",
}
