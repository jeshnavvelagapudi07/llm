from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

DEFAULT_PREFERENCES: dict[str, object] = {
    "language": "auto",
    "web_search": "auto",
    "persona": "default",
    "custom_instructions": "",
    "theme": "system",
    "ui_language": "auto",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _loads(value: str | None, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS clients (
                    client_id TEXT PRIMARY KEY,
                    preferences_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_client
                    ON conversations(client_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    sources_json TEXT NOT NULL DEFAULT '[]',
                    tools_json TEXT NOT NULL DEFAULT '[]',
                    images_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conversation
                    ON messages(conversation_id, created_at);

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_documents_client
                    ON documents(client_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    client_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    page INTEGER,
                    embedding BLOB NOT NULL,
                    embedding_dim INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_client ON chunks(client_id);
                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);

                CREATE TABLE IF NOT EXISTS images (
                    id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    width INTEGER NOT NULL,
                    height INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_images_client ON images(client_id, created_at DESC);
                """
            )

    # Preferences

    def get_preferences(self, client_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT preferences_json FROM clients WHERE client_id = ?",
                (client_id,),
            ).fetchone()
        prefs = dict(DEFAULT_PREFERENCES)
        if row:
            prefs.update(_loads(row["preferences_json"], {}))
        return prefs

    def update_preferences(self, client_id: str, patch: dict) -> dict:
        prefs = self.get_preferences(client_id)
        prefs.update({key: value for key, value in patch.items() if value is not None})
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO clients(client_id, preferences_json, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(client_id) DO UPDATE SET
                    preferences_json = excluded.preferences_json,
                    updated_at = excluded.updated_at
                """,
                (client_id, json.dumps(prefs, ensure_ascii=False), now, now),
            )
        return prefs

    # Conversations

    @staticmethod
    def _conversation_from_row(row: sqlite3.Row) -> dict:
        data = dict(row)
        return {
            "id": data["id"],
            "title": data["title"],
            "created_at": data["created_at"],
            "updated_at": data["updated_at"],
        }

    @staticmethod
    def _message_from_row(row: sqlite3.Row) -> dict:
        data = dict(row)
        return {
            "id": data["id"],
            "conversation_id": data["conversation_id"],
            "role": data["role"],
            "content": data["content"],
            "sources": _loads(data["sources_json"], []),
            "tools": _loads(data["tools_json"], []),
            "images": _loads(data["images_json"], []),
            "created_at": data["created_at"],
        }

    def create_conversation(self, client_id: str, title: str) -> dict:
        conversation_id = uuid.uuid4().hex
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO conversations(id, client_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (conversation_id, client_id, title[:120] or "New chat", now, now),
            )
        return self.get_conversation(client_id, conversation_id)  # type: ignore[return-value]

    def list_conversations(self, client_id: str, limit: int = 100) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at,
                       (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
                FROM conversations c
                WHERE c.client_id = ?
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (client_id, limit),
            ).fetchall()
        return [
            {
                **self._conversation_from_row(row),
                "message_count": row["message_count"],
            }
            for row in rows
        ]

    def get_conversation(self, client_id: str, conversation_id: str, include_messages: bool = True) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, client_id, title, created_at, updated_at FROM conversations WHERE id = ? AND client_id = ?",
                (conversation_id, client_id),
            ).fetchone()
            if not row:
                return None
            conversation = self._conversation_from_row(row)
            if include_messages:
                message_rows = conn.execute(
                    "SELECT * FROM messages WHERE conversation_id = ? ORDER BY rowid ASC",
                    (conversation_id,),
                ).fetchall()
                conversation["messages"] = [self._message_from_row(item) for item in message_rows]
        return conversation

    def update_conversation_title(self, client_id: str, conversation_id: str, title: str) -> dict | None:
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ? AND client_id = ?",
                (title.strip()[:120] or "New chat", utc_now(), conversation_id, client_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_conversation(client_id, conversation_id, include_messages=False)

    def delete_conversation(self, client_id: str, conversation_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM conversations WHERE id = ? AND client_id = ?",
                (conversation_id, client_id),
            )
            return cursor.rowcount > 0

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        sources: list | None = None,
        tools: list | None = None,
        images: list | None = None,
    ) -> dict:
        message_id = uuid.uuid4().hex
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages(id, conversation_id, role, content, sources_json, tools_json, images_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    conversation_id,
                    role,
                    content,
                    json.dumps(sources or [], ensure_ascii=False),
                    json.dumps(tools or [], ensure_ascii=False),
                    json.dumps(images or [], ensure_ascii=False),
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return {
            "id": message_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "sources": sources or [],
            "tools": tools or [],
            "images": images or [],
            "created_at": now,
        }

    def get_recent_history(self, conversation_id: str, limit: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT rowid AS rid, * FROM messages WHERE conversation_id = ?
                    ORDER BY rowid DESC LIMIT ?
                ) ORDER BY rid ASC
                """,
                (conversation_id, limit),
            ).fetchall()
        return [self._message_from_row(row) for row in rows]

    # Documents and chunks

    def add_document_with_chunks(
        self,
        client_id: str,
        *,
        filename: str,
        mime_type: str,
        size_bytes: int,
        chunks: list[tuple[int | None, str, np.ndarray]],
    ) -> dict:
        document_id = uuid.uuid4().hex
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents(id, client_id, filename, mime_type, size_bytes, chunk_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (document_id, client_id, filename, mime_type, size_bytes, len(chunks), now),
            )
            conn.executemany(
                """
                INSERT INTO chunks(id, document_id, client_id, chunk_index, content, page, embedding, embedding_dim, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        uuid.uuid4().hex,
                        document_id,
                        client_id,
                        index,
                        content,
                        page,
                        np.asarray(embedding, dtype=np.float32).tobytes(),
                        int(len(embedding)),
                        now,
                    )
                    for index, (page, content, embedding) in enumerate(chunks)
                ],
            )
        return {
            "id": document_id,
            "filename": filename,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "chunk_count": len(chunks),
            "created_at": now,
        }

    def list_documents(self, client_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, filename, mime_type, size_bytes, chunk_count, created_at
                FROM documents WHERE client_id = ? ORDER BY created_at DESC
                """,
                (client_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_document(self, client_id: str, document_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM documents WHERE id = ? AND client_id = ?",
                (document_id, client_id),
            )
            return cursor.rowcount > 0

    def get_chunks_for_client(self, client_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT ch.id, ch.document_id, ch.chunk_index, ch.content, ch.page,
                       ch.embedding, ch.embedding_dim, d.filename
                FROM chunks ch
                JOIN documents d ON d.id = ch.document_id
                WHERE ch.client_id = ?
                ORDER BY d.created_at DESC, ch.chunk_index ASC
                """,
                (client_id,),
            ).fetchall()
        results = []
        for row in rows:
            vector = np.frombuffer(row["embedding"], dtype=np.float32).astype(np.float32)
            results.append(
                {
                    "id": row["id"],
                    "document_id": row["document_id"],
                    "filename": row["filename"],
                    "chunk_index": row["chunk_index"],
                    "content": row["content"],
                    "page": row["page"],
                    "embedding": vector,
                }
            )
        return results

    # Images

    def add_image(self, client_id: str, *, prompt: str, filename: str, width: int, height: int) -> dict:
        image_id = uuid.uuid4().hex
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO images(id, client_id, prompt, filename, width, height, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (image_id, client_id, prompt, filename, width, height, now),
            )
        return {
            "id": image_id,
            "prompt": prompt,
            "filename": filename,
            "width": width,
            "height": height,
            "created_at": now,
            "url": f"/api/images/{image_id}",
        }

    def get_image(self, image_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM images WHERE id = ?", (image_id,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "client_id": row["client_id"],
            "prompt": row["prompt"],
            "filename": row["filename"],
            "width": row["width"],
            "height": row["height"],
            "created_at": row["created_at"],
            "url": f"/api/images/{row['id']}",
        }
