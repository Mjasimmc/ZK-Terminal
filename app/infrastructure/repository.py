"""Append-only imports and bounded local attendance queries."""

from datetime import UTC, datetime, timedelta
from itertools import batched
from collections.abc import Iterator
from threading import RLock
import re

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError

from app.application.reporting import HistoryFilter
from app.domain import IdentityConflict
from app.infrastructure.mongo import MongoRecords, RECENT_ORDER, prepare_indexes


def member(device, code):
    return f"{device}:{code}"


class Repository:
    def __init__(self, db):
        self.db = db
        self.write_lock = RLock()

    def prepare(self) -> None:
        prepare_indexes(self.db)

    def persist(self, device, kind, data):
        with self.write_lock:
            if kind == "employees":
                self.db.employees.bulk_write([
                    UpdateOne({"_id": member(device, code)}, {"$set": {
                        "machine_name": name, "device": device, "code": code,
                    }}, upsert=True) for code, name in data
                ], ordered=False)
            elif kind == "punches":
                received = datetime.now(UTC)
                for row in data:
                    row.update(occurred_at=datetime.fromisoformat(row["occurred_at"]),
                               received_at=received, member=member(device, row["employee_code"]))
                try:
                    self.db.punches.insert_many(data, ordered=False)
                except BulkWriteError as exc:
                    errors = exc.details.get("writeErrors", [])
                    if not errors or exc.details.get("writeConcernErrors") or any(
                            error["code"] != 11000 for error in errors):
                        raise
                    duplicates = {data[e["index"]]["_id"]: data[e["index"]] for e in errors}
                    for stored in self.db.punches.find({"_id": {"$in": list(duplicates)}}):
                        incoming = duplicates.pop(stored["_id"])
                        if any(stored.get(k) != v for k, v in incoming.items()
                               if k not in ("received_at", "member")):
                            raise IdentityConflict("Source identity reused with different data") from None
                    if duplicates:
                        raise IdentityConflict("Duplicate could not be verified") from None
            elif kind == "finish":
                data["finished"] = datetime.now(UTC).isoformat()
                run = self.db.sync_runs.find_one_and_update(
                    {"_id": data["run_id"]}, {"$setOnInsert": dict(data, device=device)},
                    upsert=True, return_document=True,
                )
                return {k: v for k, v in run.items() if k not in ("_id", "device")}
            else:
                raise ValueError("Unknown journal record")

    def profile(self, key, name, department):
        with self.write_lock:
            return self.db.employees.update_one({"_id": key}, {"$set": {
                "local_name": name, "department": department,
            }}).matched_count

    @staticmethod
    def employee(row):
        return dict(id=row["_id"], name=row.get("local_name") or row.get("machine_name") or "",
                    department=row.get("department", ""), code=row["code"], device=row["device"])

    def sync_runs(self, device):
        return list(self.db.sync_runs.find({"device": device},
                    {"_id": 0, "finished": 1, "records": 1, "users": 1, "skipped": 1}
                ).sort("finished", -1).limit(12))

    def directory(self, search="", page=0, device=""):
        query = self._employee_filter(search, "")
        if device:
            query["device"] = device
        docs = self.db.employees.find(query).sort("_id").skip(page * 50).limit(51)
        return [self.employee(row) for row in docs]

    @staticmethod
    def _employee_filter(search, department):
        result = {}
        if search:
            regex = re.compile(re.escape(search), re.I)
            result["$or"] = [{k: regex} for k in ("code", "local_name", "machine_name")]
        if department:
            result["department"] = department
        return result

    def _cursor(self, criteria: HistoryFilter, limit: int):
        query = {}
        if not criteria.live:
            query["occurred_at"] = {"$gte": criteria.begin, "$lt": criteria.finish}
        if criteria.device:
            query["device_id"] = criteria.device
        if criteria.employee:
            query["member"] = criteria.employee
        if criteria.punch is not None:
            query["raw_punch"] = criteria.punch
        field = "received_at" if criteria.live else "occurred_at"
        order = 1 if criteria.ascending else -1
        if criteria.after and criteria.key:
            op = "$gt" if criteria.ascending else "$lt"
            query["$or"] = [{field: {op: criteria.after}},
                            {field: criteria.after, "_id": {op: criteria.key}}]
        sort = [(field, order), ("_id", order)]
        projection = {name: 1 for name in ("device_id", "employee_code", "timestamp_raw",
                                           "occurred_at", "received_at", "raw_punch", "raw_status")}
        if not (criteria.search or criteria.department):
            return self.db.punches.find(query, projection).sort(sort).limit(limit)

        # Keep matching IDs on the server. Limit after filtering, including for sparse pages.
        person = self._employee_filter(criteria.search, criteria.department)
        predicates = [{"profile": {"$elemMatch": person}}]
        if criteria.search and not criteria.department:
            predicates.append({"employee_code": re.compile(re.escape(criteria.search), re.I)})
        stages = [
            {"$match": query}, {"$sort": dict(sort)},
            {"$lookup": {"from": "employees", "localField": "member",
                         "foreignField": "_id", "as": "profile"}},
            {"$match": {"$or": predicates}}, {"$project": projection},
        ]
        if limit:
            stages.append({"$limit": limit})
        return self.db.punches.aggregate(stages)

    def rows(self, criteria: HistoryFilter, devices: dict, limit: int) -> Iterator[dict]:
        cursor = self._cursor(criteria, limit)
        for batch in batched(cursor, 200):
            keys = {member(r["device_id"], r["employee_code"]) for r in batch}
            names = {r["_id"]: self.employee(r) for r in self.db.employees.find({"_id": {"$in": list(keys)}})}
            adjustments = {}
            for item in self.db.punch_adjustments.find({"event_id": {"$in": [r["_id"] for r in batch]}}).sort("_id", 1):
                adjustments[item["event_id"]] = item
            for row in batch:
                key = member(row["device_id"], row["employee_code"])
                person = names.get(key, {})
                source = devices.get(row["device_id"], {})
                direction = None
                if source.get("verified_direction"):
                    direction = {0: "IN", 1: "OUT"}.get(row.get("raw_punch"))
                change = adjustments.get(row["_id"])
                yield dict(id=row["_id"], device_id=row["device_id"], device=source.get("name", row["device_id"]),
                           code=row["employee_code"], member=key, name=person.get("name", ""),
                           department=person.get("department", ""), raw=row["timestamp_raw"],
                           at=row["occurred_at"].isoformat(), received=row.get("received_at", row["occurred_at"]).isoformat(),
                           punch=row.get("raw_punch"), status=row.get("raw_status"), direction=direction,
                           correction=change["corrected_at"].isoformat() if change else None,
                           reason=change.get("reason") if change else None)

    def totals(self, start, devices):
        # One bounded reporting day. Counts refer to device enrolments until
        # an organisation explicitly maps identities across machines.
        cursor = self.db.punches.aggregate([
            {"$match": {"occurred_at": {"$gte": start, "$lt": start + timedelta(days=1)}}},
            {"$sort": dict(RECENT_ORDER)},
            {"$group": {"_id": ["$device_id", "$employee_code"], "n": {"$sum": 1},
                        "last": {"$first": "$raw_punch"}}},
        ])
        people = punches = inside = outside = 0
        for row in cursor:
            people += 1
            punches += row["n"]
            if devices.get(row["_id"][0], {}).get("verified_direction"):
                inside += row.get("last") == 0
                outside += row.get("last") == 1
        return dict(employees=self.db.employees.count_documents({}, hint="_id_"), people=people, punches=punches,
                    inside=inside if people and inside + outside == people else None,
                    outside=outside if people and inside + outside == people else None)

    def append_adjustment(self, correction):
        with self.write_lock:
            MongoRecords(self.db).append_adjustment(correction)
