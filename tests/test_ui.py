"""Testes unitários do dashboard visual Rich."""

from __future__ import annotations

import io
import time
import unittest

from video_compressor.domain.models import EncodingPlan, LiveMetrics, MediaInfo
from video_compressor.ui.rich_ui import RICH_AVAILABLE, MultiWorkerDashboard

if RICH_AVAILABLE:
    from rich.console import Console


@unittest.skipUnless(RICH_AVAILABLE, "rich não está instalado")
class TestMultiWorkerDashboard(unittest.TestCase):
    def _sample_info(self) -> MediaInfo:
        return MediaInfo(
            duration_seconds=1420.0,
            width=1280,
            height=720,
            audio_streams=1,
            subtitle_bytes=0,
            attachment_bytes=0,
        )

    def _sample_plan(self) -> EncodingPlan:
        return EncodingPlan(target_mb=105.0, target_tag="auto 720p 0.65x", video_bitrate_kbps=460)

    def test_worker_elapsed_timer_resets_cleanly_for_subsequent_file(self) -> None:
        console = Console(file=io.StringIO(), force_terminal=False, width=120)
        dashboard = MultiWorkerDashboard(
            console=console,
            initial_total_files=2,
            num_workers=1,
            device="gpu",
            watch_mode=False,
        )

        # Primeiro arquivo no Worker 1
        dashboard.start_file(
            wid=1,
            file_index=1,
            filename="ep01.mp4",
            orig_bytes=250 * 1024 * 1024,
            info=self._sample_info(),
            plan=self._sample_plan(),
            stage_label="GPU AV1 (NVENC)",
            show_size=True,
        )
        dashboard.update_metrics(1, LiveMetrics(out_seconds=700.0, speed="6.0x", fps="144.0"))
        dashboard.finish_file(1, "OK [1/2] ep01.mp4")

        # Segundo arquivo no mesmo Worker 1: o cronômetro não pode ficar travado em 0:00:00
        dashboard.start_file(
            wid=1,
            file_index=2,
            filename="ep02.mp4",
            orig_bytes=254 * 1024 * 1024,
            info=self._sample_info(),
            plan=self._sample_plan(),
            stage_label="GPU AV1 (NVENC)",
            show_size=True,
        )
        time.sleep(0.05)
        dashboard.update_metrics(1, LiveMetrics(out_seconds=500.0, speed="5.9x", fps="142.0"))

        prog = dashboard.worker_progress[1]
        tid = dashboard.worker_task_ids[1]
        task = prog.tasks[0]
        self.assertEqual(task.id, tid)
        self.assertIsNone(task.stop_time)
        self.assertIsNotNone(task.elapsed)
        assert task.elapsed is not None
        self.assertGreater(task.elapsed, 0.02)

    def test_switch_stage_restarts_elapsed_timer(self) -> None:
        console = Console(file=io.StringIO(), force_terminal=False, width=120)
        dashboard = MultiWorkerDashboard(
            console=console,
            initial_total_files=1,
            num_workers=1,
            device="cpu",
            watch_mode=False,
        )

        dashboard.start_file(
            wid=1,
            file_index=1,
            filename="ep01.mkv",
            orig_bytes=1024 * 1024 * 1024,
            info=self._sample_info(),
            plan=self._sample_plan(),
            stage_label="Passo 1/2",
            show_size=False,
        )
        dashboard.switch_stage(1, "Passo 2/2", 1420.0, show_size=True)
        time.sleep(0.05)

        prog = dashboard.worker_progress[1]
        task = prog.tasks[0]
        self.assertIsNone(task.stop_time)
        self.assertIsNotNone(task.elapsed)
        assert task.elapsed is not None
        self.assertGreater(task.elapsed, 0.02)


if __name__ == "__main__":
    unittest.main()
