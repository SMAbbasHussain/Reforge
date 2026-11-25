"""In-process counters and timings (docs 21.1).

Reforge does not need a metrics server to be observable: every process keeps
bounded counter and timing series and exposes them as JSON from `/health/metrics`.
Ship that JSON to whatever collector the deployment already runs; correlation
ids on every log line connect the numbers back to a project, workflow or build.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any

MAX_SERIES = 500
MAX_SAMPLES = 1000


class Metrics:
    def __init__(self) -> None:
        self._counters: dict[str, float] = defaultdict(float)
        self._timings: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    @staticmethod
    def _key(name: str, labels: dict[str, object]) -> str:
        if not labels:
            return name
        rendered = ",".join(f"{key}={labels[key]}" for key in sorted(labels))
        return f"{name}{{{rendered}}}"

    def increment(self, name: str, value: float = 1.0, **labels: object) -> None:
        key = self._key(name, labels)
        with self._lock:
            if key in self._counters or len(self._counters) < MAX_SERIES:
                self._counters[key] += value

    def observe(self, name: str, value: float, **labels: object) -> None:
        key = self._key(name, labels)
        with self._lock:
            series = self._timings[key]
            if len(series) < MAX_SAMPLES:
                series.append(float(value))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "counters": dict(sorted(self._counters.items())),
                "timings": {
                    key: {
                        "count": len(values),
                        "avg_ms": round(sum(values) / len(values), 2),
                        "max_ms": round(max(values), 2),
                    }
                    for key, values in sorted(self._timings.items())
                    if values
                },
            }

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._timings.clear()


metrics = Metrics()
