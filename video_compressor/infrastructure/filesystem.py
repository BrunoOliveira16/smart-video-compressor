"""Utilitários de sistema de arquivos para descoberta e leitura segura de vídeos."""

from __future__ import annotations

from pathlib import Path

from video_compressor.domain.constants import VIDEO_EXTENSIONS


def is_valid_input_video(path: Path) -> bool:
    """Verifica se o caminho corresponde a um arquivo de vídeo elegível (ignora `.tmp.mkv`)."""
    return (
        path.is_file()
        and path.suffix.lower() in VIDEO_EXTENSIONS
        and not path.name.lower().endswith(".tmp.mkv")
    )


def list_input_videos(input_dir: Path) -> list[Path]:
    """Lista vídeos elegíveis em ordem alfabética, tolerando erros transitórios de I/O."""
    try:
        return sorted(p for p in input_dir.iterdir() if is_valid_input_video(p))
    except OSError:
        return []


def can_read_file(path: Path) -> bool:
    """Testa abertura em leitura para evitar iniciar arquivos ainda bloqueados por cópia."""
    try:
        with path.open("rb") as fh:
            fh.read(1)
        return True
    except OSError:
        return False
