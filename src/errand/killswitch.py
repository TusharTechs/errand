"""One action stops everything, immediately, mid-run.

Three ways to pull it, all ending in the same place:

* the red button on the live dashboard (POST /kill),
* `errand kill` from any terminal, which creates the STOP file,
* Ctrl-C in the terminal running the agent.

Pulling it cancels the root asyncio task of the run. Cancellation propagates
into whatever is awaiting at that moment: an in-flight model request is
abandoned, a pending browser action is cancelled, a pending approval is
denied. Nothing "finishes first". The browser context is closed and a
`run.killed` event records the step at which the run stopped.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

STOP_FILE = Path(".errand/STOP")


class Killed(Exception):
    """Raised inside the run when the kill switch has been pulled."""


class KillSwitch:
    def __init__(self, stop_file: Path = STOP_FILE) -> None:
        self.stop_file = Path(stop_file)
        self._event = asyncio.Event()
        self.reason: str | None = None
        self.pulled_at: float | None = None
        self._targets: list[asyncio.Task] = []
        self._watcher: asyncio.Task | None = None

    @property
    def pulled(self) -> bool:
        return self._event.is_set()

    def arm(self, root: asyncio.Task) -> None:
        """Register the task tree to cancel and start watching the STOP file.

        The STOP file is sticky: a run that starts while it exists is stopped at once. Only the owner
        clears it (`errand resume`), so a kill issued between runs is never silently forgotten.
        """
        self._targets.append(root)
        self._watcher = asyncio.get_running_loop().create_task(self._watch(), name="killswitch-watch")

    def pull(self, reason: str = "kill switch") -> None:
        if self._event.is_set():
            return
        self.reason = reason
        self.pulled_at = time.time()
        self._event.set()
        for t in self._targets:
            if not t.done():
                t.cancel(msg=f"KILLED: {reason}")

    def check(self) -> None:
        """Cheap synchronous checkpoint for code between awaits."""
        if self._event.is_set():
            raise Killed(self.reason or "kill switch")

    async def _watch(self) -> None:
        while not self._event.is_set():
            if self.stop_file.exists():
                self.pull(f"STOP file {self.stop_file} (clear it with `errand resume`)")
                return
            await asyncio.sleep(0.1)

    def disarm(self) -> None:
        if self._watcher and not self._watcher.done():
            self._watcher.cancel()


def request_stop(stop_file: Path = STOP_FILE, reason: str = "errand kill") -> Path:
    stop_file = Path(stop_file)
    stop_file.parent.mkdir(parents=True, exist_ok=True)
    stop_file.write_text(f"{time.time()} {reason}\n", encoding="utf-8")
    return stop_file


def clear_stop(stop_file: Path = STOP_FILE) -> bool:
    """The owner's explicit resume: remove the STOP file. Returns whether one was there."""
    try:
        Path(stop_file).unlink()
        return True
    except FileNotFoundError:
        return False
