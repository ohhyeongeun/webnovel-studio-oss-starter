"""Unified BYOK & Local Ollama LLM client for WebNovel Studio."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

PROMPT_MAP = {
    "continue": "continue_scene.txt",
    "polish": "polish_dialogue.txt",
    "outline": "episode_outline.txt",
}


MAX_CONTEXT_CHARS = 4000
_SECRET_PATTERN = re.compile(r"(key=|api[_-]?key=|Bearer\s+)[^\s&\"']+", re.IGNORECASE)


class LLMError(RuntimeError):
    """A user-facing LLM failure whose message never contains credentials."""


class _SafeDict(dict):
    """Leave unknown ``{placeholders}`` in custom prompt templates untouched."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def redact_secrets(text: str) -> str:
    """Remove API keys and bearer tokens from a message before it is shown or logged."""
    return _SECRET_PATTERN.sub(lambda m: m.group(1) + "***", text)


def validate_base_url(url: str) -> str:
    """Accept only absolute http(s) URLs for custom endpoints."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise LLMError("엔드포인트 주소는 http:// 또는 https://로 시작해야 합니다.")
    return url.rstrip("/")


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

    values = _SafeDict(
        project_title=project.get("title", ""),
        genre=project.get("genre", ""),
        synopsis=project.get("synopsis", ""),
        lorebook=lore_text,
        content=content[-MAX_CONTEXT_CHARS:] if content else "(아직 작성된 본문 없음)",
        instruction=instruction or "자연스럽게 이어서 작성해 주세요.",
    )
    try:
        return template.format_map(values)
    except (ValueError, IndexError):
        # A hand-edited template with stray braces: fall back to plain substitution.
        out = template
        for key, value in values.items():
            out = out.replace("{" + key + "}", str(value))
        return out


async def generate_text(
    prompt: str,
    provider: str = "ollama",
    model: str | None = None,
    api_key: str | None = None,
    timeout: float = 90.0,
) -> str:
    """Call the chosen provider and turn any failure into an ``LLMError`` without secrets."""
    try:
        return await _generate_text(prompt, provider, model, api_key, timeout)
    except LLMError:
        raise
    except httpx.HTTPStatusError as exc:
        raise LLMError(f"AI 서버가 HTTP {exc.response.status_code} 오류를 돌려줬습니다.") from None
    except httpx.TimeoutException:
        raise LLMError("AI 응답 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.") from None
    except httpx.HTTPError as exc:
        raise LLMError(f"AI 서버에 연결하지 못했습니다: {redact_secrets(type(exc).__name__)}") from None
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError(redact_secrets(f"AI 응답을 해석하지 못했습니다: {exc}")) from None


async def _generate_text(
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
            url = validate_base_url(os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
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
                raise LLMError("OpenAI API 키가 필요합니다. 설정에서 키를 입력해 주세요.")
            url = validate_base_url(os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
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
                raise LLMError("Gemini API 키가 필요합니다. 설정에서 키를 입력해 주세요.")
            target_model = model or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
            if not re.fullmatch(r"[A-Za-z0-9._-]+", target_model):
                raise LLMError("Gemini 모델 이름 형식이 올바르지 않습니다.")
            # 키를 주소(쿼리)에 넣으면 로그·오류 메시지에 남을 수 있어 헤더로 보냅니다.
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{target_model}:generateContent"
            )
            resp = await client.post(
                url,
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
            )
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates", [])
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(p.get("text", "") for p in parts).strip()

    raise LLMError(f"지원하지 않는 AI 제공자입니다: {provider}")
