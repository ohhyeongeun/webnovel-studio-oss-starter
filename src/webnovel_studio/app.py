"""FastAPI application for WebNovel Studio."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .db import NovelDB
from .exporter import (
    export_project_epub,
    export_project_json,
    export_project_markdown,
    format_korean_webnovel_txt,
)
from .llm import LLMError, generate_text, render_prompt
from .text_utils import analyze_manuscript

http_basic = HTTPBasic(realm="WebNovel Studio")
MAX_IMPORT_BODY_BYTES = 20 * 1024 * 1024  # 20 MiB


class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    genre: str = Field(default="판타지", max_length=50)
    synopsis: str = Field(default="", max_length=5000)
    target_chars: int = Field(default=5500, ge=500, le=30000)


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    genre: str | None = Field(default=None, max_length=50)
    synopsis: str | None = Field(default=None, max_length=5000)
    target_chars: int | None = Field(default=None, ge=500, le=30000)


class EpisodeCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=150)
    number: int | None = Field(default=None, ge=1)
    summary: str = Field(default="", max_length=2000)
    content: str = Field(default="", max_length=200_000)


class EpisodeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=150)
    summary: str | None = Field(default=None, max_length=2000)
    content: str | None = Field(default=None, max_length=200_000)
    status: Literal["draft", "revised", "published"] | None = None


class LoreCreate(BaseModel):
    category: str = Field(default="인물", max_length=30)
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=4000)
    tags: str = Field(default="", max_length=200)


class LoreUpdate(BaseModel):
    category: str | None = Field(default=None, max_length=30)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=4000)
    tags: str | None = Field(default=None, max_length=200)


class AnalyzeRequest(BaseModel):
    text: str = Field(..., max_length=200_000)
    target_chars: int = Field(default=5500, ge=500, le=30000)


class AIAssistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: int
    mode: Literal["continue", "polish", "outline"] = "continue"
    content: str = Field(default="", max_length=200_000)
    instruction: str = Field(default="", max_length=2000)
    provider: Literal["ollama", "openai", "gemini"] = "ollama"
    model: str | None = Field(default=None, max_length=100)
    api_key: str | None = Field(default=None, max_length=500)


def _allowed_hosts() -> list[str]:
    """Hosts the server answers to. Blocks DNS-rebinding attacks on the local server."""
    raw = os.getenv("WEBNOVEL_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver")
    return [h.strip() for h in raw.split(",") if h.strip()]


def _attachment(filename_stem: str, ext: str) -> dict[str, str]:
    """Content-Disposition with an ASCII fallback and the Korean title (RFC 5987)."""
    safe_stem = "".join(c for c in filename_stem if c not in '\\/:*?"<>|\r\n').strip() or "project"
    utf8_name = quote(f"{safe_stem[:80]}.{ext}")
    return {
        "Content-Disposition": (
            f'attachment; filename="project.{ext}"; filename*=UTF-8\'\'{utf8_name}'
        )
    }


def create_app(db_path: str | Path | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    resolved_db = db_path or os.getenv("WEBNOVEL_DB_PATH", "data/webnovel.db")
    auth_username = os.getenv("WEBNOVEL_AUTH_USERNAME", "admin")
    auth_password = os.getenv("WEBNOVEL_AUTH_PASSWORD") or None
    generated_auth_password = auth_password is None
    if generated_auth_password:
        auth_password = secrets.token_urlsafe(32)
    if not auth_username.strip():
        raise ValueError("WEBNOVEL_AUTH_USERNAME must not be empty.")
    if len(auth_password) < 16:
        raise ValueError("WEBNOVEL_AUTH_PASSWORD must be at least 16 characters.")

    db = NovelDB(resolved_db)
    static_index = Path(__file__).resolve().parent / "static" / "index.html"
    cached_index_html = static_index.read_text(encoding="utf-8")

    def require_auth(
        credentials: Annotated[HTTPBasicCredentials, Depends(http_basic)],
    ) -> None:
        valid_username = secrets.compare_digest(
            credentials.username.encode("utf-8"), auth_username.encode("utf-8")
        )
        valid_password = secrets.compare_digest(
            credentials.password.encode("utf-8"), auth_password.encode("utf-8")
        )
        if not (valid_username and valid_password):
            raise HTTPException(
                status_code=401,
                detail="인증이 필요합니다.",
                headers={"WWW-Authenticate": 'Basic realm="WebNovel Studio"'},
            )

    app = FastAPI(
        title="WebNovel Studio",
        version=__version__,
        dependencies=[Depends(require_auth)],
    )
    app.state.auth_username = auth_username
    app.state.generated_auth_password = auth_password if generated_auth_password else None
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts())

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )
        return response

    def _project_or_404(project_id: int) -> dict[str, Any]:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return project

    @app.get("/", response_class=HTMLResponse)
    def serve_ui() -> str:
        return cached_index_html

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    # --- Projects ---
    @app.get("/api/projects")
    def list_projects() -> list[dict]:
        return db.list_projects()

    @app.post("/api/projects", status_code=201)
    def create_project(body: ProjectCreate) -> dict:
        project = db.create_project(body.title, body.genre, body.synopsis, body.target_chars)
        db.create_episode(project["id"], title="프롤로그", number=1)
        return project

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: int) -> dict:
        return _project_or_404(project_id)

    @app.put("/api/projects/{project_id}")
    def update_project(project_id: int, body: ProjectUpdate) -> dict:
        updated = db.update_project(project_id, **body.model_dump())
        if not updated:
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return updated

    @app.post("/api/import", status_code=201)
    async def import_backup(request: Request) -> dict:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > MAX_IMPORT_BODY_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="백업 파일 크기가 최대 허용 용량(20 MiB)을 초과했습니다.",
                    )
            except ValueError:
                raise HTTPException(
                    status_code=400, detail="잘못된 Content-Length 헤더입니다."
                ) from None
        raw = await request.body()
        if len(raw) > MAX_IMPORT_BODY_BYTES:
            raise HTTPException(
                status_code=413,
                detail="백업 파일 크기가 최대 허용 용량(20 MiB)을 초과했습니다.",
            )
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="올바른 JSON 형식이 아닙니다.") from exc
        if not isinstance(payload, dict):
            raise HTTPException(status_code=422, detail="백업 데이터는 JSON 객체여야 합니다.")
        try:
            return db.import_project(payload)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: int) -> dict[str, bool]:
        if not db.delete_project(project_id):
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return {"deleted": True}

    # --- Episodes ---
    @app.get("/api/projects/{project_id}/episodes")
    def list_episodes(project_id: int) -> list[dict]:
        if not db.get_project(project_id):
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return db.list_episodes(project_id)

    @app.post("/api/projects/{project_id}/episodes", status_code=201)
    def create_episode(project_id: int, body: EpisodeCreate) -> dict:
        if not db.get_project(project_id):
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return db.create_episode(
            project_id,
            title=body.title,
            number=body.number,
            summary=body.summary,
            content=body.content,
        )

    @app.get("/api/projects/{project_id}/search")
    def search_episodes(
        project_id: int,
        q: Annotated[str, Query(min_length=1, max_length=100)],
    ) -> list[dict]:
        _project_or_404(project_id)
        return db.search_episodes(project_id, q)

    @app.get("/api/episodes/{episode_id}")
    def get_episode(episode_id: int) -> dict:
        episode = db.get_episode(episode_id)
        if not episode:
            raise HTTPException(status_code=404, detail="회차를 찾을 수 없습니다.")
        return episode

    @app.put("/api/episodes/{episode_id}")
    def update_episode(episode_id: int, body: EpisodeUpdate) -> dict:
        updated = db.update_episode(
            episode_id,
            title=body.title,
            summary=body.summary,
            content=body.content,
            status=body.status,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="회차를 찾을 수 없습니다.")
        return updated

    @app.delete("/api/episodes/{episode_id}")
    def delete_episode(episode_id: int) -> dict[str, bool]:
        if not db.delete_episode(episode_id):
            raise HTTPException(status_code=404, detail="회차를 찾을 수 없습니다.")
        return {"deleted": True}

    # --- Lorebook ---
    @app.get("/api/projects/{project_id}/lore")
    def list_lore(project_id: int) -> list[dict]:
        if not db.get_project(project_id):
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return db.list_lore(project_id)

    @app.post("/api/projects/{project_id}/lore", status_code=201)
    def create_lore(project_id: int, body: LoreCreate) -> dict:
        if not db.get_project(project_id):
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        return db.create_lore(project_id, body.category, body.name, body.description, body.tags)

    @app.put("/api/lore/{lore_id}")
    def update_lore(lore_id: int, body: LoreUpdate) -> dict:
        updated = db.update_lore(lore_id, **body.model_dump())
        if not updated:
            raise HTTPException(status_code=404, detail="설정 항목을 찾을 수 없습니다.")
        return updated

    @app.delete("/api/lore/{lore_id}")
    def delete_lore(lore_id: int) -> dict[str, bool]:
        if not db.delete_lore(lore_id):
            raise HTTPException(status_code=404, detail="설정 항목을 찾을 수 없습니다.")
        return {"deleted": True}

    # --- Analysis & Export ---
    @app.post("/api/analyze")
    def analyze(body: AnalyzeRequest) -> dict:
        return analyze_manuscript(body.text, body.target_chars)

    @app.get("/api/projects/{project_id}/export")
    def export_project(
        project_id: int,
        fmt: Annotated[Literal["txt", "md", "json", "epub"], Query()] = "txt",
        author: Annotated[str, Query(max_length=60)] = "WebNovel Studio Author",
    ) -> Response:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        episodes = db.list_episodes(project_id)
        lore = db.list_lore(project_id)

        if fmt == "epub":
            epub_bytes = export_project_epub(project, episodes, author=author)
            return Response(
                content=epub_bytes,
                media_type="application/epub+zip",
                headers=_attachment(project["title"], "epub"),
            )

        if fmt == "txt":
            body = format_korean_webnovel_txt(episodes, project["title"])
            media = "text/plain; charset=utf-8"
        elif fmt == "md":
            body = export_project_markdown(project, episodes, lore)
            media = "text/markdown; charset=utf-8"
        else:
            body = export_project_json(project, episodes, lore)
            media = "application/json; charset=utf-8"

        return PlainTextResponse(
            content=body,
            media_type=media,
            headers=_attachment(project["title"], fmt),
        )

    # --- AI Assist ---
    @app.post("/api/ai/assist")
    async def ai_assist(body: AIAssistRequest) -> dict[str, str]:
        project = db.get_project(body.project_id)
        if not project:
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        lore = db.list_lore(body.project_id)
        prompt = render_prompt(body.mode, project, lore, body.content, body.instruction)
        try:
            result = await generate_text(
                prompt=prompt,
                provider=body.provider,
                model=body.model,
                api_key=body.api_key,
            )
            return {"output": result}
        except LLMError as exc:
            raise HTTPException(status_code=502, detail=f"AI 호출 실패: {exc}") from None

    return app
