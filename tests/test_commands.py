"""Testes unitários dos builders de comandos FFmpeg e parser de CLI."""

from __future__ import annotations

import unittest
from pathlib import Path

from video_compressor.cli.parser import parse_config
from video_compressor.domain.models import ConversionConfig, EncodingPlan, ExecutionEnvironment
from video_compressor.infrastructure.ffmpeg.commands import (
    build_cpu_pass_commands,
    build_gpu_command,
    resolve_preset,
    resolve_video_encoder,
)


class TestFFmpegCommandBuilders(unittest.TestCase):
    def _env(self, device: str = "gpu", codec: str = "av1") -> ExecutionEnvironment:
        return ExecutionEnvironment(
            ffmpeg="ffmpeg",
            ffprobe="ffprobe",
            gpu_name="RTX 4070 SUPER" if device == "gpu" else None,
            device=device,
            codec=codec,
            video_encoder=resolve_video_encoder(device, codec),
            preset=resolve_preset(device, None),
            workers=2 if device == "gpu" else 1,
            cpu_threads=4 if device == "gpu" else None,
        )

    def test_gpu_av1_command_contains_cbr_multipass_and_streams(self) -> None:
        env = self._env("gpu", "av1")
        cfg = ConversionConfig(input_dir=Path("input"), output_dir=Path("output"))
        plan = EncodingPlan(target_mb=158.6, target_tag="auto 1080p", video_bitrate_kbps=708)

        cmd = build_gpu_command(Path("input/ep.mkv"), Path("output/ep.tmp.mkv"), env, cfg, plan)

        self.assertIn("av1_nvenc", cmd)
        self.assertIn("p7", cmd)
        self.assertIn("-rc", cmd)
        self.assertIn("cbr", cmd)
        self.assertIn("fullres", cmd)
        self.assertIn("708k", cmd)
        self.assertIn("-c:s", cmd)
        self.assertIn("-c:t", cmd)
        self.assertIn("-map_chapters", cmd)
        self.assertNotIn("-vf", cmd)  # mantém resolução base

    def test_cpu_h265_two_pass_commands(self) -> None:
        env = self._env("cpu", "h265")
        cfg = ConversionConfig(input_dir=Path("input"), output_dir=Path("output"), max_height=720)
        plan = EncodingPlan(target_mb=114.0, target_tag="auto 720p 0.65x", video_bitrate_kbps=460)

        p1, p2 = build_cpu_pass_commands(Path("input/ep.mkv"), Path("output/ep.tmp.mkv"), env, cfg, plan)

        self.assertIn("libx265", p1)
        self.assertIn("-x265-params", p1)
        self.assertIn("pass=1:stats=x265_2pass.log:log-level=error", p1)
        self.assertIn("pass=2:stats=x265_2pass.log:log-level=error", p2)
        self.assertIn("-vf", p2)
        self.assertIn("-c:s", p2)
        self.assertIn("-c:t", p2)

    def test_cpu_av1_raises_clear_error(self) -> None:
        with self.assertRaises(ValueError):
            resolve_video_encoder("cpu", "av1")

    def test_cli_parser_defaults_and_overrides(self) -> None:
        default_cfg = parse_config([], base_dir=Path("C:/proj"))
        self.assertIsNone(default_cfg.target_mb)
        self.assertEqual(default_cfg.mb_per_min, 6.3)
        self.assertEqual(default_cfg.device, "gpu")
        self.assertTrue(default_cfg.keep_subtitles)
        self.assertTrue(default_cfg.low_priority)
        self.assertFalse(default_cfg.delete_input)

        custom_cfg = parse_config(
            [
                "--target-mb",
                "200",
                "--workers",
                "3",
                "--codec",
                "h265",
                "--watch",
                "--delete-input",
                "--plain",
                "--no-subtitles",
            ],
            base_dir=Path("C:/proj"),
        )
        self.assertEqual(custom_cfg.target_mb, 200.0)
        self.assertEqual(custom_cfg.workers, 3)
        self.assertEqual(custom_cfg.codec, "h265")
        self.assertTrue(custom_cfg.watch)
        self.assertTrue(custom_cfg.delete_input)
        self.assertTrue(custom_cfg.plain)
        self.assertFalse(custom_cfg.keep_subtitles)


if __name__ == "__main__":
    unittest.main()
