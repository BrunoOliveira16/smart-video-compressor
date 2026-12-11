"""Testes unitários da camada de domínio (escalonamento de tamanho e cálculo de bitrate)."""

from __future__ import annotations

import unittest
from pathlib import Path

from video_compressor.domain.bitrate import (
    build_encoding_plan,
    calculate_video_bitrate_kbps,
    get_resolution_scale,
    resolve_target_mb,
)
from video_compressor.domain.constants import BYTES_PER_MIB, DEFAULT_MB_PER_MIN
from video_compressor.domain.formatters import format_duration, format_reduction, format_size
from video_compressor.domain.models import ConversionConfig, MediaInfo


class TestResolutionScale(unittest.TestCase):
    def test_standard_resolution_tiers(self) -> None:
        self.assertEqual(get_resolution_scale(3840, 2160, None), (1.75, "4K"))
        self.assertEqual(get_resolution_scale(2560, 1440, None), (1.35, "1440p"))
        self.assertEqual(get_resolution_scale(1920, 1080, None), (1.00, "1080p"))
        self.assertEqual(get_resolution_scale(1920, 800, None), (1.00, "1080p"))  # Cinemascope 1080p
        self.assertEqual(get_resolution_scale(1280, 720, None), (0.65, "720p"))
        self.assertEqual(get_resolution_scale(640, 480, None), (0.45, "SD"))

    def test_max_height_downscale_reduces_tier(self) -> None:
        self.assertEqual(get_resolution_scale(1920, 1080, 720), (0.65, "720p"))
        self.assertEqual(get_resolution_scale(1920, 1080, 480), (0.45, "SD"))


class TestAutoScalingAndBitrate(unittest.TestCase):
    def _make_config(self, **overrides: object) -> ConversionConfig:
        base = dict(input_dir=Path("input"), output_dir=Path("output"))
        base.update(overrides)
        return ConversionConfig(**base)  # type: ignore[arg-type]

    def test_episode_24m_1080p_stays_near_160mb(self) -> None:
        info = MediaInfo(1440, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        plan = build_encoding_plan(info, 1800 * BYTES_PER_MIB, self._make_config(), "gpu")
        self.assertAlmostEqual(plan.target_mb, 158.6, delta=1.5)
        self.assertEqual(plan.target_tag, "auto 1080p")
        self.assertGreaterEqual(plan.video_bitrate_kbps, 700)
        self.assertIsNone(plan.warning)

    def test_special_58m_scales_proportionally_with_same_video_bitrate(self) -> None:
        ep = MediaInfo(1440, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        special = MediaInfo(3480, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        cfg = self._make_config()

        ep_plan = build_encoding_plan(ep, 1800 * BYTES_PER_MIB, cfg, "gpu")
        sp_plan = build_encoding_plan(special, 3000 * BYTES_PER_MIB, cfg, "gpu")

        self.assertAlmostEqual(sp_plan.target_mb, 372.8, delta=2.0)
        self.assertAlmostEqual(ep_plan.video_bitrate_kbps, sp_plan.video_bitrate_kbps, delta=2)

    def test_720p_reduces_size_while_preserving_resolution(self) -> None:
        ep_1080 = MediaInfo(1440, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        ep_720 = MediaInfo(1440, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1280, 720)
        cfg = self._make_config()

        p1080 = build_encoding_plan(ep_1080, 1800 * BYTES_PER_MIB, cfg, "gpu")
        p720 = build_encoding_plan(ep_720, 1000 * BYTES_PER_MIB, cfg, "gpu")

        self.assertLess(p720.target_mb, p1080.target_mb)
        self.assertEqual(p720.target_tag, "auto 720p 0.65x")
        self.assertAlmostEqual(p720.target_mb, 113.7, delta=1.5)

    def test_dual_audio_does_not_steal_video_bitrate(self) -> None:
        single = MediaInfo(1440, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        dual = MediaInfo(1440, 2, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        cfg = self._make_config()

        p_single = build_encoding_plan(single, 1800 * BYTES_PER_MIB, cfg, "gpu")
        p_dual = build_encoding_plan(dual, 1800 * BYTES_PER_MIB, cfg, "gpu")

        self.assertGreater(p_dual.target_mb, p_single.target_mb)
        self.assertAlmostEqual(p_single.video_bitrate_kbps, p_dual.video_bitrate_kbps, delta=2)

    def test_short_clip_with_heavy_subtitles_succeeds(self) -> None:
        clip = MediaInfo(180, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        plan = build_encoding_plan(clip, 300 * BYTES_PER_MIB, self._make_config(), "gpu")
        self.assertGreater(plan.target_mb, 20.0)
        self.assertGreaterEqual(plan.video_bitrate_kbps, 700)

    def test_anti_bloat_cap_for_compact_source(self) -> None:
        info = MediaInfo(1440, 1, 1 * BYTES_PER_MIB, 0, 1920, 1080)
        tmb, tag, note = resolve_target_mb(
            info=info,
            orig_bytes=100 * BYTES_PER_MIB,
            target_mb_fixed=None,
            mb_per_min=DEFAULT_MB_PER_MIN,
            audio_bitrate_kbps=128,
            max_height=None,
            keep_subtitles=True,
            keep_attachments=True,
            device="gpu",
        )
        self.assertAlmostEqual(tmb, 90.0, delta=0.1)
        self.assertEqual(tag, "auto cap 1080p")
        self.assertIsNotNone(note)

    def test_fixed_target_mb_overrides_auto_mode(self) -> None:
        special = MediaInfo(3480, 1, 5 * BYTES_PER_MIB, 2 * BYTES_PER_MIB, 1920, 1080)
        plan = build_encoding_plan(special, 3000 * BYTES_PER_MIB, self._make_config(target_mb=160.0), "gpu")
        self.assertEqual(plan.target_mb, 160.0)
        self.assertEqual(plan.target_tag, "fixo")

    def test_target_smaller_than_attachments_raises(self) -> None:
        info = MediaInfo(1440, 1, 10 * BYTES_PER_MIB, 10 * BYTES_PER_MIB, 1920, 1080)
        with self.assertRaises(ValueError):
            calculate_video_bitrate_kbps(info, 15.0, 128, True, True, "gpu")


class TestFormatters(unittest.TestCase):
    def test_formatters(self) -> None:
        self.assertEqual(format_duration(65), "01:05")
        self.assertEqual(format_duration(3661), "01:01:01")
        self.assertEqual(format_size(160 * BYTES_PER_MIB), "160.0 MB")
        self.assertEqual(format_reduction(1000, 200), "-80.0%")
        self.assertEqual(format_reduction(1000, 1200), "+20.0%")


if __name__ == "__main__":
    unittest.main()
