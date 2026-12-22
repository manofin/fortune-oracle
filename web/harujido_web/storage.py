"""Web-only browser sessions. No Telegram store, reading cache, or raw session tokens."""
from collections import OrderedDict
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time

from . import feedback
from .metrics import INVITE_FRIEND_READ, INVITE_READ, PAGE_VIEW, PAGE_VIEWS, TODAY_ACTIONS, TODAY_VIEW, metric_day


INVITE_LIFETIME = 72 * 60 * 60
INVITE_READ_LIMIT = 5
MAX_PENDING_SESSIONS = 4096
SCHEMA_VERSION = 2


def _ensure_v1_schema(db):
    """Ensure the v1 baseline tables exist and upgrade legacy pre-read_count invites."""
    db.execute("CREATE TABLE IF NOT EXISTS web_sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL, profile TEXT)")
    db.execute("""CREATE TABLE IF NOT EXISTS metric_receipts (
        session_id TEXT NOT NULL REFERENCES web_sessions(id) ON DELETE CASCADE,
        day TEXT NOT NULL, event TEXT NOT NULL, view TEXT NOT NULL,
        PRIMARY KEY (session_id, day, event, view))""")
    db.execute("""CREATE TABLE IF NOT EXISTS metric_counts (
        day TEXT NOT NULL, event TEXT NOT NULL, view TEXT NOT NULL, count INTEGER NOT NULL,
        PRIMARY KEY (day, event, view))""")
    db.execute("""CREATE TABLE IF NOT EXISTS compat_invites (
        token_hash TEXT PRIMARY KEY,
        session_id TEXT NOT NULL UNIQUE REFERENCES web_sessions(id) ON DELETE CASCADE,
        expires_at INTEGER NOT NULL,
        read_count INTEGER NOT NULL DEFAULT 0)""")
    if "read_count" not in {row["name"] for row in db.execute("PRAGMA table_info(compat_invites)")}:
        # Past use of unmetered links is unknowable. Retire those links
        # in the same transaction that introduces the lifetime limit.
        db.execute("ALTER TABLE compat_invites ADD COLUMN read_count INTEGER NOT NULL DEFAULT 0")
        db.execute("DELETE FROM compat_invites")
    db.execute("CREATE INDEX IF NOT EXISTS compat_invite_expiry ON compat_invites(expires_at)")


def _migrate_v2_campaign_feedback(db):
    # No user, session or request identifiers. The daily receipt is stored separately.
    db.execute("""CREATE TABLE campaign_feedback (
        day TEXT NOT NULL, campaign TEXT NOT NULL, text TEXT NOT NULL)""")
    db.execute("CREATE INDEX campaign_feedback_day ON campaign_feedback(day)")
    # An insertion-ordered rowid would let readers pair receipts and text by order.
    db.execute("""CREATE TABLE feedback_receipts (
        session_id TEXT NOT NULL REFERENCES web_sessions(id) ON DELETE CASCADE,
        day TEXT NOT NULL, campaign TEXT NOT NULL,
        PRIMARY KEY (session_id, day, campaign)) WITHOUT ROWID""")
    db.execute("CREATE INDEX feedback_receipt_day ON feedback_receipts(day)")


_MIGRATIONS = ((2, _migrate_v2_campaign_feedback),)


class WebStore:
    def __init__(self, path):
        # Requires Gunicorn --workers 1. Threads share these 4,096 pending
        # hashes and expiries in this process. A different worker cannot verify
        # a reservation before the first SQLite write.
        self._pending = OrderedDict()
        self._pending_lock = threading.Lock()
        self._page_view_lock = threading.Lock()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        os.chmod(self.path, 0o600)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(f"Unsupported web store schema version {version} (supported <= {SCHEMA_VERSION})")
            # Re-verify baseline tables and legacy pre-counter upgrades idempotently.
            _ensure_v1_schema(db)
            if version < 1:
                db.execute("PRAGMA user_version = 1")
                version = 1
            for target_version, migrate in _MIGRATIONS:
                if version < target_version:
                    migrate(db)
                    db.execute(f"PRAGMA user_version = {target_version}")
                    version = target_version

    @contextmanager
    def connect(self, *, timeout=5):
        db = sqlite3.connect(self.path, timeout=timeout)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete = ON")
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    @staticmethod
    def _purge_expired(db, today):
        now = int(time.time())
        db.execute("DELETE FROM compat_invites WHERE expires_at <= ?", (now,))
        db.execute("DELETE FROM feedback_receipts WHERE day < ?", (today,))
        db.execute("DELETE FROM campaign_feedback WHERE day < ?", (feedback.first_day(today),))
        return db.execute("DELETE FROM web_sessions WHERE expires <= ?", (now,)).rowcount

    def create(self, lifetime, *, today=None):
        token = secrets.token_hex(32)
        with self.connect() as db:
            self._purge_expired(db, today or metric_day())
            db.execute("INSERT INTO web_sessions(id, expires) VALUES (?, ?)",
                       (self.key(token), int(time.time()) + lifetime))
        return token

    def reserve(self, lifetime):
        """Issue a browser cookie without allocating a SQLite session."""
        token = secrets.token_hex(32)
        with self._pending_lock:
            if len(self._pending) >= MAX_PENDING_SESSIONS:
                self._pending.popitem(last=False)
            self._pending[self.key(token)] = int(time.time()) + lifetime
        return token

    def _pending_expiry(self, key):
        with self._pending_lock:
            expires = self._pending.get(key)
            if expires is not None and expires <= time.time():
                del self._pending[key]
                return None
            return expires

    def persist(self, token, *, today):
        """Consume a server-issued reservation once, even on concurrent first writes."""
        key = self.key(token)
        with self.connect() as db:
            # Wait for SQLite before taking the lock used by readers.
            db.execute("BEGIN IMMEDIATE")
            self._purge_expired(db, today)
            with self._pending_lock:
                expires = self._pending.get(key)
                if expires is None:
                    # Another request may have committed, evicted or deleted it.
                    return db.execute("SELECT 1 FROM web_sessions WHERE id = ? AND expires > ?",
                                      (key, int(time.time()))).fetchone() is not None
                if expires <= time.time():
                    del self._pending[key]
                    return False
                db.execute("INSERT INTO web_sessions(id, expires) VALUES (?, ?)", (key, expires))
                db.commit()
                del self._pending[key]
                return True

    def purge_expired(self, *, today=None):
        with self._pending_lock:
            now = int(time.time())
            for key in [key for key, expires in self._pending.items() if expires <= now]:
                del self._pending[key]
        with self.connect() as db:
            return self._purge_expired(db, today or metric_day())

    def existing_session_ids(self, session_ids):
        ids = list(session_ids)
        live = set()
        if ids:
            with self.connect() as db:
                now = int(time.time())
                for offset in range(0, len(ids), 200):
                    chunk = ids[offset:offset + 200]
                    placeholders = ",".join("?" for _ in chunk)
                    rows = db.execute(
                        f"SELECT id FROM web_sessions WHERE expires > ? AND id IN ({placeholders})",
                        (now, *chunk),
                    )
                    live.update(row["id"] for row in rows)
        return live

    def session_expires(self, token) -> int | None:
        if not token or len(token) != 64:
            return None
        pending = self._pending_expiry(self.key(token))
        if pending is not None:
            return pending
        with self.connect() as db:
            row = db.execute("SELECT expires FROM web_sessions WHERE id = ? AND expires > ?",
                             (self.key(token), int(time.time()))).fetchone()
        return row["expires"] if row is not None else None

    def find(self, token):
        if not token or len(token) != 64:
            return None
        key = self.key(token)
        if self._pending_expiry(key) is not None:
            return {"profile": None, "pending": True}
        with self.connect() as db:
            row = db.execute("SELECT expires, profile FROM web_sessions WHERE id = ?", (key,)).fetchone()
            # An exclusive writer can delay the SELECT across session expiry.
            now = int(time.time())
            if row is not None and row["expires"] <= now:
                # An expired cookie still removes its profile and linked receipts
                # immediately. Live/unknown cookies only read, so a concurrent
                # writer cannot stall all authenticated requests on a no-op DELETE.
                # Startup, creation and periodic cleanup sweep other expired rows.
                db.execute("DELETE FROM web_sessions WHERE id = ? AND expires <= ?", (key, now))
                return None
        return None if row is None else {"profile": json.loads(row["profile"]) if row["profile"] else None}

    def save(self, token, profile, *, only_if_empty=False, expected_profile=None):
        query = "UPDATE web_sessions SET profile = ? WHERE id = ? AND expires > ?"
        params = [json.dumps(profile, ensure_ascii=False), self.key(token), int(time.time())]
        if only_if_empty:
            query += " AND profile IS NULL"
        elif expected_profile is not None:
            # Check the snapshot in the same statement as the replacement.
            query += " AND profile = ?"
            params.append(json.dumps(expected_profile, ensure_ascii=False))
        with self.connect() as db:
            changed = db.execute(query, params).rowcount
            if changed and expected_profile is not None:
                # The previous person's invitation must not resolve to the new profile.
                db.execute("DELETE FROM compat_invites WHERE session_id = ?", (self.key(token),))
        return bool(changed)

    def delete(self, token):
        key = self.key(token)
        with self._pending_lock:
            if self._pending.pop(key, None) is not None:
                return
        with self.connect() as db:
            db.execute("DELETE FROM web_sessions WHERE id = ?", (key,))

    def create_invite(self, session_token):
        """Rotate the owner's one invitation without copying any profile fields."""
        token = secrets.token_urlsafe(24)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            changed = db.execute("""INSERT INTO compat_invites(token_hash, session_id, expires_at)
                SELECT ?, id, ? FROM web_sessions WHERE id = ? AND expires > ? AND profile IS NOT NULL
                ON CONFLICT(session_id) DO UPDATE SET
                    token_hash = excluded.token_hash, expires_at = excluded.expires_at, read_count = 0""",
                (self.key(token), now + INVITE_LIFETIME, self.key(session_token), now)).rowcount
        return token if changed else None

    def has_invite(self, session_token):
        with self.connect() as db:
            row = db.execute("""SELECT min(i.expires_at, s.expires) FROM compat_invites i
                JOIN web_sessions s ON s.id = i.session_id WHERE i.session_id = ? AND i.read_count < ?""",
                (self.key(session_token), INVITE_READ_LIMIT)).fetchone()
        return row is not None and row[0] > int(time.time())

    def revoke_invite(self, session_token):
        with self.connect() as db:
            return bool(db.execute("DELETE FROM compat_invites WHERE session_id = ? AND expires_at > ?",
                                   (self.key(session_token), int(time.time()))).rowcount)

    @classmethod
    def _invite_key(cls, token):
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
            return None
        return cls.key(token)

    def invite_available(self, token, *, reserved=False):
        """Check access. An already reserved read needs only the original, unexpired link."""
        key = self._invite_key(token)
        if key is None:
            return False
        with self.connect() as db:
            row = db.execute("""SELECT min(i.expires_at, s.expires) AS expires_at, i.read_count FROM compat_invites i
                JOIN web_sessions s ON s.id = i.session_id WHERE i.token_hash = ?""",
                (key,)).fetchone()
            if row is None:
                return False
            if row["expires_at"] <= int(time.time()):
                db.execute("DELETE FROM compat_invites WHERE token_hash = ?", (key,))
                return False
            return reserved or row["read_count"] < INVITE_READ_LIMIT

    def consume_invite_read(self, token):
        """Reserve one calculation and load its sender profile under the same writer lock."""
        key = self._invite_key(token)
        if key is None:
            return None
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            changed = db.execute("""UPDATE compat_invites SET read_count = read_count + 1
                WHERE token_hash = ? AND read_count < ? AND expires_at > ?
                AND EXISTS (SELECT 1 FROM web_sessions WHERE id = compat_invites.session_id AND expires > ?)""",
                (key, INVITE_READ_LIMIT, now, now)).rowcount
            if not changed:
                return None
            row = db.execute("""SELECT s.profile FROM web_sessions s
                JOIN compat_invites i ON s.id = i.session_id WHERE i.token_hash = ?""", (key,)).fetchone()
            return json.loads(row["profile"])

    def record_invite_read(self, token, day):
        """Validate a reserved read and record the two counters in one transaction."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            owner = db.execute("""SELECT i.session_id FROM compat_invites i
                JOIN web_sessions s ON s.id = i.session_id
                WHERE i.token_hash = ? AND i.expires_at > ? AND s.expires > ?""",
                (self._invite_key(token), now, now)).fetchone()
            if owner is None:
                return False
            inserted = db.execute("INSERT OR IGNORE INTO metric_receipts VALUES (?, ?, ?, ?)",
                                  (owner["session_id"], day, *INVITE_FRIEND_READ)).rowcount
            if inserted:
                self._increment_count(db, day, *INVITE_FRIEND_READ)
            self._increment_count(db, day, *INVITE_READ)
            return True

    @staticmethod
    def _increment_count(db, day, event, view):
        db.execute("""INSERT INTO metric_counts VALUES (?, ?, ?, 1)
            ON CONFLICT(day, event, view) DO UPDATE SET count = count + 1""", (day, event, view))

    def record_page_view(self, day, view):
        """Increment one daily total without a session or deduplication receipt."""
        if view not in PAGE_VIEWS.values():
            raise ValueError("Unknown public page")
        # Queue page increments locally so the six threads do not compete for
        # SQLite's single writer. Bound the wait for unrelated DB transactions.
        with self._page_view_lock, self.connect(timeout=0.1) as db:
            self._increment_count(db, day, PAGE_VIEW, view)

    def interests(self, token, day):
        """This live session's choices for one KST day. Never read feedback text."""
        with self.connect() as db:
            rows = db.execute("""WITH live AS (
                    SELECT id AS session_id, ? AS day FROM web_sessions WHERE id = ? AND expires > ?
                )
                SELECT event, view FROM live JOIN metric_receipts USING (session_id, day)
                WHERE event IN ('premium_interest', 'product_sample_interest')
                UNION ALL
                SELECT ?, campaign FROM live JOIN feedback_receipts USING (session_id, day)
                ORDER BY event, view""", (day, self.key(token), int(time.time()), feedback.RECEIPT)).fetchall()
        return [(row["event"], row["view"]) for row in rows]

    def record_event(self, token, day, event, view):
        """At most once per browser/day/event/view; late events cannot revive a session.

        Session-linked deduplication receipts expire with the session. Only daily
        counts, with no identifier or arbitrary properties, survive deletion.
        """
        with self.connect() as db:
            key = self.key(token)
            inserted = db.execute("""INSERT OR IGNORE INTO metric_receipts
                SELECT id, ?, ?, ? FROM web_sessions WHERE id = ? AND expires > ?""",
                (day, event, view, key, int(time.time()))).rowcount
            if not inserted:
                return False
            if event == TODAY_VIEW or event in TODAY_ACTIONS:
                # Rendering and a quick action can reach the server in either
                # order. Count the pair when its second receipt is inserted,
                # under the same SQLite writer lock. Never invent a view.
                paired = TODAY_ACTIONS if event == TODAY_VIEW else (TODAY_VIEW,)
                for other in paired:
                    if db.execute("""SELECT 1 FROM metric_receipts
                            WHERE session_id = ? AND day = ? AND event = ? AND view = ?""",
                            (key, day, other, view)).fetchone():
                        action = other if event == TODAY_VIEW else event
                        self._increment_count(db, day, action, view)
            if event not in TODAY_ACTIONS:
                self._increment_count(db, day, event, view)
        return True

    def record_sample_event(self, token, day, event, view, *, feedback_text=None):
        """Serialize the live-session, preview and exclusive-choice checks with the write.

        Feedback gets a receipt but never a metric count or a link from text to session.
        A failed insert rolls the receipt back so that retry is safe.
        """
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # A writer waiting across KST midnight can outlive yesterday's receipts.
            # Resolve the request's clock only after acquiring the lock.
            day = day() if callable(day) else day
            key = self.key(token)
            if db.execute("SELECT 1 FROM web_sessions WHERE id = ? AND expires > ?",
                          (key, int(time.time()))).fetchone() is None:
                return "session_expired"
            if event in ("product_sample_interest", feedback.RECEIPT):
                receipts = {row["event"] for row in db.execute(
                    "SELECT event FROM metric_receipts WHERE session_id = ? AND day = ? AND view = ?",
                    (key, day, view),
                )}
                if "product_sample_viewed" not in receipts:
                    return "sample_not_viewed"
                if db.execute("SELECT 1 FROM feedback_receipts WHERE session_id = ? AND day = ? AND campaign = ?",
                              (key, day, view)).fetchone():
                    return "feedback_already_submitted"
                if event == feedback.RECEIPT:
                    if "product_sample_interest" in receipts:
                        return "interest_already_recorded"
                    db.execute("INSERT INTO feedback_receipts VALUES (?, ?, ?)", (key, day, view))
                    db.execute("INSERT INTO campaign_feedback(day, campaign, text) VALUES (?, ?, ?)",
                               (day, view, feedback_text))
                    return "inserted"
            inserted = db.execute("INSERT OR IGNORE INTO metric_receipts VALUES (?, ?, ?, ?)",
                                  (key, day, event, view)).rowcount
            if not inserted:
                return "duplicate"
            self._increment_count(db, day, event, view)
            return "inserted"
