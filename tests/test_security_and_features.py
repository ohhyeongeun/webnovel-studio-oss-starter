"""Tests for the v0.2.0 hardening and new endpoints."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from webnovel_studio import llm
from webnovel_studio.app import create_app
from webnovel_studio.db import NovelDB


@pytest.fixture()
def client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("WEBNOVEL_AUTH_USERNAME", "test-user")
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "test-password-long-enough")
    test_client = TestClient(create_app(tmp_path / "t.db"))
    test_client.auth = ("test-user", "test-password-long-enough")
    return test_client


def test_requests_without_login_are_refused(client: TestClient) -> None:
    client.auth = None
    assert client.get("/api/projects").status_code == 401


def test_unknown_host_is_rejected(client: TestClient) -> None:
    res = client.get("/api/health", headers={"host": "evil.example.com"})
    assert res.status_code == 400


def test_project_update_and_search(client: TestClient) -> None:
    proj = client.post("/api/projects", json={"title": "던전 측량사"}).json()
    res = client.put(f"/api/projects/{proj['id']}", json={"genre": "헌터물", "target_chars": 6000})
    assert res.json()["genre"] == "헌터물"
    assert res.json()["target_chars"] == 6000

    ep = client.get(f"/api/projects/{proj['id']}/episodes").json()[0]
    client.put(f"/api/episodes/{ep['id']}", json={"content": "측량 깃발이 100% 꽂혔다."})
    hits = client.get(f"/api/projects/{proj['id']}/search", params={"q": "깃발"}).json()
    assert [h["id"] for h in hits] == [ep["id"]]
    # LIKE 와일드카드는 글자 그대로 찾습니다.
    assert client.get(f"/api/projects/{proj['id']}/search", params={"q": "%"}).json()[0]["id"] == ep["id"]
    assert client.get(f"/api/projects/{proj['id']}/search", params={"q": "_없음_"}).json() == []


def test_lore_update(client: TestClient) -> None:
    proj = client.post("/api/projects", json={"title": "설정 테스트"}).json()
    lore = client.post(f"/api/projects/{proj['id']}/lore", json={"name": "강현"}).json()
    res = client.put(f"/api/lore/{lore['id']}", json={"description": "S급 측량사"})
    assert res.json()["description"] == "S급 측량사"
    assert client.put("/api/lore/9999", json={"name": "x"}).status_code == 404


def test_json_backup_roundtrip(client: TestClient) -> None:
    proj = client.post("/api/projects", json={"title": "백업 원본", "genre": "무협"}).json()
    client.post(f"/api/projects/{proj['id']}/lore", json={"name": "검선", "category": "인물"})
    ep = client.get(f"/api/projects/{proj['id']}/episodes").json()[0]
    client.put(f"/api/episodes/{ep['id']}", json={"content": "본문", "status": "published"})

    backup = json.loads(client.get(f"/api/projects/{proj['id']}/export?fmt=json").text)
    restored = client.post("/api/import", json=backup)
    assert restored.status_code == 201
    new_id = restored.json()["id"]
    assert new_id != proj["id"]
    eps = client.get(f"/api/projects/{new_id}/episodes").json()
    assert eps[0]["content"] == "본문"
    assert eps[0]["status"] == "published"
    assert client.get(f"/api/projects/{new_id}/lore").json()[0]["name"] == "검선"

    assert client.post("/api/import", json={"schema_version": "9.0"}).status_code == 400


def test_export_filename_uses_title(client: TestClient) -> None:
    proj = client.post("/api/projects", json={"title": "별/빛 아카데미"}).json()
    res = client.get(f"/api/projects/{proj['id']}/export?fmt=txt")
    disposition = res.headers["content-disposition"]
    assert 'filename="project.txt"' in disposition
    assert "filename*=UTF-8''" in disposition
    assert "/" not in disposition.split("filename*=UTF-8''")[1]


def test_redact_secrets() -> None:
    text = "GET https://x/v1?key=AIzaSECRET&alt=json Authorization: Bearer sk-abc123"
    out = llm.redact_secrets(text)
    assert "AIzaSECRET" not in out
    assert "sk-abc123" not in out


def test_base_url_must_be_http() -> None:
    with pytest.raises(llm.LLMError):
        llm.validate_base_url("file:///etc/passwd")
    assert llm.validate_base_url("http://localhost:11434/") == "http://localhost:11434"


def test_prompt_template_tolerates_unknown_braces(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "continue_scene.txt").write_text(
        "{project_title} {unknown} {{literal}} {content}", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    out = llm.render_prompt("continue", {"title": "제목"}, [], "본문")
    assert out == "제목 {unknown} {literal} 본문"


def test_gemini_key_goes_in_header_not_url(monkeypatch) -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "결과"}]}}]})

    real_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(llm.httpx, "AsyncClient", fake_client)
    out = asyncio.run(llm.generate_text("p", provider="gemini", api_key="SECRET-KEY"))
    assert out == "결과"
    assert "SECRET-KEY" not in str(seen["url"])
    assert seen["key"] == "SECRET-KEY"


def test_http_error_message_hides_key(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        llm.httpx,
        "AsyncClient",
        lambda *a, **k: real_client(*a, **{**k, "transport": httpx.MockTransport(handler)}),
    )
    with pytest.raises(llm.LLMError) as info:
        asyncio.run(llm.generate_text("p", provider="openai", api_key="sk-SECRET"))
    assert "sk-SECRET" not in str(info.value)
    assert "401" in str(info.value)


def test_connections_are_closed(tmp_path: Path) -> None:
    db = NovelDB(tmp_path / "c.db")
    for i in range(200):
        db.create_project(f"작품 {i}")
    assert len(db.list_projects()) == 200
