"""Unit tests for scripts/scheduler.py."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from tests.helpers import ensure_scripts_on_path

ensure_scripts_on_path()
import scheduler  # noqa: E402


class TestScheduleTimeHelpers(unittest.TestCase):
    def test_parse_schedule_time_valid(self) -> None:
        self.assertEqual(scheduler.parse_schedule_time("01:00"), (1, 0))
        self.assertEqual(scheduler.parse_schedule_time(" 00:00 "), (0, 0))
        self.assertEqual(scheduler.parse_schedule_time("23:59"), (23, 59))
        self.assertEqual(scheduler.parse_schedule_time("9:5"), (9, 5))

    def test_parse_schedule_time_invalid(self) -> None:
        for bad in ("", "0100", "01:02:03", "24:00", "12:60", "-1:00", "ab:cd"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    scheduler.parse_schedule_time(bad)

    def test_next_run_datetime(self) -> None:
        now = datetime(2026, 12, 9, 10, 30, 15)
        self.assertEqual(
            scheduler.next_run_datetime(now, 14, 0),
            datetime(2026, 12, 9, 14, 0, 0),
        )
        self.assertEqual(
            scheduler.next_run_datetime(now, 10, 30),
            datetime(2026, 12, 10, 10, 30, 0),
        )
        exact = datetime(2026, 12, 9, 1, 0, 0)
        self.assertEqual(
            scheduler.next_run_datetime(exact, 1, 0),
            datetime(2026, 12, 10, 1, 0, 0),
        )
        nye = datetime(2026, 12, 31, 23, 45, 0)
        self.assertEqual(
            scheduler.next_run_datetime(nye, 1, 0),
            datetime(2027, 1, 1, 1, 0, 0),
        )


class TestWebServerAndDotfiles(unittest.TestCase):
    def test_serves_regular_files_and_hides_dotfiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "index.html").write_text("hello garmin", encoding="utf-8")
            (tmp_path / ".index.html.tmp").write_text("secret tmp", encoding="utf-8")
            (tmp_path / ".hidden").mkdir()
            (tmp_path / ".hidden" / "file.txt").write_text("hidden", encoding="utf-8")

            server = scheduler.start_web_server(0, directory=tmp)
            try:
                port = server.server_address[1]
                base = f"http://127.0.0.1:{port}"

                with urllib.request.urlopen(f"{base}/index.html", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.read().decode("utf-8"), "hello garmin")

                for hidden_path in ("/.index.html.tmp", "/.index.html.tmp?v=1", "/.hidden/file.txt"):
                    with self.subTest(path=hidden_path):
                        with self.assertRaises(urllib.error.HTTPError) as ctx:
                            urllib.request.urlopen(f"{base}{hidden_path}", timeout=5)
                        self.assertEqual(ctx.exception.code, 404)
                        ctx.exception.close()
            finally:
                server.shutdown()
                server.server_close()


class TestRunBuildAndMain(unittest.TestCase):
    def setUp(self) -> None:
        scheduler.STOP_EVENT.clear()

    def tearDown(self) -> None:
        scheduler.STOP_EVENT.clear()

    def test_run_build_constructs_command_and_returns_exit_code(self) -> None:
        proc = MagicMock()
        proc.poll.return_value = 0
        proc.returncode = 0

        with patch("scheduler.subprocess.Popen", return_value=proc) as popen_mock:
            rc = scheduler.run_build("cz,sk", "all", basecamp=True, with_bounds=True, low_disk=True)

        self.assertEqual(rc, 0)
        cmd = popen_mock.call_args.args[0]
        self.assertIn("/app/scripts/entrypoint.py", cmd)
        self.assertIn("--region", cmd)
        self.assertIn("cz,sk", cmd)
        self.assertIn("--variant", cmd)
        self.assertIn("all", cmd)
        self.assertIn("--refresh", cmd)
        self.assertIn("--continue-on-error", cmd)
        self.assertIn("--basecamp", cmd)
        self.assertIn("--with-bounds", cmd)
        self.assertIn("--low-disk", cmd)

        with patch("scheduler.subprocess.Popen", return_value=proc) as popen_mock2:
            scheduler.run_build("at", "road", basecamp=False, with_bounds=False, low_disk=False)
        self.assertNotIn("--basecamp", popen_mock2.call_args.args[0])
        self.assertNotIn("--with-bounds", popen_mock2.call_args.args[0])
        self.assertNotIn("--low-disk", popen_mock2.call_args.args[0])

    def test_run_build_terminates_and_kills_on_stop_event(self) -> None:
        proc = MagicMock()
        proc.poll.return_value = None
        proc.wait.side_effect = subprocess.TimeoutExpired(cmd="entrypoint", timeout=15)
        scheduler.STOP_EVENT.set()

        with patch("scheduler.subprocess.Popen", return_value=proc):
            rc = scheduler.run_build("cz", "mtb", basecamp=False)

        self.assertEqual(rc, 130)
        proc.terminate.assert_called_once()
        proc.kill.assert_called_once()

    def test_main_runs_on_start_and_shuts_down_server(self) -> None:
        mock_server = MagicMock()

        def stop_after_build(*_args, **_kwargs) -> int:
            scheduler.STOP_EVENT.set()
            return 0

        env = {
            "SCHEDULE_TIME": "02:30",
            "SCHEDULE_REGIONS": "cz,at,czsk",
            "SCHEDULE_VARIANT": "all",
            "SCHEDULE_BASECAMP": "false",
            "SCHEDULE_WITH_BOUNDS": "true",
            "LOW_DISK": "true",
            "RUN_ON_START": "true",
            "WEB_ENABLED": "true",
            "WEB_PORT": "6123",
        }
        with patch.dict(os.environ, env, clear=False), \
             patch("scheduler.signal.signal"), \
             patch("scheduler.write_sharing_page") as web_mock, \
             patch("scheduler.start_web_server", return_value=mock_server) as srv_mock, \
             patch("scheduler.run_build", side_effect=stop_after_build) as build_mock:
            rc = scheduler.main()

        self.assertEqual(rc, 0)
        srv_mock.assert_called_once_with(6123)
        build_mock.assert_called_once_with("cz,at,czsk", "all", False, with_bounds=True, low_disk=True)
        self.assertEqual(web_mock.call_count, 2)
        mock_server.shutdown.assert_called_once()
        mock_server.server_close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
