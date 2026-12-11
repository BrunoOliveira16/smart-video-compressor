"""Testes unitários do VideoProcessor e travas de segurança de --delete-input."""

from __future__ import annotations

import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

from video_compressor.application.processor import VideoProcessor
from video_compressor.domain.models import (
    ConversionConfig,
    ConversionResult,
    ConversionStatus,
    ExecutionEnvironment,
    MediaInfo,
)
from video_compressor.infrastructure.ffmpeg.runner import ProcessRegistry


class _NullObserver:
    def on_error(self, message: str) -> None: ...
    def on_warning(self, message: str) -> None: ...
    def on_info(self, message: str) -> None: ...
    def on_header(self, env, config, initial_files: int) -> None: ...
    def on_dry_run_file(self, **kwargs) -> None: ...
    def live_session(self, initial_total_files: int, env, config):
        return nullcontext()
    def on_pending_copy_count(self, count: int) -> None: ...
    def on_dynamic_file_added(self, new_total: int, file_index: int, filename: str) -> None: ...
    def on_file_skipped(self, file_index: int, total_files: int, filename: str, output_path: Path) -> None: ...
    def on_file_started(self, **kwargs) -> None: ...
    def on_stage_switched(self, **kwargs) -> None: ...
    def on_metrics(self, worker_id: int, metrics) -> None: ...
    def on_file_finished(self, worker_id: int, total_files: int, result: ConversionResult) -> None: ...
    def on_cancelled(self) -> None: ...
    def on_summary(self, results: list[ConversionResult], total_elapsed: float) -> None: ...


class TestDeleteInputSafety(unittest.TestCase):
    def _env(self) -> ExecutionEnvironment:
        return ExecutionEnvironment(
            ffmpeg="ffmpeg",
            ffprobe="ffprobe",
            gpu_name="RTX 4070 SUPER",
            device="gpu",
            codec="av1",
            video_encoder="av1_nvenc",
            preset="p7",
            workers=2,
            cpu_threads=4,
        )

    def _sample_info(self) -> MediaInfo:
        return MediaInfo(
            duration_seconds=1440.0,
            width=1920,
            height=1080,
            audio_streams=1,
            subtitle_bytes=0,
            attachment_bytes=0,
        )

    def _fake_ffmpeg_write_output(self, payload: bytes = b"converted-mkv-bytes"):
        def _runner(cmd, **kwargs):
            Path(cmd[-1]).write_bytes(payload)

        return _runner

    def test_deletes_input_after_successful_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inp_dir = Path(tmp) / "input"
            out_dir = Path(tmp) / "output"
            inp_dir.mkdir()
            src = inp_dir / "ep01.mp4"
            src.write_bytes(b"original-video-data" * 100)

            cfg = ConversionConfig(input_dir=inp_dir, output_dir=out_dir, delete_input=True)
            processor = VideoProcessor(self._env(), cfg, ProcessRegistry(), _NullObserver())

            with (
                patch("video_compressor.application.processor.probe_media", return_value=self._sample_info()),
                patch(
                    "video_compressor.application.processor.run_ffmpeg_command",
                    side_effect=self._fake_ffmpeg_write_output(),
                ),
            ):
                res = processor.process(src, 1, lambda: 1, worker_id=1)

            self.assertEqual(res.status, ConversionStatus.CONVERTED)
            self.assertTrue(res.input_deleted)
            self.assertEqual(res.detail, "")
            self.assertFalse(src.exists())
            self.assertTrue((out_dir / "ep01.mkv").exists())

    def test_keeps_input_when_flag_is_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inp_dir = Path(tmp) / "input"
            out_dir = Path(tmp) / "output"
            inp_dir.mkdir()
            src = inp_dir / "ep01.mp4"
            src.write_bytes(b"original-video-data" * 100)

            cfg = ConversionConfig(input_dir=inp_dir, output_dir=out_dir, delete_input=False)
            processor = VideoProcessor(self._env(), cfg, ProcessRegistry(), _NullObserver())

            with (
                patch("video_compressor.application.processor.probe_media", return_value=self._sample_info()),
                patch(
                    "video_compressor.application.processor.run_ffmpeg_command",
                    side_effect=self._fake_ffmpeg_write_output(),
                ),
            ):
                res = processor.process(src, 1, lambda: 1, worker_id=1)

            self.assertEqual(res.status, ConversionStatus.CONVERTED)
            self.assertFalse(res.input_deleted)
            self.assertTrue(src.exists())

    def test_never_deletes_input_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inp_dir = Path(tmp) / "input"
            out_dir = Path(tmp) / "output"
            inp_dir.mkdir()
            src = inp_dir / "ep01.mp4"
            src.write_bytes(b"original-video-data" * 100)

            cfg = ConversionConfig(input_dir=inp_dir, output_dir=out_dir, delete_input=True)
            processor = VideoProcessor(self._env(), cfg, ProcessRegistry(), _NullObserver())

            with (
                patch("video_compressor.application.processor.probe_media", return_value=self._sample_info()),
                patch(
                    "video_compressor.application.processor.run_ffmpeg_command",
                    side_effect=RuntimeError("ffmpeg failed"),
                ),
            ):
                res = processor.process(src, 1, lambda: 1, worker_id=1)

            self.assertEqual(res.status, ConversionStatus.ERROR)
            self.assertFalse(res.input_deleted)
            self.assertTrue(src.exists())

    def test_never_deletes_input_on_dry_run_or_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inp_dir = Path(tmp) / "input"
            out_dir = Path(tmp) / "output"
            inp_dir.mkdir()
            out_dir.mkdir()
            src = inp_dir / "ep01.mp4"
            src.write_bytes(b"original-video-data" * 100)

            # Dry-run
            dry_cfg = ConversionConfig(input_dir=inp_dir, output_dir=out_dir, delete_input=True, dry_run=True)
            dry_proc = VideoProcessor(self._env(), dry_cfg, ProcessRegistry(), _NullObserver())
            with patch("video_compressor.application.processor.probe_media", return_value=self._sample_info()):
                dry_res = dry_proc.process(src, 1, lambda: 1, worker_id=1)
            self.assertEqual(dry_res.status, ConversionStatus.SIMULATED)
            self.assertTrue(src.exists())

            # Skip (output já existe sem --overwrite)
            (out_dir / "ep01.mkv").write_bytes(b"existing-output")
            skip_cfg = ConversionConfig(input_dir=inp_dir, output_dir=out_dir, delete_input=True, overwrite=False)
            skip_proc = VideoProcessor(self._env(), skip_cfg, ProcessRegistry(), _NullObserver())
            skip_res = skip_proc.process(src, 1, lambda: 1, worker_id=1)
            self.assertEqual(skip_res.status, ConversionStatus.SKIPPED)
            self.assertTrue(src.exists())

    def test_never_deletes_when_input_and_output_are_the_same_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shared_dir = Path(tmp) / "videos"
            shared_dir.mkdir()
            src = shared_dir / "ep01.mkv"
            src.write_bytes(b"original-mkv-data" * 100)

            cfg = ConversionConfig(input_dir=shared_dir, output_dir=shared_dir, overwrite=True, delete_input=True)
            processor = VideoProcessor(self._env(), cfg, ProcessRegistry(), _NullObserver())

            with (
                patch("video_compressor.application.processor.probe_media", return_value=self._sample_info()),
                patch(
                    "video_compressor.application.processor.run_ffmpeg_command",
                    side_effect=self._fake_ffmpeg_write_output(b"new-converted-mkv"),
                ),
            ):
                res = processor.process(src, 1, lambda: 1, worker_id=1)

            self.assertEqual(res.status, ConversionStatus.CONVERTED)
            self.assertFalse(res.input_deleted)
            self.assertTrue(src.exists())
            self.assertEqual(src.read_bytes(), b"new-converted-mkv")

    def test_unlink_failure_does_not_fail_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inp_dir = Path(tmp) / "input"
            out_dir = Path(tmp) / "output"
            inp_dir.mkdir()
            src = inp_dir / "ep01.mp4"
            src.write_bytes(b"original-video-data" * 100)

            cfg = ConversionConfig(input_dir=inp_dir, output_dir=out_dir, delete_input=True)
            processor = VideoProcessor(self._env(), cfg, ProcessRegistry(), _NullObserver())

            with (
                patch("video_compressor.application.processor.probe_media", return_value=self._sample_info()),
                patch(
                    "video_compressor.application.processor.run_ffmpeg_command",
                    side_effect=self._fake_ffmpeg_write_output(),
                ),
                patch.object(Path, "unlink", side_effect=PermissionError("em uso")),
            ):
                res = processor.process(src, 1, lambda: 1, worker_id=1)

            self.assertEqual(res.status, ConversionStatus.CONVERTED)
            self.assertFalse(res.input_deleted)
            self.assertIn("falha ao remover origem", res.detail)
            self.assertTrue((out_dir / "ep01.mkv").exists())


if __name__ == "__main__":
    unittest.main()
