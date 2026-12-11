"""Funções puras de formatação de duração, tamanho e percentual de redução."""

from __future__ import annotations

from video_compressor.domain.constants import BYTES_PER_MIB


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_size(num_bytes: int) -> str:
    mib = num_bytes / BYTES_PER_MIB
    if mib >= 1024:
        return f"{mib / 1024:.2f} GB ({mib:.1f} MB)"
    return f"{mib:.1f} MB"


def format_target_mb(target_mb: float) -> str:
    return f"~{target_mb:.0f} MB" if target_mb >= 10 else f"~{target_mb:.1f} MB"


def format_reduction(orig_bytes: int, final_bytes: int) -> str:
    if orig_bytes <= 0:
        return "-"
    pct = (1.0 - (final_bytes / orig_bytes)) * 100.0
    return f"-{pct:.1f}%" if pct >= 0 else f"+{abs(pct):.1f}%"
