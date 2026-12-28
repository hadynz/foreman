"""Running other programs: one that is cancelled is stopped and reaped, not left behind."""

import asyncio
import gc
import os
import sys

import pytest

from factory.procs import run


def test_a_cancelled_run_stops_its_program_and_leaves_nothing_for_after_the_loop(tmp_path, monkeypatch):
    """A program still running when its task is cancelled used to be left alone. Its transport was then
    collected after the loop closed, and Python printed "Event loop is closed" in whichever test was running."""
    pidfile = tmp_path / "pid"
    left = []
    monkeypatch.setattr(sys, "unraisablehook", left.append)

    async def scenario() -> int:
        task = asyncio.create_task(run(["sh", "-c", f"echo $$ > {pidfile}; exec sleep 30"]))
        while not pidfile.exists() or not pidfile.read_text().strip():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return int(pidfile.read_text())

    pid = asyncio.run(scenario())
    gc.collect()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)  # gone, and no longer a zombie either
    assert left == []
