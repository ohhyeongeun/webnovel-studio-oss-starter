"""Local-first SQLite storage for WebNovel Studio."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_EPISODE_CONTENT_CHARS = 200_000
MAX_IMPORT_EPISODES = 2_000
MAX_IMPORT_LORE = 2_000
VALID_EPISODE_STATUSES = {"draft", "revised", "published"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require_str(value: Any, field_name: str, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError(f"{field_name} 필드는 문자열이어야 합니다.")
    return value


def _parse_episode_number(raw: Any) -> int | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ValueError("회차 번호는 1 이상의 정수여야 합니다.")
    if isinstance(raw, int):
        if raw >= 1:
            return raw
        raise ValueError("회차 번호는 1 이상의 정수여야 합니다.")
    if isinstance(raw, str) and raw.isascii() and raw.isdigit():
        num = int(raw)
        if num >= 1:
            return num
    raise ValueError("회차 번호는 1 이상의 정수여야 합니다.")


def _parse_target_chars(raw: Any) -> int:
    if raw is None or raw == "":
        return 5500
    if isinstance(raw, bool):
        raise ValueError("목표 글자 수는 정수여야 합니다.")
    if isinstance(raw, int):
        return min(30000, max(500, raw))
    if isinstance(raw, str) and raw.isascii() and raw.isdigit():
        return min(30000, max(500, int(raw)))
    raise ValueError("목표 글자 수는 정수여야 합니다.")


class NovelDB:
    """SQLite persistence layer for projects, episodes, and lorebook entries."""

    def __init__(self, db_path: str | Path = "data/webnovel.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._fts5_enabled = False
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a connection, commit on success, roll back on error, and always close it."""
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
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

                CREATE INDEX IF NOT EXISTS idx_episodes_project ON episodes(project_id, number);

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
            try:
                conn.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts USING fts5(
                        title,
                        summary,
                        content,
                        content='episodes',
                        content_rowid='id',
                        tokenize='trigram'
                    );
                    CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
                        INSERT INTO episodes_fts(rowid, title, summary, content)
                        VALUES (new.id, new.title, new.summary, new.content);
                    END;
                    CREATE TRIGGER IF NOT EXISTS episodes_ad AFTER DELETE ON episodes BEGIN
                        INSERT INTO episodes_fts(episodes_fts, rowid, title, summary, content)
                        VALUES ('delete', old.id, old.title, old.summary, old.content);
                    END;
                    CREATE TRIGGER IF NOT EXISTS episodes_au AFTER UPDATE ON episodes BEGIN
                        INSERT INTO episodes_fts(episodes_fts, rowid, title, summary, content)
                        VALUES ('delete', old.id, old.title, old.summary, old.content);
                        INSERT INTO episodes_fts(rowid, title, summary, content)
                        VALUES (new.id, new.title, new.summary, new.content);
                    END;
                    INSERT INTO episodes_fts(episodes_fts) VALUES ('rebuild');
                    """
                )
                self._fts5_enabled = True
            except sqlite3.OperationalError:
                self._fts5_enabled = False

    # --- Projects ---
    def list_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC, id DESC"
            ).fetchall()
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

    def update_project(
        self,
        project_id: int,
        title: str | None = None,
        genre: str | None = None,
        synopsis: str | None = None,
        target_chars: int | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_project(project_id)
        if not existing:
            return None
        values = {
            "title": title.strip() if title is not None else existing["title"],
            "genre": genre.strip() if genre is not None else existing["genre"],
            "synopsis": synopsis.strip() if synopsis is not None else existing["synopsis"],
            "target_chars": (
                int(target_chars) if target_chars is not None else existing["target_chars"]
            ),
        }
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE projects
                SET title = ?, genre = ?, synopsis = ?, target_chars = ?, updated_at = ?
                WHERE id = ?
                """,
                (*values.values(), _utc_now(), project_id),
            )
        return self.get_project(project_id)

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
                INSERT INTO episodes
                    (project_id, number, title, summary, content, status, updated_at)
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
        now = _utc_now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT project_id FROM episodes WHERE id = ?", (episode_id,)
            ).fetchone()
            if not row:
                return False
            conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (now, row["project_id"]),
            )
            return True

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
                INSERT INTO lore_entries
                    (project_id, category, name, description, tags, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    category.strip(),
                    name.strip(),
                    description.strip(),
                    tags.strip(),
                    now,
                ),
            )
            lore_id = int(cur.lastrowid)
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
            row = conn.execute("SELECT * FROM lore_entries WHERE id = ?", (lore_id,)).fetchone()
            return dict(row)

    def get_lore(self, lore_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM lore_entries WHERE id = ?", (lore_id,)).fetchone()
            return dict(row) if row else None

    def update_lore(
        self,
        lore_id: int,
        category: str | None = None,
        name: str | None = None,
        description: str | None = None,
        tags: str | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_lore(lore_id)
        if not existing:
            return None
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE lore_entries
                SET category = ?, name = ?, description = ?, tags = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    category.strip() if category is not None else existing["category"],
                    name.strip() if name is not None else existing["name"],
                    description.strip() if description is not None else existing["description"],
                    tags.strip() if tags is not None else existing["tags"],
                    now,
                    lore_id,
                ),
            )
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (now, existing["project_id"]),
            )
        return self.get_lore(lore_id)

    def search_episodes(self, project_id: int, query: str, limit: int = 50) -> list[dict[str, Any]]:
        """Find episodes whose title, summary or body contains ``query`` (case-insensitive)."""
        needle = query.strip()
        if not needle:
            return []
        escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        with self._connect() as conn:
            if self._fts5_enabled and len(needle) >= 3:
                fts_query = '"' + needle.replace('"', '""') + '"'
                try:
                    rows = conn.execute(
                        """
                        SELECT e.id, e.project_id, e.number, e.title, e.summary,
                               e.status, e.updated_at,
                               instr(lower(e.content), lower(?)) AS hit_pos
                        FROM episodes_fts f
                        JOIN episodes e ON e.id = f.rowid
                        WHERE e.project_id = ?
                          AND episodes_fts MATCH ?
                        ORDER BY e.number ASC, e.id ASC
                        LIMIT ?
                        """,
                        (needle, project_id, fts_query, int(limit)),
                    ).fetchall()
                    return [dict(r) for r in rows]
                except sqlite3.OperationalError:
                    pass
            rows = conn.execute(
                """
                SELECT id, project_id, number, title, summary, status, updated_at,
                       instr(lower(content), lower(?)) AS hit_pos
                FROM episodes
                WHERE project_id = ?
                  AND (title LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\'
                       OR content LIKE ? ESCAPE '\\')
                ORDER BY number ASC, id ASC
                LIMIT ?
                """,
                (needle, project_id, pattern, pattern, pattern, int(limit)),
            ).fetchall()
            return [dict(r) for r in rows]

    def import_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Restore a project from a JSON backup made by ``export_project_json``.

        The backup always becomes a new project, so an import never overwrites existing work.
        The entire import runs atomically in a single SQLite transaction.
        """
        if not isinstance(payload, dict):
            raise ValueError("백업 데이터는 JSON 객체여야 합니다.")

        schema_version = payload.get("schema_version")
        if not isinstance(schema_version, str) or schema_version.split(".")[0] != "1":
            raise ValueError("지원하지 않는 백업 형식입니다 (schema_version 1.x 필요).")

        src = payload.get("project")
        if not isinstance(src, dict):
            raise ValueError("백업의 project 필드는 객체여야 합니다.")

        title = _require_str(src.get("title"), "project.title").strip()
        if not title:
            raise ValueError("백업에 작품 제목이 없습니다.")
        genre = (
            _require_str(src.get("genre"), "project.genre", default="판타지").strip() or "판타지"
        )
        synopsis = _require_str(src.get("synopsis"), "project.synopsis", default="").strip()
        target_chars = _parse_target_chars(src.get("target_chars"))

        raw_episodes = payload.get("episodes")
        if raw_episodes is None:
            raw_episodes = []
        if not isinstance(raw_episodes, list):
            raise ValueError("백업의 episodes 필드는 배열이어야 합니다.")
        if len(raw_episodes) > MAX_IMPORT_EPISODES:
            raise ValueError(
                f"가져올 수 있는 최대 회차 수({MAX_IMPORT_EPISODES}개)를 초과했습니다."
            )

        parsed_episodes: list[tuple[int | None, str, str, str, str]] = []
        for idx, ep in enumerate(raw_episodes):
            if not isinstance(ep, dict):
                raise ValueError(f"episodes[{idx}] 항목은 객체여야 합니다.")
            raw_ep_title = _require_str(
                ep.get("title"), f"episodes[{idx}].title", default="제목 없음"
            )
            ep_title = raw_ep_title.strip()[:150] or "제목 없음"
            ep_number = _parse_episode_number(ep.get("number"))
            ep_summary = _require_str(
                ep.get("summary"), f"episodes[{idx}].summary", default=""
            ).strip()[:2000]
            ep_content = _require_str(ep.get("content"), f"episodes[{idx}].content", default="")
            if len(ep_content) > MAX_EPISODE_CONTENT_CHARS:
                raise ValueError(
                    f"episodes[{idx}].content 길이가 최대 허용치"
                    f"({MAX_EPISODE_CONTENT_CHARS}자)를 초과했습니다."
                )
            raw_status = ep.get("status")
            if raw_status is not None and not isinstance(raw_status, str):
                raise ValueError(f"episodes[{idx}].status 필드는 문자열이어야 합니다.")
            ep_status = raw_status if raw_status in VALID_EPISODE_STATUSES else "draft"
            parsed_episodes.append((ep_number, ep_title, ep_summary, ep_content, ep_status))

        raw_lore = payload.get("lore_entries")
        if raw_lore is None:
            raw_lore = []
        if not isinstance(raw_lore, list):
            raise ValueError("백업의 lore_entries 필드는 배열이어야 합니다.")
        if len(raw_lore) > MAX_IMPORT_LORE:
            raise ValueError(f"가져올 수 있는 최대 설정 수({MAX_IMPORT_LORE}개)를 초과했습니다.")

        parsed_lore: list[tuple[str, str, str, str]] = []
        for idx, item in enumerate(raw_lore):
            if not isinstance(item, dict):
                raise ValueError(f"lore_entries[{idx}] 항목은 객체여야 합니다.")
            name = _require_str(item.get("name"), f"lore_entries[{idx}].name", default="").strip()
            category = (
                _require_str(
                    item.get("category"), f"lore_entries[{idx}].category", default="인물"
                ).strip()[:30]
                or "인물"
            )
            description = _require_str(
                item.get("description"), f"lore_entries[{idx}].description", default=""
            ).strip()[:4000]
            tags = _require_str(
                item.get("tags"), f"lore_entries[{idx}].tags", default=""
            ).strip()[:200]
            if not name:
                continue
            parsed_lore.append((category, name[:80], description, tags))

        now = _utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO projects (title, genre, synopsis, target_chars, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title[:120], genre[:50], synopsis[:5000], target_chars, now, now),
            )
            project_id = int(cur.lastrowid)

            max_number = 0
            for ep_number, ep_title, ep_summary, ep_content, ep_status in parsed_episodes:
                assigned_number = max_number + 1 if ep_number is None else ep_number
                max_number = max(max_number, assigned_number)
                conn.execute(
                    """
                    INSERT INTO episodes
                        (project_id, number, title, summary, content, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (project_id, assigned_number, ep_title, ep_summary, ep_content, ep_status, now),
                )

            for category, name, description, tags in parsed_lore:
                conn.execute(
                    """
                    INSERT INTO lore_entries
                        (project_id, category, name, description, tags, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (project_id, category, name, description, tags, now),
                )

            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            return dict(row)

    def delete_lore(self, lore_id: int) -> bool:
        now = _utc_now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT project_id FROM lore_entries WHERE id = ?", (lore_id,)
            ).fetchone()
            if not row:
                return False
            conn.execute("DELETE FROM lore_entries WHERE id = ?", (lore_id,))
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (now, row["project_id"]),
            )
            return True
