"""Filesystem watcher: re-index when source files change, so the graph tracks the code."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from .graph import CodeGraph, build
from .parse import discover

DEBOUNCE_SECONDS = 1.5


class RepoWatcher:
    """Polls mtimes rather than using a native watcher: no extra dependency, and a repo of
    a few thousand files costs a few milliseconds per sweep."""

    def __init__(self, root: Path, interval: float = 2.0):
        self.root = root
        self.interval = interval
        self.version = 0
        self.graph: CodeGraph | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._signature = self._snapshot()

    def _snapshot(self) -> dict[str, float]:
        snapshot = {}
        for path in discover(self.root):
            try:
                snapshot[str(path)] = path.stat().st_mtime
            except OSError:
                continue
        return snapshot

    def set_graph(self, graph: CodeGraph):
        with self._lock:
            self.graph = graph

    def current(self) -> CodeGraph:
        with self._lock:
            return self.graph

    def start(self, on_change):
        def loop():
            while not self._stop.wait(self.interval):
                snapshot = self._snapshot()
                if snapshot == self._signature:
                    continue
                self._signature = snapshot
                time.sleep(DEBOUNCE_SECONDS)
                self._signature = self._snapshot()
                try:
                    rebuilt = build(self.root)
                except Exception:
                    continue
                with self._lock:
                    self.graph = rebuilt
                    self.version += 1
                on_change(self.version)

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        return thread

    def stop(self):
        self._stop.set()
