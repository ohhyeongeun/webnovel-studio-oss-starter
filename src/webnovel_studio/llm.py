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
_SECRET_PATTERN = re.compile(
    r"(?i:(key=|api[_-]?key=|x-goog-api-key\s*[:=]\s*|Bearer\s+))[^\s&\"',;]+"
    r"|\b(?:sk-[A-Za-z0-9._-]{4,}|AIza[A-Za-z0-9_-]{4,})"
)


class LLMError(RuntimeError):
    """A user-facing LLM failure whose message never contains credentials."""


class _SafeDict(dict):
    """Leave unknown ``{placeholders}`` in custom prompt templates untouched."""

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def redact_secrets(text: str) -> str:
    """Remove API keys and bearer tokens from a message before it is shown or logged."""
    return _SECRET_PATTERN.sub(lambda m: (m.group(1) or "") + "***", text)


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
    bundled_prompts = Path(__file__).resolve().parent / "prompts"
    if bundled_prompts.is_dir():
        return bundled_prompts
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
            "작품: {project_title} ({genre})\n"
            "설정집:\n{lorebook}\n\n"
            "원고:\n{content}\n\n"
            "요청:\n{instruction}"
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
        err_name = redact_secrets(type(exc).__name__)
        raise LLMError(f"AI 서버에 연결하지 못했습니다: {err_name}") from None
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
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
            if not isinstance(data, dict):
                raise LLMError("Ollama 응답 형식이 올바르지 않습니다.")
            message = data.get("message")
            if not isinstance(message, dict):
                raise LLMError("Ollama 응답에 message 객체가 없습니다.")
            content = message.get("content")
            if not isinstance(content, str):
                raise LLMError("Ollama 응답의 content가 문자열이 아닙니다.")
            return content.strip()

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
            if not isinstance(data, dict):
                raise LLMError("OpenAI 응답 형식이 올바르지 않습니다.")
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise LLMError("OpenAI 응답에 choices가 비어 있습니다.")
            first_choice = choices[0]
            if not isinstance(first_choice, dict):
                raise LLMError("OpenAI 응답의 choice 형식이 올바르지 않습니다.")
            message = first_choice.get("message")
            if not isinstance(message, dict):
                raise LLMError("OpenAI 응답에 message 객체가 없습니다.")
            content = message.get("content")
            if not isinstance(content, str):
                raise LLMError("OpenAI 응답의 content가 문자열이 아닙니다.")
            return content.strip()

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
            if not isinstance(data, dict):
                raise LLMError("Gemini 응답 형식이 올바르지 않습니다.")
            candidates = data.get("candidates")
            if candidates is None or not isinstance(candidates, list):
                raise LLMError("Gemini 응답에 candidates 배열이 없습니다.")
            if not candidates:
                return ""
            first_candidate = candidates[0]
            if not isinstance(first_candidate, dict):
                raise LLMError("Gemini 응답의 candidate 형식이 올바르지 않습니다.")
            content_obj = first_candidate.get("content")
            if not isinstance(content_obj, dict):
                raise LLMError("Gemini 응답에 content 객체가 없습니다.")
            parts = content_obj.get("parts")
            if not isinstance(parts, list):
                raise LLMError("Gemini 응답에 parts 배열이 없습니다.")
            chunks: list[str] = []
            for part in parts:
                if not isinstance(part, dict):
                    raise LLMError("Gemini 응답의 part 형식이 올바르지 않습니다.")
                text = part.get("text", "")
                if not isinstance(text, str):
                    raise LLMError("Gemini 응답의 text가 문자열이 아닙니다.")
                chunks.append(text)
            return "".join(chunks).strip()

    raise LLMError(f"지원하지 않는 AI 제공자입니다: {provider}")
