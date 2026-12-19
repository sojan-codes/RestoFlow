import json
import logging
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    """Names each part of an event. Adds no request data, which could hold tokens."""

    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if code := getattr(record, "status_code", None):
            entry["status"] = code
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)
