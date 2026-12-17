from __future__ import annotations

from .event import LogEvent
from .severity import Severity
from .sinks.base import BaseSink


class Dispatcher:
    def __init__(self) -> None:
        self._sinks: dict[str, BaseSink] = {}

    def get(self, name: str) -> BaseSink | None:
        return self._sinks.get(name)

    def get_by_type(self, sink_type: str) -> list[BaseSink]:
        sinks: list[BaseSink] = []
        for s in self._sinks.values():
            if type(s).__name__ == sink_type:
                sinks.append(s)

        return sinks

    def add_sink(self, name: str, sink: BaseSink) -> None:
        self._sinks[name] = sink

    def remove_sink(self, name: str) -> None:
        if name in self._sinks:
            del self._sinks[name]

    def dispatch(self, event: LogEvent) -> None:
        for name, sink in list(self._sinks.items()):
            try:
                if sink.accepts(event):
                    sink.write(event)
            except Exception as exc:
                # A failing sink must never reach the caller or starve the other sinks.
                self._report_failure(name, exc)

    def _report_failure(self, name: str, exc: Exception) -> None:
        reported = self.__dict__.setdefault("_reported", set())
        if name in reported:
            return
        reported.add(name)
        try:
            import sys

            if sys.__stderr__ is not None:
                print(f"[UniversalBaker] log sink '{name}' failed: {exc}", file=sys.__stderr__)
        except Exception:
            pass

    def close(self):
        for sink in self._sinks.values():
            try:
                sink.close()
            except Exception:
                pass

    def set_level(self, name: str, level: Severity) -> bool:
        sink = self._sinks.get(name)
        if sink is None:
            return False
        sink.level = Severity(level)
        return True
