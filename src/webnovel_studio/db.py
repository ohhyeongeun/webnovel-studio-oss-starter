"""Local-first SQLite storage for WebNovel Studio."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class NovelDB:
    """SQLite persistence layer for projects, episodes, and lorebook entries."""

    def __init__(self, db_path: str | Path = "data/webnovel.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    genre TEXT NOT NULL DEFAULT '판타지',
                    synopsis TEXT NOT NULL DEFAULT '',
                    target_chars INTEGER NOT NULL DEFAULT 5500,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    number INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'draft',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS lore_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    category TEXT NOT NULL DEFAULT '인물',
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );
                """
            )

    # --- Projects ---
    def list_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC, id DESC").fetchall()
            return [dict(r) for r in rows]

    def get_project(self, project_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            return dict(row) if row else None

    def create_project(
        self, title: str, genre: str = "판타지", synopsis: str = "", target_chars: int = 5500
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO projects (title, genre, synopsis, target_chars, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title.strip(), genre.strip(), synopsis.strip(), int(target_chars), now, now),
            )
            project_id = int(cur.lastrowid)
        return self.get_project(project_id)  # type: ignore[return-value]

    def delete_project(self, project_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0

    # --- Episodes ---
    def list_episodes(self, project_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes WHERE project_id = ? ORDER BY number ASC, id ASC",
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_episode(self, episode_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
            return dict(row) if row else None

    def create_episode(
        self,
        project_id: int,
        title: str,
        number: int | None = None,
        summary: str = "",
        content: str = "",
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            if number is None:
                row = conn.execute(
                    "SELECT COALESCE(MAX(number), 0) AS max_num FROM episodes WHERE project_id = ?",
                    (project_id,),
                ).fetchone()
                number = int(row["max_num"]) + 1
            cur = conn.execute(
                """
                INSERT INTO episodes (project_id, number, title, summary, content, status, updated_at)
                VALUES (?, ?, ?, ?, ?, 'draft', ?)
                """,
                (project_id, int(number), title.strip(), summary.strip(), content, now),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
            episode_id = int(cur.lastrowid)
        return self.get_episode(episode_id)  # type: ignore[return-value]

    def update_episode(
        self,
        episode_id: int,
        title: str | None = None,
        summary: str | None = None,
        content: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_episode(episode_id)
        if not existing:
            return None
        now = _utc_now()
        new_title = title.strip() if title is not None else existing["title"]
        new_summary = summary.strip() if summary is not None else existing["summary"]
        new_content = content if content is not None else existing["content"]
        new_status = status if status is not None else existing["status"]
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE episodes
                SET title = ?, summary = ?, content = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_summary, new_content, new_status, now, episode_id),
            )
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (now, existing["project_id"]),
            )
        return self.get_episode(episode_id)

    def delete_episode(self, episode_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
            return cur.rowcount > 0

    # --- Lorebook ---
    def list_lore(self, project_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM lore_entries WHERE project_id = ? ORDER BY category ASC, id DESC",
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def create_lore(
        self,
        project_id: int,
        category: str,
        name: str,
        description: str = "",
        tags: str = "",
    ) -> dict[str, Any]:
        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO lore_entries (project_id, category, name, description, tags, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (project_id, category.strip(), name.strip(), description.strip(), tags.strip(), now),
            )
            lore_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM lore_entries WHERE id = ?", (lore_id,)).fetchone()
            return dict(row)

    def delete_lore(self, lore_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM lore_entries WHERE id = ?", (lore_id,))
            return cur.rowcount > 0
