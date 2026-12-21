"""MongoDB adapter. The dashboard only receives the query side."""

from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
import logging

from pymongo import DESCENDING, MongoClient, IndexModel
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.write_concern import WriteConcern

from app.application.ports import RecentPunch, StorageUnavailable
from app.config import HOST
from app.domain import IdentityConflict, LocalAdjustment, OriginalPunch

logger = logging.getLogger(__name__)
RECENT_ORDER = [("occurred_at", DESCENDING), ("_id", DESCENDING)]


@contextmanager
def translate_errors():
    try:
        yield
    except PyMongoError as error:
        # Driver messages can include original documents.
        logger.warning("Local storage failure (%s)", type(error).__name__)
        raise StorageUnavailable("Local attendance records unavailable") from None


class MongoHistory:
    def __init__(self, database):
        self._db = database

    def check(self) -> None:
        with translate_errors():
            self._db.command("ping")

    def recent(self, limit: int) -> list[RecentPunch]:
        fields = {"_id": 0, "employee_code": 1, "device_id": 1, "timestamp_raw": 1}
        with translate_errors():
            cursor = self._db.punches.find({}, fields).sort(RECENT_ORDER).limit(limit)
            return [RecentPunch(**row) for row in cursor]


# Reapply additive definitions to repair missing indexes after a restore.
INDEX_VERSIONS = {
    1: {
        "punches": [RECENT_ORDER, *[[(field, 1)] + RECENT_ORDER
                    for field in ("device_id", "member", "raw_punch")],
                    [("received_at", -1), ("_id", -1)]],
        "punch_adjustments": [[("event_id", 1)]],
        "employees": [[("department", 1)]],
        "sync_runs": [[("device", 1), ("finished", -1)]],
    },
    2: {"employees": [[("device", 1), ("_id", 1)]]},
    3: {"punches": [[("received_at", -1), ("occurred_at", -1), ("_id", -1)]]},
    4: {"daily_notes": [[("date", 1), ("member", 1)]]},
}


def prepare_indexes(database) -> None:
    for version, collections in INDEX_VERSIONS.items():
        for name, indexes in collections.items():
            database[name].create_indexes([IndexModel(fields) for fields in indexes])
        logger.info("Verified index definitions version=%d", version)


class MongoRecords:
    """Local inserts only. Never attached to the HTTP application."""

    def __init__(self, database):
        self._originals = database.punches
        self._adjustments = database.punch_adjustments

    def append_original(self, punch: OriginalPunch) -> bool:
        document = {"_id": punch.event_id, **asdict(punch)}
        with translate_errors():
            try:
                self._originals.insert_one({**document, "received_at": datetime.now(UTC)})
            except DuplicateKeyError:
                if self._originals.find_one(document, {"_id": 1}) is None:
                    raise IdentityConflict("Conflicting original punch identity") from None
                return False
        return True

    def append_adjustment(self, adjustment: LocalAdjustment) -> None:
        with translate_errors():
            if not self._originals.find_one({"_id": adjustment.event_id}, {"_id": 1}):
                raise ValueError("Original punch not found")
            self._adjustments.insert_one({**asdict(adjustment), "recorded_at": datetime.now(UTC)})


@contextmanager
def open_database(*, port: int, name: str, timeout_ms: int, pool_size: int):
    with MongoClient(
        HOST, port, directConnection=True, tz_aware=True, connect=False,
        serverSelectionTimeoutMS=timeout_ms, timeoutMS=timeout_ms, maxPoolSize=pool_size,
    ) as client:
        yield client.get_database(name, write_concern=WriteConcern(w=1, j=True))
