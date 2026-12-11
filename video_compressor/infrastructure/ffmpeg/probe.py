"""Extração de metadados de vídeo (duração, faixas, resolução e tamanho real de legendas/fontes)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from video_compressor.domain.constants import BYTES_PER_MIB
from video_compressor.domain.models import MediaInfo


def _extract_tag_bytes(tags: dict[str, str]) -> int:
    for key, val in tags.items():
        key_up = key.upper()
        if key_up.startswith("NUMBER_OF_BYTES") or key_up == "DATASIZE":
            try:
                return int(val)
            except ValueError:
                pass
    return 0


def _probe_with_ffprobe(video_path: Path, ffprobe: str) -> MediaInfo | None:
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,width,height:stream_tags=DATASIZE,NUMBER_OF_BYTES,NUMBER_OF_BYTES-eng",
        "-of",
        "json",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        return None

    data = json.loads(result.stdout)
    duration = float(data.get("format", {}).get("duration", 0.0))
    if duration <= 0:
        return None

    streams = data.get("streams", [])
    audio_streams = 0
    subtitle_bytes = 0
    attachment_bytes = 0
    has_subtitles = False
    width = None
    height = None

    for stream in streams:
        codec_type = stream.get("codec_type")
        tags = stream.get("tags") or {}
        if codec_type == "video" and width is None:
            width = stream.get("width")
            height = stream.get("height")
        elif codec_type == "audio":
            audio_streams += 1
        elif codec_type == "subtitle":
            has_subtitles = True
            subtitle_bytes += _extract_tag_bytes(tags)
        elif codec_type == "attachment":
            attachment_bytes += _extract_tag_bytes(tags)

    if has_subtitles and subtitle_bytes == 0:
        subtitle_bytes = 2 * BYTES_PER_MIB

    return MediaInfo(
        duration_seconds=duration,
        audio_streams=max(audio_streams, 0),
        subtitle_bytes=subtitle_bytes,
        attachment_bytes=attachment_bytes,
        width=width,
        height=height,
    )


def _probe_with_ffmpeg(video_path: Path, ffmpeg: str, file_size: int) -> MediaInfo:
    cmd = [ffmpeg, "-hide_banner", "-i", str(video_path)]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    output = result.stderr or ""

    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
    if not match:
        raise RuntimeError(f"Não foi possível detectar a duração de '{video_path.name}'.")

    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), float(match.group(3))
    duration = hours * 3600 + minutes * 60 + seconds

    audio_streams = 0
    has_subtitles = False
    has_attachments = False
    video_bytes = 0
    audio_bytes = 0
    subtitle_bytes = 0
    current_type: str | None = None

    for line in output.splitlines():
        stream_match = re.search(r"Stream #\d+:\d+.*?:\s*(Video|Audio|Subtitle|Attachment):", line)
        if stream_match:
            current_type = stream_match.group(1)
            if current_type == "Audio":
                audio_streams += 1
            elif current_type == "Subtitle":
                has_subtitles = True
            elif current_type == "Attachment":
                has_attachments = True
            continue

        if current_type in ("Video", "Audio", "Subtitle"):
            bytes_match = re.search(r"NUMBER_OF_BYTES[^:]*:\s*(\d+)", line)
            if bytes_match:
                nbytes = int(bytes_match.group(1))
                if current_type == "Video":
                    video_bytes += nbytes
                elif current_type == "Audio":
                    audio_bytes += nbytes
                elif current_type == "Subtitle":
                    subtitle_bytes += nbytes

    if has_subtitles and subtitle_bytes == 0:
        subtitle_bytes = 2 * BYTES_PER_MIB

    if has_attachments:
        if video_bytes > 0 and audio_bytes > 0:
            remainder = file_size - (video_bytes + audio_bytes + subtitle_bytes)
            estimated_attachments = max(0, min(remainder - int(file_size * 0.0005), 50 * BYTES_PER_MIB))
        else:
            estimated_attachments = 3 * BYTES_PER_MIB
    else:
        estimated_attachments = 0

    res_match = re.search(r"Stream #\d+:\d+.*:\s*Video:.*?(\d{3,5})x(\d{3,5})", output)
    width = int(res_match.group(1)) if res_match else None
    height = int(res_match.group(2)) if res_match else None

    return MediaInfo(
        duration_seconds=duration,
        audio_streams=audio_streams,
        subtitle_bytes=subtitle_bytes,
        attachment_bytes=estimated_attachments,
        width=width,
        height=height,
    )


def probe_media(video_path: Path, ffmpeg: str, ffprobe: str | None) -> MediaInfo:
    """Obtém duração, faixas de áudio e tamanho real de legendas e anexos (fontes)."""
    file_size = video_path.stat().st_size
    if ffprobe:
        probed = _probe_with_ffprobe(video_path, ffprobe)
        if probed is not None:
            return probed
    return _probe_with_ffmpeg(video_path, ffmpeg, file_size)
