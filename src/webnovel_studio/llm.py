"""Unified BYOK & Local Ollama LLM client for WebNovel Studio."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

PROMPT_MAP = {
    "continue": "continue_scene.txt",
    "polish": "polish_dialogue.txt",
    "outline": "episode_outline.txt",
}


def _find_prompts_dir() -> Path:
    cwd_prompts = Path.cwd() / "prompts"
    if cwd_prompts.is_dir():
        return cwd_prompts
    pkg_parent = Path(__file__).resolve().parents[2] / "prompts"
    if pkg_parent.is_dir():
        return pkg_parent
    return cwd_prompts


def render_prompt(
    mode: str,
    project: dict[str, Any],
    lore_entries: list[dict[str, Any]],
    content: str,
    instruction: str = "",
) -> str:
    """Render a web novel prompt template with project and lorebook context."""
    filename = PROMPT_MAP.get(mode, "continue_scene.txt")
    template_path = _find_prompts_dir() / filename
    if template_path.is_file():
        template = template_path.read_text(encoding="utf-8")
    else:
        template = (
            "작품: {project_title} ({genre})\n설정집:\n{lorebook}\n\n원고:\n{content}\n\n요청:\n{instruction}"
        )

    lore_text = (
        "\n".join(f"- [{e['category']}] {e['name']}: {e['description']}" for e in lore_entries)
        if lore_entries
        else "(등록된 설정 없음)"
    )

    return template.format(
        project_title=project.get("title", ""),
        genre=project.get("genre", ""),
        synopsis=project.get("synopsis", ""),
        lorebook=lore_text,
        content=content[-4000:] if content else "(아직 작성된 본문 없음)",
        instruction=instruction or "자연스럽게 이어서 작성해 주세요.",
    )


async def generate_text(
    prompt: str,
    provider: str = "ollama",
    model: str | None = None,
    api_key: str | None = None,
    timeout: float = 90.0,
) -> str:
    """Call Ollama, OpenAI-compatible, or Gemini REST API using BYOK credentials."""
    provider = provider.lower().strip()

    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider == "ollama":
            url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
            target_model = model or os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
            resp = await client.post(
                f"{url}/api/chat",
                json={
                    "model": target_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("message", {}).get("content", "").strip()

        if provider == "openai":
            key = api_key or os.getenv("OPENAI_API_KEY", "")
            if not key:
                raise ValueError("OpenAI API 키가 필요합니다. 설정에서 키를 입력해 주세요.")
            url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            target_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
            resp = await client.post(
                f"{url}/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": target_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.8,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"].strip()

        if provider == "gemini":
            key = api_key or os.getenv("GEMINI_API_KEY", "")
            if not key:
                raise ValueError("Gemini API 키가 필요합니다. 설정에서 키를 입력해 주세요.")
            target_model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{target_model}:generateContent?key={key}"
            )
            resp = await client.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts).strip()

    raise ValueError(f"지원하지 않는 AI 제공자입니다: {provider}")
