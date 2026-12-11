"""Parser de linha de comando que produz uma `ConversionConfig` tipada."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from video_compressor.domain.constants import (
    DEFAULT_AUDIO_BITRATE_KBPS,
    DEFAULT_MB_PER_MIN,
    GPU_PRESET_MAP,
)
from video_compressor.domain.models import ConversionConfig


def build_parser(base_dir: Path) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="converter.py",
        description=(
            "Converte vídeos da pasta input/ com escalonamento automático por duração e resolução "
            "(padrão: ~6.3 MB/min @ 1080p) usando GPU NVIDIA (NVENC), 2 workers e fila dinâmica."
        ),
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=base_dir / "input",
        help="Pasta de entrada com os vídeos (padrão: ./input)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=base_dir / "output",
        help="Pasta de saída para os vídeos convertidos (padrão: ./output)",
    )
    parser.add_argument(
        "--mb-per-min",
        type=float,
        default=DEFAULT_MB_PER_MIN,
        help=(
            f"Densidade alvo em MB/min para 1080p no modo automático (padrão: {DEFAULT_MB_PER_MIN}, "
            "gera ~158 MB por episódio de 24 min e escala automaticamente para vídeos menores, "
            "especiais/filmes e outras resoluções mantendo a resolução base)"
        ),
    )
    parser.add_argument(
        "--target-mb",
        type=float,
        default=None,
        help="Tamanho alvo FIXO em MB para todos os arquivos (quando informado, desativa o escalonamento automático)",
    )
    parser.add_argument(
        "--device",
        choices=("gpu", "cpu"),
        default="gpu",
        help="Onde codificar: 'gpu' (NVIDIA NVENC, padrão — muito rápido e silencioso) ou 'cpu' (software 2-pass)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Quantidade de vídeos convertidos simultaneamente (padrão: 2 na GPU, 1 na CPU)",
    )
    parser.add_argument(
        "--codec",
        choices=("av1", "h265", "h264"),
        default=None,
        help="Codec de vídeo: av1 (padrão na GPU RTX 40+), h265 (padrão na CPU / maior compatibilidade) ou h264",
    )
    parser.add_argument(
        "--preset",
        choices=tuple(GPU_PRESET_MAP.keys()),
        default=None,
        help="Qualidade x velocidade: p1..p7 na GPU (padrão: p7) ou fast/medium/slow (mapeados automaticamente)",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=None,
        help="Altura máxima opcional, ex.: 720 para reduzir 1080p -> 720p (padrão: mantém resolução original)",
    )
    parser.add_argument(
        "--audio-codec",
        choices=("aac", "opus"),
        default="aac",
        help="Codec de áudio (padrão: aac; opus oferece ainda mais qualidade em bitrates baixos)",
    )
    parser.add_argument(
        "--audio-bitrate",
        type=int,
        default=DEFAULT_AUDIO_BITRATE_KBPS,
        help=f"Bitrate de áudio por faixa em kbps (padrão: {DEFAULT_AUDIO_BITRATE_KBPS})",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=None,
        help="Limite de threads de CPU por worker (padrão: 4 no modo GPU para manter o PC silencioso; auto na CPU)",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Mantém o script aberto monitorando input/ continuamente (encerre com Ctrl+C)",
    )
    parser.add_argument(
        "--10bit",
        dest="ten_bit",
        action="store_true",
        help="Codifica em 10-bit (h265/av1; reduz banding em animes)",
    )
    parser.add_argument(
        "--no-subtitles",
        action="store_true",
        help="Não copiar faixas de legenda",
    )
    parser.add_argument(
        "--no-attachments",
        action="store_true",
        help="Não copiar anexos/fontes embutidas no MKV",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Sobrescreve arquivos já convertidos na pasta output/",
    )
    parser.add_argument(
        "--delete-input",
        action="store_true",
        help="Exclui o arquivo original da pasta input/ após a conversão ser concluída com sucesso",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Apenas mostra o cálculo de bitrate e os comandos FFmpeg sem converter",
    )
    parser.add_argument(
        "--normal-priority",
        action="store_true",
        help="Usa prioridade normal no Windows em vez de prioridade reduzida (silenciosa)",
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="Usa saída simples de texto sem a interface visual Rich",
    )
    return parser


def parse_config(argv: Sequence[str] | None = None, base_dir: Path | None = None) -> ConversionConfig:
    project_root = base_dir or Path(__file__).resolve().parents[2]
    args = build_parser(project_root).parse_args(argv)
    return ConversionConfig(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        mb_per_min=args.mb_per_min,
        target_mb=args.target_mb,
        device=args.device,
        workers=args.workers,
        codec=args.codec,
        preset=args.preset,
        max_height=args.height,
        audio_codec=args.audio_codec,
        audio_bitrate=args.audio_bitrate,
        threads=args.threads,
        watch=args.watch,
        ten_bit=args.ten_bit,
        keep_subtitles=not args.no_subtitles,
        keep_attachments=not args.no_attachments,
        overwrite=args.overwrite,
        delete_input=args.delete_input,
        dry_run=args.dry_run,
        low_priority=not args.normal_priority,
        plain=args.plain,
    )
