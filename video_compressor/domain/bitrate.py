"""Regras puras de escalonamento de tamanho por duração/resolução e cálculo de bitrate."""

from __future__ import annotations

from video_compressor.domain.constants import (
    BYTES_PER_MIB,
    CPU_OVERHEAD_FACTOR,
    DEFAULT_AUDIO_BITRATE_KBPS,
    GPU_OVERHEAD_FACTOR,
    MIN_VIDEO_BITRATE_KBPS,
    RESOLUTION_TIERS,
)
from video_compressor.domain.formatters import format_size
from video_compressor.domain.models import ConversionConfig, EncodingPlan, MediaInfo


def get_resolution_scale(
    width: int | None,
    height: int | None,
    max_height: int | None,
) -> tuple[float, str]:
    """Retorna `(fator_de_escala_de_video, rotulo)` conforme a resolução efetiva de saída."""
    if width and height:
        if max_height and max_height < height:
            ratio = max_height / float(height)
            pixels = int(round(width * ratio)) * max_height
        else:
            pixels = width * height
    elif max_height:
        pixels = int(round(max_height * 16.0 / 9.0)) * max_height
    elif height:
        pixels = int(round(height * 16.0 / 9.0)) * height
    else:
        return 1.0, "1080p"

    for min_pixels, scale, label in RESOLUTION_TIERS:
        if pixels >= min_pixels:
            return scale, label

    return 0.45, "SD"


def resolve_target_mb(
    info: MediaInfo,
    orig_bytes: int,
    target_mb_fixed: float | None,
    mb_per_min: float,
    audio_bitrate_kbps: int,
    max_height: int | None,
    keep_subtitles: bool,
    keep_attachments: bool,
    device: str = "gpu",
) -> tuple[float, str, str | None]:
    """
    Calcula o tamanho alvo (em MB) do arquivo:
    - Se `target_mb_fixed` for informado, usa valor fixo.
    - Caso contrário, escala automaticamente por duração, resolução efetiva
      (mantendo a resolução base do vídeo), faixas de áudio e legendas/fontes reais,
      com proteção para não inflar arquivos que já são compactos.
    """
    if target_mb_fixed is not None:
        return target_mb_fixed, "fixo", None

    overhead_factor = GPU_OVERHEAD_FACTOR if device == "gpu" else CPU_OVERHEAD_FACTOR
    duration_min = max(info.duration_seconds / 60.0, 0.05)
    res_scale, res_tier = get_resolution_scale(info.width, info.height, max_height)

    # Separa a parcela de vídeo da parcela de áudio de referência (1x 128 kbps)
    media_usable_per_min = mb_per_min * overhead_factor
    ref_audio_per_min = (DEFAULT_AUDIO_BITRATE_KBPS * 1000.0 * 60.0) / 8.0 / BYTES_PER_MIB
    base_video_usable_per_min = max(0.5, media_usable_per_min - ref_audio_per_min)

    video_usable_mb = duration_min * base_video_usable_per_min * res_scale
    audio_usable_per_min = (audio_bitrate_kbps * 1000.0 * 60.0) / 8.0 / BYTES_PER_MIB
    audio_usable_mb = duration_min * info.audio_streams * audio_usable_per_min

    extra_bytes = 0
    if keep_subtitles:
        extra_bytes += info.subtitle_bytes
    if keep_attachments:
        extra_bytes += info.attachment_bytes
    extra_mb = extra_bytes / BYTES_PER_MIB

    target_mb = (video_usable_mb + audio_usable_mb + extra_mb) / overhead_factor
    tag = f"auto {res_tier}" if res_scale == 1.0 else f"auto {res_tier} {res_scale:.2f}x"
    note: str | None = None

    # Proteção anti-inchaço: evita gerar saída maior que o arquivo original
    orig_mb = orig_bytes / BYTES_PER_MIB
    max_sensible_mb = orig_mb * 0.90
    min_floor_mb = (extra_mb + audio_usable_mb + max(0.25, duration_min * 0.45)) / overhead_factor
    if orig_mb > 0 and target_mb > max_sensible_mb and max_sensible_mb >= min_floor_mb:
        target_mb = max_sensible_mb
        tag = f"auto cap {res_tier}"
        note = (
            f"Original já compacto ({format_size(orig_bytes)}); "
            f"alvo ajustado para ~{target_mb:.1f} MB para evitar aumento de tamanho."
        )

    return target_mb, tag, note


def calculate_video_bitrate_kbps(
    info: MediaInfo,
    target_mb: float,
    audio_bitrate_kbps: int,
    keep_subtitles: bool,
    keep_attachments: bool,
    device: str = "gpu",
) -> tuple[int, str | None]:
    """Calcula o bitrate de vídeo (em kbps) para atingir o tamanho alvo com alta precisão."""
    target_bytes = target_mb * BYTES_PER_MIB
    overhead_factor = GPU_OVERHEAD_FACTOR if device == "gpu" else CPU_OVERHEAD_FACTOR
    usable_bytes = target_bytes * overhead_factor
    if keep_subtitles:
        usable_bytes -= info.subtitle_bytes
    if keep_attachments:
        usable_bytes -= info.attachment_bytes

    if usable_bytes <= 0:
        raise ValueError(
            f"O tamanho alvo ({target_mb:.1f} MB) é menor que o tamanho das legendas/anexos do arquivo."
        )

    total_bitrate_kbps = (usable_bytes * 8.0) / (info.duration_seconds * 1000.0)
    total_audio_kbps = info.audio_streams * audio_bitrate_kbps
    video_bitrate_kbps = int(total_bitrate_kbps - total_audio_kbps)

    warning: str | None = None
    if video_bitrate_kbps < MIN_VIDEO_BITRATE_KBPS:
        warning = (
            f"Bitrate de vídeo calculado muito baixo ({video_bitrate_kbps} kbps). "
            f"Ajustado para o mínimo de {MIN_VIDEO_BITRATE_KBPS} kbps "
            "(considere reduzir --audio-bitrate ou aumentar --mb-per-min / --target-mb)."
        )
        video_bitrate_kbps = MIN_VIDEO_BITRATE_KBPS

    return video_bitrate_kbps, warning


def build_encoding_plan(
    info: MediaInfo,
    orig_bytes: int,
    config: ConversionConfig,
    device: str,
) -> EncodingPlan:
    """Combina o escalonamento de tamanho alvo e o cálculo de bitrate em um `EncodingPlan`."""
    target_mb, target_tag, scale_note = resolve_target_mb(
        info=info,
        orig_bytes=orig_bytes,
        target_mb_fixed=config.target_mb,
        mb_per_min=config.mb_per_min,
        audio_bitrate_kbps=config.audio_bitrate,
        max_height=config.max_height,
        keep_subtitles=config.keep_subtitles,
        keep_attachments=config.keep_attachments,
        device=device,
    )
    video_bitrate_kbps, bitrate_warning = calculate_video_bitrate_kbps(
        info=info,
        target_mb=target_mb,
        audio_bitrate_kbps=config.audio_bitrate,
        keep_subtitles=config.keep_subtitles,
        keep_attachments=config.keep_attachments,
        device=device,
    )
    warning = " | ".join(w for w in (scale_note, bitrate_warning) if w) or None
    return EncodingPlan(
        target_mb=target_mb,
        target_tag=target_tag,
        video_bitrate_kbps=video_bitrate_kbps,
        warning=warning,
    )
