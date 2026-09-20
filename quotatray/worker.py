"""Run blocking / asyncio work off the GUI thread and report back via signals.

Design choice (see the port plan): rather than merging asyncio into the Qt
event loop (qasync), each fetch runs ``asyncio.run()`` in a short-lived daemon
thread. Qt auto-queues cross-thread signal emissions to the receiver's (GUI)
thread, so slots always run on the main thread.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Callable, Coroutine

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class BackgroundTask(QObject):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], Any], parent: QObject | None = None):
        super().__init__(parent)
        self._fn = fn

    def start(self) -> "BackgroundTask":
        threading.Thread(target=self._run, name="quotatray-task", daemon=True).start()
        return self

    def _run(self) -> None:
        try:
            result = self._fn()
        except Exception as e:  # noqa: BLE001 - surfaced to the UI
            log.exception("background task failed")
            self.failed.emit(f"{type(e).__name__}: {e}")
            return
        self.done.emit(result)


def run_coro(factory: Callable[[], Coroutine[Any, Any, Any]], parent: QObject | None = None) -> BackgroundTask:
    """Create (but don't start) a task that runs ``factory()`` in a fresh event loop."""
    return BackgroundTask(lambda: asyncio.run(factory()), parent)
