"""Portable paths shared by source and compiled entry points."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
import tempfile
import atexit
import queue
import uuid
from logging.handlers import QueueHandler, QueueListener

VERSION = "2.0.0.8"
WINDOWS_VERSION = "2.0.0.8"
PRODUCT_NAME = "Display Color Utility"
COMPANY_NAME = "Display Tools"
EXECUTABLE_NAME = "color_profile_helper.exe"
RELEASE_PREFIX = "color-profile-helper"
FILE_DESCRIPTION = "Display Color Calibration Helper"
COPYRIGHT = "Copyright (c) 2026 project contributors"


def compiled_app():
    return "__compiled__" in globals() or bool(getattr(sys, "frozen", False))


def resource_root():
    return Path(__file__).resolve().parent


def data_root():
    return Path(sys.executable).resolve().parent if compiled_app() else resource_root()


def config_path(name="vision.local.json"):
    return data_root()/"config"/name


def initialize_logging():
    from log_records import RecordFormatter
    root = data_root()
    directory = root/"logs"
    directory.mkdir(parents=True, exist_ok=True)
    # Fail clearly on read-only media instead of silently changing settings location.
    with tempfile.TemporaryFile(dir=directory):
        pass
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(directory/"runtime.records", maxBytes=2*1024*1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(RecordFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    trace_logger = logging.getLogger("routine.trace")
    trace_logger.setLevel(logging.INFO)
    trace_logger.propagate = False
    trace_file = RotatingFileHandler(directory/"events.records", maxBytes=8*1024*1024,
                                    backupCount=4, encoding="utf-8")
    trace_file.setFormatter(RecordFormatter("%(message)s"))
    trace_queue = queue.SimpleQueue()
    trace_logger.addHandler(QueueHandler(trace_queue))
    trace_listener = QueueListener(trace_queue, trace_file)
    trace_listener.start()
    atexit.register(trace_listener.stop)
    from routine.diagnostics import trace
    trace("session_start", session=uuid.uuid4().hex, version=VERSION)
    return handler
