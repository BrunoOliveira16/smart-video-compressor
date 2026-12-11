"""Builders de comandos FFmpeg para GPU (NVIDIA NVENC) e CPU (2-Pass)."""

from __future__ import annotations

import os
from pathlib import Path

from video_compressor.domain.constants import CPU_PRESET_MAP, GPU_PRESET_MAP
from video_compressor.domain.models import ConversionConfig, EncodingPlan, ExecutionEnvironment


def resolve_video_encoder(device: str, codec: str) -> str:
    if device == "gpu":
        return {"h265": "hevc_nvenc", "av1": "av1_nvenc", "h264": "h264_nvenc"}[codec]
    if codec == "av1":
        raise ValueError("Codec 'av1' requer --device gpu (NVENC). Para CPU use --codec h265 ou h264.")
    return {"h265": "libx265", "h264": "libx264"}[codec]


def resolve_preset(device: str, preset: str | None) -> str:
    if device == "gpu":
        return GPU_PRESET_MAP[preset] if preset else "p7"
    return CPU_PRESET_MAP[preset] if preset else "medium"


def _build_scale_filter(max_height: int | None) -> list[str]:
    if max_height is None:
        return []
    return ["-vf", f"scale=-2:'min({max_height},ih)'"]


def _build_audio_and_mux_args(config: ConversionConfig) -> list[str]:
    audio_encoder = "libopus" if config.audio_codec == "opus" else "aac"
    args = [
        "-map",
        "0:a?",
        "-c:a",
        audio_encoder,
        "-b:a",
        f"{config.audio_bitrate}k",
        "-ac",
        "2",
        "-map_chapters",
        "0",
    ]
    if config.keep_subtitles:
        args.extend(["-map", "0:s?", "-c:s", "copy"])
    if config.keep_attachments:
        args.extend(["-map", "0:t?", "-c:t", "copy"])
    return args


def build_gpu_command(
    input_path: Path,
    temp_output_path: Path,
    env: ExecutionEnvironment,
    config: ConversionConfig,
    plan: EncodingPlan,
) -> list[str]:
    """Monta comando otimizado em GPU NVIDIA NVENC (CBR + multipass fullres + VBV 4s + AQ)."""
    pix_fmt = "p010le" if (config.ten_bit and env.codec in ("h265", "av1")) else "yuv420p"
    bufsize_kbps = max(plan.video_bitrate_kbps * 4, 1000)

    cmd = [
        env.ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        "-hwaccel",
        "auto",
    ]
    if env.cpu_threads and env.cpu_threads > 0:
        cmd.extend(["-threads", str(env.cpu_threads)])

    cmd.extend(["-i", str(input_path.resolve())])
    cmd.extend(
        [
            "-map",
            "0:v:0",
            "-c:v",
            env.video_encoder,
            "-preset",
            env.preset,
            "-tune",
            "hq",
            "-rc",
            "cbr",
            "-multipass",
            "fullres",
            "-b:v",
            f"{plan.video_bitrate_kbps}k",
            "-maxrate",
            f"{plan.video_bitrate_kbps}k",
            "-bufsize",
            f"{bufsize_kbps}k",
            "-spatial-aq",
            "1",
            "-temporal-aq",
            "1",
            "-rc-lookahead",
            "32",
            "-pix_fmt",
            pix_fmt,
            *_build_scale_filter(config.max_height),
            *_build_audio_and_mux_args(config),
            str(temp_output_path.resolve()),
        ]
    )
    return cmd


def build_cpu_pass_commands(
    input_path: Path,
    temp_output_path: Path,
    env: ExecutionEnvironment,
    config: ConversionConfig,
    plan: EncodingPlan,
) -> tuple[list[str], list[str]]:
    """Monta os comandos de 1º e 2º passo do FFmpeg via CPU (`libx265` / `libx264`)."""
    pix_fmt = "yuv420p10le" if (config.ten_bit and env.codec == "h265") else "yuv420p"

    common_input = [
        env.ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-progress",
        "pipe:1",
        "-nostats",
        "-i",
        str(input_path.resolve()),
    ]
    thread_args = ["-threads", str(env.cpu_threads)] if (env.cpu_threads and env.cpu_threads > 0) else []
    video_common = [
        "-map",
        "0:v:0",
        "-c:v",
        env.video_encoder,
        "-b:v",
        f"{plan.video_bitrate_kbps}k",
        "-preset",
        env.preset,
        "-pix_fmt",
        pix_fmt,
        *thread_args,
        *_build_scale_filter(config.max_height),
    ]

    if env.video_encoder == "libx265":
        pools = f":pools={env.cpu_threads}" if (env.cpu_threads and env.cpu_threads > 0) else ""
        pass1_specific = ["-x265-params", f"pass=1:stats=x265_2pass.log:log-level=error{pools}"]
        pass2_specific = ["-x265-params", f"pass=2:stats=x265_2pass.log:log-level=error{pools}"]
    else:
        pass1_specific = ["-pass", "1", "-passlogfile", "x264_2pass"]
        pass2_specific = ["-pass", "2", "-passlogfile", "x264_2pass"]

    pass1_cmd = [
        *common_input,
        *video_common,
        *pass1_specific,
        "-an",
        "-sn",
        "-dn",
        "-f",
        "null",
        os.devnull,
    ]
    pass2_cmd = [
        *common_input,
        *video_common,
        *pass2_specific,
        *_build_audio_and_mux_args(config),
        str(temp_output_path.resolve()),
    ]
    return pass1_cmd, pass2_cmd
