"""In-process metrics in the Prometheus text format (stdlib only).

Counters and a duration histogram are updated as requests happen; run and patch counts are
read from SQLite when scraped. Labels are low-cardinality on purpose: HTTP routes use the
route template (``/runs/{run_id}``), never the concrete path, and no user input is ever a
label value. State is per process and resets on restart.
"""

import threading
from collections import defaultdict

BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

Labels = tuple[tuple[str, str], ...]


def _fmt(labels: Labels) -> str:
    if not labels:
        return ""
    return "{" + ",".join(f'{k}="{_escape(v)}"' for k, v in labels) + "}"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, dict[Labels, float]] = defaultdict(lambda: defaultdict(float))
        self._help: dict[str, str] = {}
        self._hist: dict[str, list[float]] = {}  # route -> [bucket counts..., sum, count]

    def describe(self, name: str, help_text: str) -> None:
        self._help[name] = help_text

    def inc(self, name: str, amount: float = 1.0, **labels: str) -> None:
        key: Labels = tuple(sorted(labels.items()))
        with self._lock:
            self._counters[name][key] += amount

    def observe_request(self, method: str, route: str, status: int, seconds: float) -> None:
        self.inc("ai_swe_http_requests_total", method=method, route=route, status=str(status))
        with self._lock:
            row = self._hist.setdefault(route, [0.0] * (len(BUCKETS) + 2))
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    row[i] += 1
            row[-2] += seconds
            row[-1] += 1

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._hist.clear()

    def render(self, gauges: dict[str, tuple[str, dict[Labels, float]]] | None = None) -> str:
        """Prometheus exposition text. ``gauges`` maps name -> (help, {labels: value})."""
        lines: list[str] = []
        with self._lock:
            for name in sorted(self._counters):
                lines.append(f"# HELP {name} {self._help.get(name, name)}")
                lines.append(f"# TYPE {name} counter")
                for labels, value in sorted(self._counters[name].items()):
                    lines.append(f"{name}{_fmt(labels)} {value:g}")
            if self._hist:
                name = "ai_swe_http_request_duration_seconds"
                lines.append(f"# HELP {name} HTTP request duration by route template.")
                lines.append(f"# TYPE {name} histogram")
                for route in sorted(self._hist):
                    row = self._hist[route]
                    base: Labels = (("route", route),)
                    for i, bound in enumerate(BUCKETS):
                        lines.append(
                            f"{name}_bucket{_fmt((*base, ('le', f'{bound:g}')))} {row[i]:g}"
                        )
                    lines.append(f"{name}_bucket{_fmt((*base, ('le', '+Inf')))} {row[-1]:g}")
                    lines.append(f"{name}_sum{_fmt(base)} {row[-2]:.6f}")
                    lines.append(f"{name}_count{_fmt(base)} {row[-1]:g}")
        for name, (help_text, series) in sorted((gauges or {}).items()):
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} gauge")
            for labels, value in sorted(series.items()):
                lines.append(f"{name}{_fmt(labels)} {value:g}")
        return "\n".join(lines) + "\n"


metrics = Metrics()
metrics.describe(
    "ai_swe_http_requests_total", "HTTP requests by method, route template and status."
)
metrics.describe("ai_swe_rate_limited_total", "Requests refused with 429 by the rate limiter.")
metrics.describe("ai_swe_auth_failures_total", "Requests refused with 401 or failed logins.")
metrics.describe(
    "ai_swe_sandbox_runs_total",
    "Sandbox test runs by outcome (not run when Docker is unavailable).",
)
