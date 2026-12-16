"""Bounded, process-local reading results keyed by hashed session IDs."""
from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
import json
import re
import threading
import time


_DATE_SCOPE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def profile_fingerprint(profile):
    canonical = json.dumps(profile, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class _CacheEntry:
    payload: bytes
    expires_at: float


@dataclass
class _SessionBucket:
    profile_fp: str
    entries: dict[tuple[str, str], _CacheEntry] = field(default_factory=dict)
    size_bytes: int = 0


class SessionReadingCache:
    def __init__(self, max_sessions=256, max_bytes=32 * 1024 * 1024, default_ttl=86400,
                 max_entry_bytes=2 * 1024 * 1024, clock=time.time):
        self._max_sessions = max_sessions
        self._max_bytes = max_bytes
        self._max_entry_bytes = min(max_bytes, max_entry_bytes)
        self._default_ttl = default_ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, _SessionBucket] = OrderedDict()
        self._inflight: dict[str, set[object]] = {}
        self._total_bytes = 0

    def _remove_session(self, session_id):
        bucket = self._sessions.pop(session_id, None)
        if bucket is not None:
            self._total_bytes -= bucket.size_bytes

    def _remove_entry(self, bucket, key):
        size = len(bucket.entries.pop(key).payload)
        bucket.size_bytes -= size
        self._total_bytes -= size

    def get(self, session_id, profile_fp, endpoint_key, scope_key) -> bytes | None:
        with self._lock:
            bucket = self._sessions.get(session_id)
            if bucket is None:
                return None
            if bucket.profile_fp != profile_fp:
                self._remove_session(session_id)
                return None
            key = (endpoint_key, scope_key)
            entry = bucket.entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= self._clock():
                self._remove_entry(bucket, key)
                if not bucket.entries:
                    self._remove_session(session_id)
                return None
            self._sessions.move_to_end(session_id)
            return entry.payload

    def begin_compute(self, session_id) -> object:
        token = object()
        with self._lock:
            self._inflight.setdefault(session_id, set()).add(token)
        return token

    def end_compute(self, session_id, token) -> None:
        with self._lock:
            tokens = self._inflight.get(session_id)
            if tokens is not None:
                tokens.discard(token)
                if not tokens:
                    del self._inflight[session_id]

    def put(self, session_id, profile_fp, endpoint_key, scope_key, payload: bytes, *,
            token, ttl=None, expires_at=None) -> bool:
        effective_ttl = self._default_ttl if ttl is None else ttl
        with self._lock:
            if token not in self._inflight.get(session_id, ()):
                return False
            now = self._clock()
            deadline = now + effective_ttl
            if expires_at is not None:
                deadline = min(deadline, expires_at)
            if not isinstance(payload, bytes) or len(payload) > self._max_entry_bytes or deadline <= now:
                return False
            bucket = self._sessions.get(session_id)
            if bucket is None or bucket.profile_fp != profile_fp:
                self._remove_session(session_id)
                bucket = self._sessions[session_id] = _SessionBucket(profile_fp)
            previous = next((key for key in bucket.entries if key[0] == endpoint_key), None)
            if previous is not None:
                old_scope = previous[1]
                if old_scope > scope_key and _DATE_SCOPE.fullmatch(old_scope) and _DATE_SCOPE.fullmatch(scope_key):
                    return False
                self._remove_entry(bucket, previous)
            bucket.entries[endpoint_key, scope_key] = _CacheEntry(payload, deadline)
            bucket.size_bytes += len(payload)
            self._total_bytes += len(payload)
            self._sessions.move_to_end(session_id)
            while self._sessions and (len(self._sessions) > self._max_sessions or self._total_bytes > self._max_bytes):
                self._remove_session(next(iter(self._sessions)))
            return session_id in self._sessions

    def invalidate(self, session_id) -> None:
        with self._lock:
            self._remove_session(session_id)
            self._inflight.pop(session_id, None)

    def invalidate_if_profile(self, session_id, expected_profile_fp) -> None:
        with self._lock:
            bucket = self._sessions.get(session_id)
            if bucket is not None and bucket.profile_fp == expected_profile_fp:
                self._remove_session(session_id)

    def purge_expired(self, *, live_check=None) -> int:
        with self._lock:
            snapshot = set(self._sessions)
        dead_ids = snapshot - set(live_check(snapshot)) if live_check is not None and snapshot else set()
        with self._lock:
            removed = 0
            for session_id in dead_ids:
                removed += session_id in self._sessions
                self._remove_session(session_id)
                self._inflight.pop(session_id, None)
            now = self._clock()
            for session_id, bucket in list(self._sessions.items()):
                for key, entry in list(bucket.entries.items()):
                    if entry.expires_at <= now:
                        self._remove_entry(bucket, key)
                        removed += 1
                if not bucket.entries:
                    self._remove_session(session_id)
            return removed

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._inflight.clear()
            self._total_bytes = 0

    def stats(self) -> dict:
        with self._lock:
            return {"sessions": len(self._sessions),
                    "entries": sum(len(bucket.entries) for bucket in self._sessions.values()),
                    "bytes": self._total_bytes}
