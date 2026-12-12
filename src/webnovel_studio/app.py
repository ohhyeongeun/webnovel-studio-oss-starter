"""FastAPI application for WebNovel Studio."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .db import NovelDB
from .exporter import (
    export_project_epub,
    export_project_json,
    export_project_markdown,
    format_korean_webnovel_txt,
)
from .llm import generate_text, render_prompt
from .text_utils import analyze_manuscript

http_basic = HTTPBasic(realm="WebNovel Studio")


class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    genre: str = Field(default="판타지", max_length=50)
    synopsis: str = Field(default="", max_length=5000)
    target_chars: int = Field(default=5500, ge=500, le=30000)


class EpisodeCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=150)
    number: int | None = Field(default=None, ge=1)
    summary: str = Field(default="", max_length=2000)
    content: str = Field(default="")


class EpisodeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=150)
    summary: str | None = None
    content: str | None = None
    status: Literal["draft", "revised", "published"] | None = None


class LoreCreate(BaseModel):
    category: str = Field(default="인물", max_length=30)
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=4000)
    tags: str = Field(default="", max_length=200)


class AnalyzeRequest(BaseModel):
    text: str
    target_chars: int = Field(default=5500, ge=500, le=30000)


class AIAssistRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: int
    mode: Literal["continue", "polish", "outline"] = "continue"
    content: str = ""
    instruction: str = ""
    provider: Literal["ollama", "openai", "gemini"] = "ollama"
    model: str | None = None
    api_key: str | None = None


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

    @app.get("/", response_class=HTMLResponse)
    def serve_ui() -> str:
        return static_index.read_text(encoding="utf-8")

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
        fmt: Literal["txt", "md", "json", "epub"] = Query(default="txt"),
    ) -> Response:
        project = db.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="작품을 찾을 수 없습니다.")
        episodes = db.list_episodes(project_id)
        lore = db.list_lore(project_id)

        if fmt == "epub":
            epub_bytes = export_project_epub(project, episodes)
            return Response(
                content=epub_bytes,
                media_type="application/epub+zip",
                headers={"Content-Disposition": f'attachment; filename="project_{project_id}.epub"'},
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
            headers={"Content-Disposition": f'attachment; filename="project_{project_id}.{fmt}"'},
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
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"AI 호출 실패: {exc}") from exc

    return app
