"""Append-only imports and bounded local attendance queries."""

from datetime import UTC, date, datetime, timedelta
from itertools import batched
from collections.abc import Iterator
import logging
from threading import RLock
import re
from zoneinfo import ZoneInfo

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError, PyMongoError

from app.application.reporting import HistoryFilter
from app.domain import DailyNote, IdentityConflict, build_daily_report_row, calendar_day_hours
from app.infrastructure.mongo import MongoRecords, prepare_indexes

log = logging.getLogger(__name__)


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
                if not data:
                    return
                ops = []
                for code, name in data:
                    if not isinstance(code, str) or not code.strip():
                        continue
                    clean_name = name if isinstance(name, str) else ""
                    if clean_name.strip():
                        update = {"$set": {
                            "machine_name": clean_name, "device": device, "code": code,
                        }}
                    else:
                        # Preserve any existing non-empty machine_name if the machine returns blank.
                        update = {
                            "$set": {"device": device, "code": code},
                            "$setOnInsert": {"machine_name": ""},
                        }
                    ops.append(UpdateOne({"_id": member(device, code)}, update, upsert=True))
                if ops:
                    self.db.employees.bulk_write(ops, ordered=False)
            elif kind == "punches":
                if not data:
                    return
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

    def all_device_record_counts(self) -> dict[str, tuple[int, int]]:
        """Return stored (employees, punches) counts per device ID in constant queries."""
        try:
            emp_counts = {
                row["_id"]: int(row["n"])
                for row in self.db.employees.aggregate([
                    {"$group": {"_id": "$device", "n": {"$sum": 1}}},
                ])
                if row.get("_id")
            }
            punch_counts = {
                row["_id"]: int(row["n"])
                for row in self.db.punches.aggregate([
                    {"$group": {"_id": "$device_id", "n": {"$sum": 1}}},
                ])
                if row.get("_id")
            }
            return {
                dev_id: (emp_counts.get(dev_id, 0), punch_counts.get(dev_id, 0))
                for dev_id in set(emp_counts) | set(punch_counts)
            }
        except PyMongoError as exc:
            log.warning("Could not aggregate stored device counts (%s)", type(exc).__name__)
            return {}

    def device_record_counts(self, device_id: str) -> tuple[int, int]:
        """Return stored (employees, punches) counts for a device without raising on outage."""
        try:
            employees = self.db.employees.count_documents({"device": device_id})
            punches = self.db.punches.count_documents({"device_id": device_id})
            return employees, punches
        except PyMongoError as exc:
            log.warning("Could not read stored counts for device %s (%s)", device_id, type(exc).__name__)
            return 0, 0

    def record_sync_audit(
        self,
        device_id: str,
        event_type: str,
        message: str,
        details: dict | None = None,
    ) -> None:
        """Persist a non-destructive audit log entry for sync warnings or blocked drops."""
        try:
            self.db.sync_audit.insert_one({
                "device": device_id,
                "event_type": event_type,
                "message": message,
                "details": details or {},
                "recorded_at": datetime.now(UTC),
            })
        except PyMongoError as exc:
            log.warning("Could not write sync audit for device %s (%s)", device_id, type(exc).__name__)

    def profile(self, key, name, department):
        with self.write_lock:
            return self.db.employees.update_one({"_id": key}, {"$set": {
                "local_name": name, "department": department,
            }}).matched_count

    def bulk_department(self, keys: list[str], department: str) -> int:
        with self.write_lock:
            return self.db.employees.update_many(
                {"_id": {"$in": keys}},
                {"$set": {"department": department}},
            ).matched_count

    def departments(self) -> list[str]:
        values = self.db.employees.distinct("department")
        return sorted({v.strip() for v in values if isinstance(v, str) and v.strip()}, key=str.lower)

    @staticmethod
    def employee(row):
        return dict(id=row["_id"], name=row.get("local_name") or row.get("machine_name") or "",
                    department=row.get("department", ""), code=row["code"], device=row["device"])

    def sync_runs(self, device):
        return list(self.db.sync_runs.find({"device": device},
                    {"_id": 0, "finished": 1, "records": 1, "users": 1, "skipped": 1}
                ).sort("finished", -1).limit(12))

    def directory(self, search="", page=0, device="", department=""):
        query = self._employee_filter(search, department)
        if device:
            query["device"] = device
        docs = self.db.employees.find(query).sort("_id").skip(page * 50).limit(51)
        return [self.employee(row) for row in docs]

    @staticmethod
    def _employee_filter(search, department):
        clauses = []
        if search:
            regex = re.compile(re.escape(search), re.I)
            clauses.append({"$or": [{k: regex} for k in ("code", "local_name", "machine_name")]})
        if department == "__unassigned__":
            clauses.append({"$or": [{"department": {"$exists": False}}, {"department": ""}]})
        elif department:
            clauses.append({"department": department})
        if not clauses:
            return {}
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}

    @staticmethod
    def _history_query(criteria: HistoryFilter, *, include_cursor: bool = True) -> tuple[dict, str, list[tuple[str, int]]]:
        query: dict = {}
        if criteria.begin is not None and criteria.finish is not None:
            query["occurred_at"] = {"$gte": criteria.begin, "$lt": criteria.finish}
        if criteria.device:
            query["device_id"] = criteria.device
        if criteria.employee:
            query["member"] = criteria.employee
        if criteria.punch is not None:
            query["raw_punch"] = criteria.punch
        field = "received_at" if criteria.live else "occurred_at"
        order = 1 if criteria.ascending else -1
        if include_cursor and criteria.after and criteria.key:
            op = "$gt" if criteria.ascending else "$lt"
            query["$or"] = [{field: {op: criteria.after}},
                            {field: criteria.after, "_id": {op: criteria.key}}]
            sort = [(field, order), ("_id", order)]
        elif criteria.live:
            sort = [("received_at", order), ("occurred_at", order), ("_id", order)]
        else:
            sort = [(field, order), ("_id", order)]
        return query, field, sort

    def _employee_lookup_stages(self, criteria: HistoryFilter) -> list[dict]:
        person = self._employee_filter(criteria.search, criteria.department)
        predicates = [{"profile": {"$elemMatch": person}}]
        if criteria.search and not criteria.department:
            predicates.append({"employee_code": re.compile(re.escape(criteria.search), re.I)})
        return [
            {"$lookup": {"from": "employees", "localField": "member",
                         "foreignField": "_id", "as": "profile"}},
            {"$match": {"$or": predicates}},
        ]

    def _cursor(self, criteria: HistoryFilter, limit: int):
        query, _, sort = self._history_query(criteria, include_cursor=True)
        projection = {name: 1 for name in ("device_id", "employee_code", "timestamp_raw",
                                           "occurred_at", "received_at", "raw_punch", "raw_status")}
        dedupe_live = criteria.live and not (criteria.after and criteria.key)
        if not dedupe_live and not (criteria.search or criteria.department):
            return self.db.punches.find(query, projection).sort(sort).limit(limit)

        stages = []
        if query:
            stages.append({"$match": query})
        stages.append({"$sort": dict(sort)})
        if dedupe_live:
            # Keep only the latest arrival per enrolled employee on the live feed.
            stages.extend([
                {"$group": {"_id": ["$device_id", "$employee_code"], "doc": {"$first": "$$ROOT"}}},
                {"$replaceRoot": {"newRoot": "$doc"}},
                {"$sort": dict(sort)},
            ])
        if criteria.search or criteria.department:
            # Keep matching IDs on the server. Limit after filtering, including for sparse pages.
            stages.extend(self._employee_lookup_stages(criteria))
        stages.append({"$project": projection})
        if limit:
            stages.append({"$limit": limit})
        return self.db.punches.aggregate(stages)

    def history_counts(self, criteria: HistoryFilter) -> dict[str, int]:
        """Return matching punch total (without cursor offset) and total punches stored in DB."""
        stored_total = self.db.punches.count_documents({}, hint="_id_")
        query, _, _ = self._history_query(criteria, include_cursor=False)
        if not (criteria.search or criteria.department):
            total = self.db.punches.count_documents(query)
        else:
            stages = []
            if query:
                stages.append({"$match": query})
            stages.extend(self._employee_lookup_stages(criteria))
            stages.append({"$count": "n"})
            first = next(self.db.punches.aggregate(stages), None)
            total = int(first["n"]) if first else 0
        return {"total": total, "stored_total": stored_total}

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

    def _effective_day_punches(
        self,
        start: datetime,
        end: datetime,
        *,
        device: str = "",
        employee: str = "",
    ) -> list[tuple[dict, datetime, dict | None]]:
        """Load a bounded interval of punches after applying local time adjustments."""
        projection = {
            "device_id": 1,
            "employee_code": 1,
            "occurred_at": 1,
            "raw_punch": 1,
        }
        punch_query: dict = {"occurred_at": {"$gte": start, "$lt": end}}
        if device:
            punch_query["device_id"] = device
        if employee:
            punch_query["member"] = employee

        punch_docs = {
            doc["_id"]: doc
            for doc in self.db.punches.find(punch_query, projection)
        }

        moved_ids = {
            item["event_id"]
            for item in self.db.punch_adjustments.find(
                {"corrected_at": {"$gte": start, "$lt": end}},
                {"event_id": 1},
            )
            if item.get("event_id") and item["event_id"] not in punch_docs
        }
        if moved_ids:
            extra_query: dict = {"_id": {"$in": list(moved_ids)}}
            if device:
                extra_query["device_id"] = device
            if employee:
                extra_query["member"] = employee
            for doc in self.db.punches.find(extra_query, projection):
                punch_docs[doc["_id"]] = doc

        adjustments = {}
        if punch_docs:
            for item in self.db.punch_adjustments.find(
                {"event_id": {"$in": list(punch_docs)}}
            ).sort("_id", 1):
                adjustments[item["event_id"]] = item

        effective = []
        for event_id, doc in punch_docs.items():
            change = adjustments.get(event_id)
            effective_at = change["corrected_at"] if change else doc["occurred_at"]
            if start <= effective_at < end:
                effective.append((doc, effective_at, change))
        return effective

    def totals(self, start, devices):
        # One bounded reporting day. Counts refer to device enrolments until
        # an organisation explicitly maps identities across machines.
        end = start + timedelta(days=1)
        grouped: dict[tuple[str, str], list[tuple[datetime, str, int | None]]] = {}
        for doc, effective_at, _ in self._effective_day_punches(start, end):
            grouped.setdefault((doc["device_id"], doc["employee_code"]), []).append(
                (effective_at, str(doc["_id"]), doc.get("raw_punch"))
            )

        people = punches = inside = outside = 0
        for (dev_id, _), items in grouped.items():
            people += 1
            punches += len(items)
            if devices.get(dev_id, {}).get("verified_direction"):
                _, _, last_punch = max(items, key=lambda item: (item[0], item[1]))
                inside += last_punch == 0
                outside += last_punch == 1

        employees_count = self.db.employees.count_documents({}, hint="_id_")
        if grouped:
            punched_keys = [member(dev_id, code) for dev_id, code in grouped]
            known = {
                doc["_id"]
                for doc in self.db.employees.find({"_id": {"$in": punched_keys}}, {"_id": 1})
            }
            employees_count += len(set(punched_keys) - known)

        return dict(
            employees=employees_count,
            people=people,
            punches=punches,
            inside=inside if people and inside + outside == people else None,
            outside=outside if people and inside + outside == people else None,
        )

    def dashboard_activity(self, start: datetime, devices: dict) -> dict:
        """Return full-day punch counts, directions, per-device totals, and hourly buckets."""
        end = start + timedelta(days=1)
        tz = start.tzinfo
        total_punches = 0
        corrections = 0
        directions = {"in": 0, "out": 0, "unknown": 0}
        device_counts: dict[str, int] = {}
        hourly = [0] * 24

        for doc, effective_at, change in self._effective_day_punches(start, end):
            total_punches += 1
            if change is not None:
                corrections += 1
            dev_id = doc["device_id"]
            source = devices.get(dev_id, {})
            dev_name = source.get("name", dev_id)
            device_counts[dev_name] = device_counts.get(dev_name, 0) + 1
            if source.get("verified_direction"):
                raw_punch = doc.get("raw_punch")
                if raw_punch == 0:
                    directions["in"] += 1
                elif raw_punch == 1:
                    directions["out"] += 1
                else:
                    directions["unknown"] += 1
            else:
                directions["unknown"] += 1
            local_dt = effective_at.astimezone(tz) if tz is not None else effective_at
            hourly[local_dt.hour] += 1

        return {
            "punches": total_punches,
            "stored_punches": self.db.punches.count_documents({}, hint="_id_"),
            "corrections": corrections,
            "directions": directions,
            "by_device": [
                {"device": name, "count": count}
                for name, count in sorted(device_counts.items(), key=lambda item: (-item[1], item[0].lower()))
            ],
            "hourly": hourly,
        }

    def daily_presence(self, start, devices):
        end = start + timedelta(days=1)
        grouped: dict[str, list[tuple[datetime, str, int | None, str, str]]] = {}
        for doc, effective_at, _ in self._effective_day_punches(start, end):
            dev_id = doc["device_id"]
            code = doc["employee_code"]
            key = member(dev_id, code)
            grouped.setdefault(key, []).append(
                (effective_at, str(doc["_id"]), doc.get("raw_punch"), dev_id, code)
            )

        activity = {}
        for key, items in grouped.items():
            items.sort(key=lambda item: (item[0], item[1]))
            activity[key] = {
                "_id": [items[0][3], items[0][4]],
                "first_at": items[0][0],
                "last_at": items[-1][0],
                "last_punch": items[-1][2],
                "count": len(items),
            }

        employees_by_id = {}
        for emp in self.db.employees.find({}):
            employees_by_id[emp["_id"]] = self.employee(emp)

        all_keys = set(employees_by_id) | set(activity)
        rows = []
        present = inside = outside = absent = 0
        for key in all_keys:
            emp = employees_by_id.get(key)
            act = activity.get(key)
            if emp:
                device_id = emp["device"]
                code = emp["code"]
                name = emp["name"]
                department = emp["department"]
            else:
                device_id, code = act["_id"]
                name = ""
                department = ""
            source = devices.get(device_id, {})
            device_name = source.get("name", device_id)
            verified = bool(source.get("verified_direction"))
            if act:
                present += 1
                last_punch = act.get("last_punch")
                if verified and last_punch == 0:
                    status = "INSIDE"
                    inside += 1
                elif verified and last_punch == 1:
                    status = "OUT"
                    outside += 1
                else:
                    status = "PUNCHED"
                rows.append(dict(
                    id=key, code=code, name=name, department=department,
                    device_id=device_id, device=device_name,
                    first_at=act["first_at"].isoformat(),
                    last_at=act["last_at"].isoformat(),
                    punches=act["count"], status=status,
                ))
            else:
                absent += 1
                rows.append(dict(
                    id=key, code=code, name=name, department=department,
                    device_id=device_id, device=device_name,
                    first_at=None, last_at=None,
                    punches=0, status="ABSENT",
                ))

        order = {"INSIDE": 0, "OUT": 1, "PUNCHED": 2, "ABSENT": 3}
        rows.sort(key=lambda r: (
            order.get(r["status"], 4),
            "" if r["last_at"] is None else r["last_at"],
            (r["name"] or r["code"]).lower(),
        ))
        # Sort present employees by most recent punch first while keeping absent sorted alphabetically.
        present_rows = [r for r in rows if r["status"] != "ABSENT"]
        present_rows.sort(key=lambda r: (r["last_at"] or "", (r["name"] or r["code"]).lower()), reverse=True)
        absent_rows = [r for r in rows if r["status"] == "ABSENT"]
        absent_rows.sort(key=lambda r: ((r["name"] or r["code"]).lower(), r["code"]))

        return {
            "summary": {
                "enrolled": len(all_keys),
                "present": present,
                "inside": inside,
                "outside": outside,
                "absent": absent,
            },
            "rows": present_rows + absent_rows,
        }

    def attendance_calendar(
        self,
        start: datetime,
        end: datetime,
        employee: str,
        devices: dict,
        *,
        current_time: datetime | None = None,
    ) -> dict:
        # A missing day is unclassified. Only a saved note can mark it absent.
        days: dict[str, dict] = {}
        day_punches: dict[str, list[tuple[datetime, int | None]]] = {}
        day_verified: dict[str, bool] = {}

        for doc, at, change in sorted(
            self._effective_day_punches(start, end, employee=employee),
            key=lambda item: (item[1], item[0]["_id"]),
        ):
            local = at.astimezone(start.tzinfo)
            iso_date = local.date().isoformat()
            day = days.setdefault(iso_date, {"punches": []})
            verified = bool(devices.get(doc["device_id"], {}).get("verified_direction"))
            day_verified[iso_date] = verified
            day_punches.setdefault(iso_date, []).append((local, doc.get("raw_punch")))
            day["punches"].append({
                "time": local.strftime("%H:%M:%S"),
                "direction": {0: "IN", 1: "OUT"}.get(doc.get("raw_punch")) if verified else None,
                "corrected": change is not None,
            })

        query = {"member": employee, "date": {"$gte": start.date().isoformat(), "$lt": end.date().isoformat()}}
        for note in self.db.daily_notes.find(query):
            day = days.setdefault(note["date"], {"punches": []})
            day["note"] = {key: note.get(key, "") for key in (
                "attendance_status", "working_hour_status", "remarks", "permission_start", "permission_end"
            )}

        now = current_time or datetime.now(start.tzinfo)
        for iso_date, day in days.items():
            att_status = day.get("note", {}).get("attendance_status", "")
            total_minutes, total_hours = calendar_day_hours(
                day_punches.get(iso_date, ()),
                verified_direction=day_verified.get(iso_date, False),
                attendance_status=att_status,
                current_time=now,
            )
            if total_hours:
                day["total_minutes"] = total_minutes
                day["total_hours"] = total_hours
        return days

    def save_daily_note(
        self,
        report_date: str,
        member_key: str,
        attendance_status: str,
        working_hour_status: str,
        remarks: str,
        permission_start: str = "",
        permission_end: str = "",
    ) -> int:
        with self.write_lock:
            exists = (
                self.db.employees.find_one({"_id": member_key}, {"_id": 1})
                or self.db.punches.find_one({"member": member_key}, {"_id": 1})
            )
            if not exists:
                return 0
            note_id = f"{report_date}:{member_key}"
            self.db.daily_notes.update_one(
                {"_id": note_id},
                {
                    "$set": {
                        "date": report_date,
                        "member": member_key,
                        "attendance_status": attendance_status,
                        "working_hour_status": working_hour_status,
                        "remarks": remarks,
                        "permission_start": permission_start,
                        "permission_end": permission_end,
                        "updated_at": datetime.now(UTC),
                    }
                },
                upsert=True,
            )
            return 1

    def daily_report(
        self,
        start: datetime,
        end: datetime,
        report_date: date,
        timezone: ZoneInfo,
        devices: dict,
        *,
        department: str = "",
        search: str = "",
        device: str = "",
        current_time: datetime | None = None,
    ) -> dict:
        punches_by_member: dict[str, list[tuple[datetime, int | None, str]]] = {}
        for doc, effective_at, _ in self._effective_day_punches(start, end, device=device):
            key = member(doc["device_id"], doc["employee_code"])
            punches_by_member.setdefault(key, []).append(
                (effective_at.astimezone(timezone), doc.get("raw_punch"), str(doc["_id"]))
            )

        emp_query = self._employee_filter(search, department)
        if device:
            emp_query["device"] = device
        employees_by_id = {
            doc["_id"]: self.employee(doc)
            for doc in self.db.employees.find(emp_query)
        }

        missing = [k for k in punches_by_member if k not in employees_by_id]
        if missing and not department:
            known_missing = {
                doc["_id"]
                for doc in self.db.employees.find({"_id": {"$in": missing}}, {"_id": 1})
            }
            for key in missing:
                if key in known_missing or ":" not in key:
                    continue
                dev_id, emp_code = key.split(":", 1)
                if device and dev_id != device:
                    continue
                if search and search.lower() not in emp_code.lower():
                    continue
                employees_by_id[key] = {
                    "id": key,
                    "name": "",
                    "department": "",
                    "code": emp_code,
                    "device": dev_id,
                }

        notes_by_member: dict[str, DailyNote] = {}
        for note_doc in self.db.daily_notes.find({"date": report_date.isoformat()}):
            notes_by_member[note_doc["member"]] = DailyNote(
                attendance_status=note_doc.get("attendance_status", ""),
                working_hour_status=note_doc.get("working_hour_status", ""),
                remarks=note_doc.get("remarks", ""),
                permission_start=note_doc.get("permission_start", ""),
                permission_end=note_doc.get("permission_end", ""),
            )

        rows = []
        for key, emp in employees_by_id.items():
            dev_id = emp["device"]
            source = devices.get(dev_id, {})
            device_name = source.get("name", dev_id)
            verified = bool(source.get("verified_direction"))
            raw_list = punches_by_member.get(key, [])
            raw_list.sort(key=lambda item: (item[0], item[2]))
            ordered_punches = [(moment, punch_code) for moment, punch_code, _ in raw_list]
            rows.append(
                build_daily_report_row(
                    member_id=key,
                    report_date=report_date,
                    code=emp["code"],
                    employee_name=emp["name"],
                    department=emp["department"],
                    device_id=dev_id,
                    device_name=device_name,
                    punches=ordered_punches,
                    verified_direction=verified,
                    note=notes_by_member.get(key),
                    current_time=current_time,
                )
            )

        rows.sort(key=lambda r: (r["employee"].lower(), r["code"].lower(), r["id"]))
        for idx, row in enumerate(rows, start=1):
            row["sno"] = idx

        total = len(rows)
        meets = sum(1 for r in rows if r["band"] == "meets")
        needs_attention = sum(1 for r in rows if r["band"] == "needs_attention")
        exceeds = sum(1 for r in rows if r["band"] == "exceeds")
        complete = sum(1 for r in rows if r["punch_status"] == "Complete")
        incomplete = sum(1 for r in rows if r["punch_status"] == "Incomplete")
        punched = sum(1 for r in rows if r["punch_count"] > 0)
        total_punches = sum(r["punch_count"] for r in rows)
        in_now = sum(1 for r in rows if r["is_in"])
        missed_out = sum(1 for r in rows if r["missed_out"])

        return {
            "date": report_date.isoformat(),
            "display_date": report_date.strftime("%d-%m-%Y"),
            "as_of": current_time.strftime("%H:%M") if current_time is not None else None,
            "summary": {
                "total": total,
                "punched": punched,
                "total_punches": total_punches,
                "in_now": in_now,
                "missed_out": missed_out,
                "absent": total - punched,
                "meets": meets,
                "needs_attention": needs_attention,
                "exceeds": exceeds,
                "complete": complete,
                "incomplete": incomplete,
            },
            "rows": rows,
        }

    def append_adjustment(self, correction):
        with self.write_lock:
            MongoRecords(self.db).append_adjustment(correction)
