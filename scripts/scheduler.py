#!/usr/bin/env python3
"""Daily scheduler daemon for automatic Garmin Cyklo map builds."""

from __future__ import annotations

import functools
import http.server
import os
import signal
import subprocess
import sys
import threading
from datetime import datetime, timedelta

from generate_web import write_sharing_page

STOP_EVENT = threading.Event()


class _ReuseThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True


class _OutputHandler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        # Hide dotfiles (e.g., .index.html.tmp)
        clean_path = self.path.split("?", 1)[0].split("#", 1)[0]
        if any(part.startswith(".") for part in clean_path.split("/") if part):
            self.send_error(404, "Not found")
            return None
        return super().send_head()


def start_web_server(port: int, directory: str = "/output") -> _ReuseThreadingHTTPServer:
    handler = functools.partial(_OutputHandler, directory=directory)
    server = _ReuseThreadingHTTPServer(("0.0.0.0", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"[web] Serving {directory} on http://0.0.0.0:{port}")
    return server


def _handle_signal(signum: int, _frame) -> None:
    print(f"[scheduler] Received signal {signum}, shutting down...")
    STOP_EVENT.set()


def parse_schedule_time(value: str) -> tuple[int, int]:
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid SCHEDULE_TIME '{value}', expected HH:MM")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid SCHEDULE_TIME '{value}', out of range")
    return hour, minute


def next_run_datetime(now: datetime, hour: int, minute: int) -> datetime:
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def run_build(regions: str, variant: str, basecamp: bool, with_bounds: bool = False, low_disk: bool = False) -> int:
    cmd = [
        sys.executable,
        "/app/scripts/entrypoint.py",
        "--region", regions,
        "--variant", variant,
        "--refresh",
        "--continue-on-error",
    ]
    if basecamp:
        cmd.append("--basecamp")
    if with_bounds:
        cmd.append("--with-bounds")
    if low_disk:
        cmd.append("--low-disk")

    started = datetime.now()
    print(f"[scheduler] Starting build at {started.isoformat(timespec='seconds')}: {' '.join(cmd)}")
    proc = subprocess.Popen(cmd)
    while proc.poll() is None:
        if STOP_EVENT.wait(timeout=2.0):
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
            return 130
    finished = datetime.now()
    print(
        f"[scheduler] Build finished at {finished.isoformat(timespec='seconds')} "
        f"(exit={proc.returncode}, duration={finished - started})"
    )
    return proc.returncode


def main() -> int:
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    schedule_time = os.environ.get("SCHEDULE_TIME", "01:00")
    regions = os.environ.get("SCHEDULE_REGIONS", "cz")
    variant = os.environ.get("SCHEDULE_VARIANT", "both")
    basecamp = os.environ.get("SCHEDULE_BASECAMP", "true").lower() in ("1", "true", "yes", "on")
    with_bounds = os.environ.get("SCHEDULE_WITH_BOUNDS", "false").lower() in ("1", "true", "yes", "on")
    low_disk = os.environ.get("LOW_DISK", "false").lower() in ("1", "true", "yes", "on")
    run_on_start = os.environ.get("RUN_ON_START", "false").lower() in ("1", "true", "yes", "on")

    hour, minute = parse_schedule_time(schedule_time)
    print(
        f"[scheduler] Configured daily run at {hour:02d}:{minute:02d} "
        f"(regions={regions}, variant={variant}, basecamp={basecamp}, with_bounds={with_bounds}, low_disk={low_disk}, run_on_start={run_on_start})"
    )

    write_sharing_page(regions=regions)

    web_enabled = os.environ.get("WEB_ENABLED", "true").lower() in ("1", "true", "yes", "on")
    web_port = int(os.environ.get("WEB_PORT", "6000"))
    web_server = start_web_server(web_port) if web_enabled else None

    try:
        if run_on_start and not STOP_EVENT.is_set():
            run_build(regions, variant, basecamp, with_bounds=with_bounds, low_disk=low_disk)
            write_sharing_page(regions=regions)

        while not STOP_EVENT.is_set():
            now = datetime.now()
            target = next_run_datetime(now, hour, minute)
            wait_seconds = max(0.0, (target - now).total_seconds())
            print(f"[scheduler] Next scheduled build at {target.isoformat(timespec='seconds')} (in {wait_seconds / 3600:.2f}h)")
            if STOP_EVENT.wait(timeout=wait_seconds):
                break
            run_build(regions, variant, basecamp, with_bounds=with_bounds, low_disk=low_disk)
            write_sharing_page(regions=regions)
    finally:
        if web_server is not None:
            web_server.shutdown()
            web_server.server_close()

    print("[scheduler] Exited cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
