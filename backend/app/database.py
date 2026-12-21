import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Any

from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

from backend.app.config import Settings, settings


logger = logging.getLogger(__name__)

SECONDARY_INDEXES: dict[str, tuple[tuple[tuple[str, int], ...], ...]] = {
    "sources": ((("source_type", 1), ("published_at", -1)),),
    "question_mentions": ((("source_type", 1), ("published_at", -1)),),
    "question_groups": ((("rank_score", -1),),),
    "share_of_voice": ((("run_id", 1), ("brand", 1)),),
    "visibility_responses": ((("run_id", 1), ("question_index", 1)),),
    "visibility_runs": ((("started_at", -1),),),
    "pipeline_runs": ((("started_at", -1),),),
    "ingestion_events": ((("fetched_at", -1),),),
}


class DataStore:
    """Small persistence boundary backed by Atlas or an atomic local JSON store."""

    def __init__(self, config: Settings = settings) -> None:
        self.config = config
        self._lock = RLock()
        self._client: MongoClient | None = None
        self._database: Any = None
        self._indexed_collections: set[tuple[str, str]] = set()
        self._local_path = config.data_dir / "local_store.json"

        if config.mongodb_uri:
            self._client = MongoClient(
                config.mongodb_uri,
                serverSelectionTimeoutMS=config.request_timeout_seconds * 1000,
            )
            self._database = self._client[config.mongodb_database]

    def _collection(self, name: str, key: str) -> Any:
        if self._database is None:
            raise RuntimeError("MongoDB collection requested in local storage mode")
        collection = self._database[name]
        index_key = (name, key)
        if index_key not in self._indexed_collections:
            collection.create_index(key, unique=True)
            for fields in SECONDARY_INDEXES.get(name, ()):
                collection.create_index(list(fields))
            self._indexed_collections.add(index_key)
        return collection

    def _load_local(self) -> dict[str, list[dict[str, Any]]]:
        if not self._local_path.exists():
            return {}
        with self._local_path.open("r", encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise ValueError(f"Local data store must contain a JSON object: {self._local_path}")
        return data

    def _save_local(self, data: dict[str, list[dict[str, Any]]]) -> None:
        self._local_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._local_path.parent,
                prefix="local_store_",
                suffix=".tmp",
                delete=False,
            ) as file:
                temporary_path = file.name
                json.dump(data, file, ensure_ascii=False, indent=2)
            os.replace(temporary_path, self._local_path)
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.unlink(temporary_path)

    def get_all(self, collection_name: str) -> list[dict[str, Any]]:
        if self._database is not None:
            return list(self._database[collection_name].find({}, {"_id": 0}))
        with self._lock:
            return list(self._load_local().get(collection_name, []))

    def ping(self) -> None:
        if self._client is None:
            with self._lock:
                self._load_local()
            return
        self._client.admin.command("ping")

    def upsert(self, collection_name: str, key: str, document: dict[str, Any]) -> bool:
        if key not in document:
            raise ValueError(f"Document for {collection_name} is missing key {key!r}")

        if self._database is not None:
            result = self._collection(collection_name, key).replace_one(
                {key: document[key]},
                document,
                upsert=True,
            )
            return result.upserted_id is not None

        with self._lock:
            data = self._load_local()
            records = data.setdefault(collection_name, [])
            for index, existing in enumerate(records):
                if existing.get(key) == document[key]:
                    records[index] = document
                    self._save_local(data)
                    return False
            records.append(document)
            self._save_local(data)
            return True

    def upsert_many(
        self,
        collection_name: str,
        key: str,
        documents: list[dict[str, Any]],
    ) -> int:
        inserted = 0
        if self._database is not None:
            collection = self._collection(collection_name, key)
            for document in documents:
                if key not in document:
                    raise ValueError(f"Document for {collection_name} is missing key {key!r}")
                result = collection.replace_one({key: document[key]}, document, upsert=True)
                inserted += int(result.upserted_id is not None)
            return inserted

        with self._lock:
            data = self._load_local()
            records = data.setdefault(collection_name, [])
            positions = {record.get(key): index for index, record in enumerate(records)}
            for document in documents:
                if key not in document:
                    raise ValueError(f"Document for {collection_name} is missing key {key!r}")
                position = positions.get(document[key])
                if position is None:
                    positions[document[key]] = len(records)
                    records.append(document)
                    inserted += 1
                else:
                    records[position] = document
            self._save_local(data)
        return inserted

    def acquire_pipeline_lock(
        self,
        owner: str,
        *,
        ttl_seconds: int = 1800,
    ) -> bool:
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=ttl_seconds)
        lock_document = {
            "lock_id": "pilgrim_geo_pipeline",
            "owner": owner,
            "expires_at": expires_at.isoformat(),
        }
        if self._database is not None:
            collection = self._collection("pipeline_locks", "lock_id")
            updated = collection.update_one(
                {
                    "lock_id": "pilgrim_geo_pipeline",
                    "expires_at": {"$lt": now.isoformat()},
                },
                {"$set": lock_document},
            )
            if updated.matched_count:
                return True
            try:
                collection.insert_one(lock_document)
            except DuplicateKeyError:
                return False
            return True

        with self._lock:
            data = self._load_local()
            records = data.setdefault("pipeline_locks", [])
            existing = next(
                (
                    record
                    for record in records
                    if record.get("lock_id") == "pilgrim_geo_pipeline"
                ),
                None,
            )
            if existing is not None:
                try:
                    existing_expiry = datetime.fromisoformat(
                        str(existing.get("expires_at", "")).replace("Z", "+00:00")
                    )
                except ValueError:
                    existing_expiry = datetime.min.replace(tzinfo=timezone.utc)
                if existing_expiry >= now:
                    return False
                records.remove(existing)
            records.append(lock_document)
            self._save_local(data)
            return True

    def release_pipeline_lock(self, owner: str) -> bool:
        if self._database is not None:
            collection = self._collection("pipeline_locks", "lock_id")
            result = collection.delete_one(
                {
                    "lock_id": "pilgrim_geo_pipeline",
                    "owner": owner,
                }
            )
            return result.deleted_count == 1

        with self._lock:
            data = self._load_local()
            records = data.setdefault("pipeline_locks", [])
            matching = [
                record
                for record in records
                if record.get("lock_id") == "pilgrim_geo_pipeline"
                and record.get("owner") == owner
            ]
            if not matching:
                return False
            for record in matching:
                records.remove(record)
            self._save_local(data)
            return True

    def close(self) -> None:
        if self._client is not None:
            self._client.close()


_default_store: DataStore | None = None
_default_store_lock = RLock()


def get_store() -> DataStore:
    global _default_store
    with _default_store_lock:
        if _default_store is None:
            _default_store = DataStore()
            logger.info("data_store_initialized", extra={"storage_mode": settings.storage_mode})
        return _default_store


def close_store() -> None:
    global _default_store
    with _default_store_lock:
        store = _default_store
        _default_store = None
    if store is not None:
        store.close()
