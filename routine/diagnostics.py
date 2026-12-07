"""Decision evidence; JSON encoding only for transitions, disk I/O off-thread."""
import json
import logging
import time

logger = logging.getLogger("routine.trace")


def trace(event, **fields):
    # Diagnostics must never interrupt a key's DOWN/UP cleanup path.
    try:
        if logger.isEnabledFor(logging.INFO):
            logger.info(json.dumps({"event": event, "wall_time": time.time(),
                                    "monotonic": time.monotonic(), **fields}, ensure_ascii=False))
    except Exception:
        pass
