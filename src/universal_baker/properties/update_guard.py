from __future__ import annotations

from contextlib import contextmanager

_updates_suspended = 0


def updates_suspended() -> bool:
    return _updates_suspended > 0


@contextmanager
def suspend_updates():
    global _updates_suspended

    _updates_suspended += 1

    try:
        yield
    finally:
        _updates_suspended -= 1
