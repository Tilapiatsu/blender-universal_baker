from __future__ import annotations

from pathlib import Path

from .logger import Logger
from .logger.blender import BlenderLoggerRuntime
from .logger.middleware.statistics import StatisticsMiddleware
from .logger.severity import Severity
from .logger.sinks.console import ConsoleSink
from .logger.sinks.file import FileSink
from .logger.sinks.ui.sink import UISink
from .logger_bake_middleware.bake_summary import BakeSummaryMiddleware

LOGGER_NAME = "Universal Baker"
LOG_FILE_NAME = "UniversalBaker.log"

CONSOLE_SINK = "console"
FILE_SINK = "file"
UI_SINK = "ui"

# Used until the preferences are loaded (and for anything logged at import time).
DEFAULT_CONSOLE_LEVEL = Severity.DEBUG
DEFAULT_FILE_LEVEL = Severity.DEBUG
UI_LEVEL = Severity.INFO  # intentionally not exposed to the user
UI_CHANNELS = {"uv_ownership", "bake", "mask", "accumulate", "pack"}

LOG = Logger(LOGGER_NAME)
LOG.dispatcher.add_sink(name=CONSOLE_SINK, sink=ConsoleSink(level=DEFAULT_CONSOLE_LEVEL))
LOG.dispatcher.add_sink(name=FILE_SINK, sink=FileSink(filename=LOG_FILE_NAME, level=DEFAULT_FILE_LEVEL))

ui_sink = UISink(level=UI_LEVEL, channels=UI_CHANNELS)
LOG.dispatcher.add_sink(name=UI_SINK, sink=ui_sink)

LOG.middleware.add(BakeSummaryMiddleware())
LOG.middleware.add(StatisticsMiddleware())

LOG_RUNTIME = BlenderLoggerRuntime(
    logger=LOG,
    ui_sink=ui_sink,
    filter_property_name="ubk_logger_filter",
    space_types={"VIEW_3D"},
)


def apply_log_levels(prefs) -> None:
    """Apply the levels stored in the addon preferences to the live sinks. Never raises."""
    try:
        LOG.set_sink_level(CONSOLE_SINK, Severity[prefs.console_log_level])
        LOG.set_sink_level(FILE_SINK, Severity[prefs.file_log_level])
    except Exception:
        pass


def log_file_path() -> Path | None:
    return getattr(LOG.get_sink(FILE_SINK), "path", None)
