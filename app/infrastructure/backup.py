"""Portable local BSON archives. Restore only to a fresh standalone database."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from zipfile import ZipFile, ZIP_DEFLATED

from bson import BSON, decode_file_iter

COLLECTIONS = ("punches", "employees", "punch_adjustments", "sync_runs")
OPTIONAL_COLLECTIONS = ("daily_notes",)


def create(repo, directory, retention_days, devices=()):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / datetime.now(UTC).strftime("attendance-%Y%m%d-%H%M%S-%f.zip")
    temporary = path.with_suffix(".partial")
    manifest = {}
    # All local MongoDB writers use the same lock. The device journal stays active.
    with repo.write_lock, ZipFile(temporary, "w", ZIP_DEFLATED, allowZip64=True) as archive:
        for collection in (*COLLECTIONS, *OPTIONAL_COLLECTIONS):
            count = 0
            digest = sha256()
            with archive.open(collection + ".bson", "w", force_zip64=True) as out:
                for row in repo.db[collection].find({}).batch_size(500):
                    data = BSON.encode(row)
                    out.write(data)
                    digest.update(data)
                    count += 1
            manifest[collection] = [count, digest.hexdigest()]
        # Journal.devices deliberately excludes credentials and pending batches.
        registry = json.dumps(list(devices)).encode()
        manifest["devices"] = [len(devices), sha256(registry).hexdigest()]
        archive.writestr("devices.json", registry)
        archive.writestr("manifest.json", json.dumps(manifest))
    verify(temporary)
    temporary.replace(path)
    cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).timestamp()
    for old in directory.glob("attendance-*.zip"):
        if old != path and old.stat().st_mtime < cutoff:
            old.unlink()
    return path.name


def verify(path):
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        if "devices" in manifest:
            if sha256(archive.read("devices.json")).hexdigest() != manifest["devices"][1]:
                raise ValueError("Device manifest mismatch")
        for collection in COLLECTIONS:
            digest = sha256()
            with archive.open(collection + ".bson") as source:
                while data := source.read(65536):
                    digest.update(data)
            if digest.hexdigest() != manifest[collection][1]:
                raise ValueError("Backup verification failed")
        for collection in OPTIONAL_COLLECTIONS:
            if collection not in manifest:
                continue
            digest = sha256()
            with archive.open(collection + ".bson") as source:
                while data := source.read(65536):
                    digest.update(data)
            if digest.hexdigest() != manifest[collection][1]:
                raise ValueError("Backup verification failed")
    return manifest


def restore(path, db):
    from itertools import batched
    if db.list_collection_names():
        raise ValueError("Restore target must be empty")
    manifest = verify(path)
    with ZipFile(path) as archive:
        for collection in (*COLLECTIONS, *(c for c in OPTIONAL_COLLECTIONS if c in manifest)):
            with archive.open(collection + ".bson") as stream:
                for batch in batched(decode_file_iter(stream), 400):
                    db[collection].insert_many(list(batch))
            if db[collection].count_documents({}) != manifest[collection][0]:
                raise ValueError("Restored count mismatch")
        return json.loads(archive.read("devices.json")) if "devices" in manifest else []
