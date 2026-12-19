import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler

from app.config import RUNTIME, Settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "thread": record.threadName,
        })


def configure_logging(settings: Settings) -> None:
    folder = RUNTIME / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(folder / "app.log", maxBytes=settings.log_bytes,
                               backupCount=settings.log_files, encoding="utf-8")
    file.setFormatter(JsonFormatter())
    logging.basicConfig(level=settings.log_level.upper(), handlers=[logging.StreamHandler(), file],
                        format="%(asctime)s %(levelname)s %(name)s %(message)s", force=True)
