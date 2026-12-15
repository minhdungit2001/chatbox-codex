import json
import sqlite3
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4


class Store:
    def __init__(self, data_dir: Path, on_change=lambda: None):
        self.on_change = on_change
        data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads = data_dir / "uploads"
        self.uploads.mkdir(exist_ok=True)
        self.db = sqlite3.connect(data_dir / "chat.sqlite3")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode = WAL;
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                thread_id TEXT UNIQUE,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS turns (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id),
                prompt TEXT NOT NULL,
                images TEXT NOT NULL,
                items TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL,
                error TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS turns_session ON turns(session_id);
            CREATE TABLE IF NOT EXISTS linked_browsers (
                token_hash TEXT PRIMARY KEY,
                expires_at INTEGER NOT NULL
            );
        """)
        with self.db:
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(sessions)")}
            if "deleting" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN deleting INTEGER NOT NULL DEFAULT 0")
            if "visitor_id" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN visitor_id TEXT")
            if "editor_thread_id" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN editor_thread_id TEXT")
            self.db.execute("CREATE INDEX IF NOT EXISTS sessions_visitor ON sessions(visitor_id)")
            turn_columns = {row["name"] for row in self.db.execute("PRAGMA table_info(turns)")}
            if "reference_path" not in turn_columns:
                self.db.execute("ALTER TABLE turns ADD COLUMN reference_path TEXT")
            if "image_edit" not in turn_columns:
                self.db.execute("ALTER TABLE turns ADD COLUMN image_edit TEXT")
            if "edit_preview" not in turn_columns:
                self.db.execute("ALTER TABLE turns ADD COLUMN edit_preview BLOB")
            if "edit_retry" not in turn_columns:
                self.db.execute("ALTER TABLE turns ADD COLUMN edit_retry TEXT")
            self.db.execute(
                "UPDATE turns SET status = 'interrupted' WHERE status = 'running'"
            )

    def close(self):
        self.db.close()

    def sessions(self, visitor_id: str | None, limit: int = 20, before_time: str = "", before_id: str = ""):
        rows = self.db.execute("""
            SELECT s.id, s.title, s.updated_at, s.deleting,
                EXISTS(SELECT 1 FROM turns t
                    WHERE t.session_id = s.id AND t.status = 'running') AS active
            FROM sessions s WHERE s.visitor_id IS ?
                AND (? = '' OR (s.updated_at, s.id) < (?, ?))
            ORDER BY s.updated_at DESC, s.id DESC LIMIT ?
        """, (visitor_id, before_time, before_time, before_id, limit + 1)).fetchall()
        items = [dict(row, active=bool(row["active"]), deleting=bool(row["deleting"])) for row in rows[:limit]]
        cursor = {"before_time": items[-1]["updated_at"], "before_id": items[-1]["id"]} if len(rows) > limit else None
        return {"items": items, "next": cursor}

    def create_session(self, visitor_id: str | None):
        session_id = uuid4().hex
        with self.db:
            self.db.execute("""
                INSERT INTO sessions (id, title, thread_id, updated_at, visitor_id) VALUES (?, 'Phiên mới', NULL,
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?)
            """, (session_id, visitor_id))
        self.on_change()
        return self.snapshot(session_id)["session"]

    def link_browser(self, token: str, duration: int):
        now = int(time.time())
        with self.db:
            self.db.execute("DELETE FROM linked_browsers WHERE expires_at <= ?", (now,))
            self.db.execute("INSERT INTO linked_browsers VALUES (?, ?)", (
                sha256(token.encode()).hexdigest(), now + duration,
            ))

    def browser_linked(self, token: str) -> bool:
        return self.db.execute("SELECT 1 FROM linked_browsers WHERE token_hash = ? AND expires_at > ?", (
            sha256(token.encode()).hexdigest(), int(time.time()),
        )).fetchone() is not None

    def unlink_browser(self, token: str):
        with self.db:
            self.db.execute("DELETE FROM linked_browsers WHERE token_hash = ?", (sha256(token.encode()).hexdigest(),))
        self.on_change()

    def session(self, session_id):
        return self.db.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()

    def owned_session(self, session_id: str, visitor_id: str | None):
        session = self.session(session_id)
        return session if session is not None and session["visitor_id"] == visitor_id else None

    def session_owners(self) -> dict[str, str | None]:
        return dict(self.db.execute("SELECT id, visitor_id FROM sessions").fetchall())

    def snapshot(self, session_id, limit: int = 20, before: int | None = None):
        session = self.session(session_id)
        if session is None or session["deleting"]:
            return None
        rows = self.db.execute("""
            SELECT rowid AS position, id, prompt, images, items, status, error, created_at, reference_path,
                image_edit, edit_preview IS NOT NULL AS has_edit_preview, edit_retry IS NOT NULL AS can_retry_edit
            FROM turns WHERE session_id = ? AND (? IS NULL OR rowid < ?)
            ORDER BY rowid DESC LIMIT ?
        """, (session_id, before, before, limit + 1)).fetchall()
        return {
            "session": {
                key: session[key] for key in ("id", "title", "updated_at")
            },
            "turns": [
                dict(row, images=json.loads(row["images"]), items=json.loads(row["items"]),
                     image_edit=json.loads(row["image_edit"]) if row["image_edit"] else None,
                     has_edit_preview=bool(row["has_edit_preview"]), can_retry_edit=bool(row["can_retry_edit"]))
                for row in reversed(rows[:limit])
            ],
            "next": {"before": rows[limit - 1]["position"]} if len(rows) > limit else None,
        }

    def bind_thread(self, session_id, thread_id, *, editor: bool = False):
        with self.db:
            statement = ("UPDATE sessions SET editor_thread_id = ? WHERE id = ?" if editor else
                         "UPDATE sessions SET thread_id = ? WHERE id = ?")
            self.db.execute(statement, (thread_id, session_id))

    def mark_deleting(self, session_id: str):
        with self.db:
            self.db.execute("UPDATE sessions SET deleting = 1 WHERE id = ?", (session_id,))
        self.on_change()

    def delete_session(self, session_id: str):
        with self.db:
            self.db.execute("DELETE FROM turns WHERE session_id = ?", (session_id,))
            self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.on_change()

    def session_image_ids(self, session_id: str) -> list[str]:
        rows = self.db.execute(
            "SELECT images FROM turns WHERE session_id = ? ORDER BY rowid", (session_id,)
        )
        return [image["id"] for row in rows for image in json.loads(row["images"])]

    def recent_prompts(self, session_id: str) -> list[str]:
        rows = self.db.execute("""
            SELECT substr(prompt, 1, 1500) FROM turns
            WHERE session_id = ? AND status = 'completed' AND prompt != ''
            ORDER BY rowid DESC LIMIT 3
        """, (session_id,))
        return [row[0] for row in reversed(rows.fetchall())]

    def recent_output_images(self, session_id: str, limit: int = 4) -> list[tuple[str, str | None]]:
        rows = self.db.execute("""
            SELECT json_extract(item.value, '$.path'), json_extract(item.value, '$.source_image')
            FROM turns, json_each(turns.items) AS item
            WHERE session_id = ? AND status = 'completed'
                AND json_extract(item.value, '$.type') = 'output'
                AND json_extract(item.value, '$.editor_rejected_attempt') IS NULL
                AND json_extract(item.value, '$.mime') IN ('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/tiff')
            ORDER BY turns.rowid DESC, item.key DESC LIMIT ?
        """, (session_id, limit))
        return [(path, source) for path, source in rows if path]

    def attachments(self):
        rows = self.db.execute("SELECT session_id, images FROM turns WHERE images != '[]'")
        return [(row["session_id"], image) for row in rows for image in json.loads(row["images"])]

    def attachment(self, session_id: str, image_id: str):
        row = self.db.execute("""
            SELECT image.value FROM turns, json_each(turns.images) AS image
            WHERE session_id = ? AND json_extract(image.value, '$.id') = ? LIMIT 1
        """, (session_id, image_id)).fetchone()
        return json.loads(row[0]) if row else None

    def forget_attachment(self, session_id: str, image_id: str):
        with self.db:
            rows = self.db.execute("SELECT id, images FROM turns WHERE session_id = ?", (session_id,))
            for row in rows:
                images = json.loads(row["images"])
                remaining = [image for image in images if image["id"] != image_id]
                if len(remaining) != len(images):
                    self.db.execute("UPDATE turns SET images = ?, edit_retry = NULL WHERE id = ?",
                                    (json.dumps(remaining), row["id"]))
        self.on_change()

    def edit_preview(self, session_id: str, turn_id: str) -> bytes | None:
        row = self.db.execute(
            "SELECT edit_preview FROM turns WHERE session_id = ? AND id = ?", (session_id, turn_id),
        ).fetchone()
        return row["edit_preview"] if row else None

    def retry_edit(self, session_id: str, turn_id: str):
        return self.db.execute("""
            SELECT prompt, images, reference_path, edit_retry
            FROM turns
            WHERE session_id = ? AND id = ? AND status != 'running' AND edit_retry IS NOT NULL
        """, (session_id, turn_id)).fetchone()

    def forget_edit_previews(self, path: str):
        with self.db:
            result = self.db.execute(
                """UPDATE turns SET edit_preview = NULL, edit_retry = NULL
                   WHERE (edit_preview IS NOT NULL OR edit_retry IS NOT NULL) AND (
                       reference_path = ? OR EXISTS (
                           SELECT 1 FROM json_each(image_edit, '$.donor_paths') WHERE value = ?
                       )
                   )""",
                (path, path),
            )
        if result.rowcount:
            self.on_change()

    def create_turn(self, session_id, prompt, images, reference_path: str | None = None, *,
                    image_edit: dict | None = None, edit_preview: bytes | None = None,
                    edit_retry: str | None = None):
        turn_id = uuid4().hex
        title = " ".join(prompt.split())[:72] or "Tin nhắn có tệp đính kèm"
        with self.db:
            self.db.execute("""
                INSERT INTO turns (id, session_id, prompt, images, status, created_at, reference_path,
                                   image_edit, edit_preview, edit_retry)
                VALUES (?, ?, ?, ?, 'running', strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?, ?, ?, ?)
            """, (turn_id, session_id, prompt, json.dumps(images), reference_path,
                  json.dumps(image_edit) if image_edit else None, edit_preview, edit_retry))
            self.db.execute("""
                UPDATE sessions SET
                    title = CASE WHEN (SELECT COUNT(*) FROM turns WHERE session_id = ?) = 1
                        THEN ? ELSE title END,
                    updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ?
            """, (session_id, title, session_id))
        self.on_change()
        return turn_id

    def update_turn(self, turn_id, items, status="running", error=None, reference_path: str | None = None):
        with self.db:
            self.db.execute("""
                UPDATE turns SET items = ?, status = ?, error = ?,
                    reference_path = coalesce(?, reference_path) WHERE id = ?
            """, (json.dumps(list(items.values()), ensure_ascii=False), status, error, reference_path, turn_id))
        self.on_change()
