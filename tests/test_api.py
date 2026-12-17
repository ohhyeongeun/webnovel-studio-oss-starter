from pathlib import Path

from fastapi.testclient import TestClient

from webnovel_studio.app import create_app


def authenticated_client(app, username: str, password: str) -> TestClient:
    client = TestClient(app)
    client.auth = (username, password)
    return client


def test_api_lifecycle(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WEBNOVEL_AUTH_USERNAME", "test-user")
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "test-password-long-enough")
    app = create_app(tmp_path / "api.db")
    client = authenticated_client(app, "test-user", "test-password-long-enough")

    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/").status_code == 200

    proj = client.post(
        "/api/projects", json={"title": "별빛 아카데미", "genre": "아카데미물"}
    ).json()
    episodes = client.get(f"/api/projects/{proj['id']}/episodes").json()
    assert len(episodes) == 1

    ep_id = episodes[0]["id"]
    updated = client.put(
        f"/api/episodes/{ep_id}",
        json={"title": "입학식", "content": '"환영합니다."\n\n강당이 조용해졌다.'},
    ).json()
    assert updated["title"] == "입학식"

    stat = client.post(
        "/api/analyze", json={"text": updated["content"], "target_chars": 5500}
    ).json()
    assert stat["paragraphs"] == 2

    export_res = client.get(f"/api/projects/{proj['id']}/export?fmt=txt")
    assert export_res.status_code == 200
    assert "입학식" in export_res.text

    epub_res = client.get(f"/api/projects/{proj['id']}/export?fmt=epub")
    assert epub_res.status_code == 200
    assert epub_res.headers["content-type"] == "application/epub+zip"
    assert epub_res.content[:2] == b"PK"


def test_api_requires_authentication(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WEBNOVEL_AUTH_USERNAME", "test-user")
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "test-password-long-enough")
    app = create_app(tmp_path / "auth.db")
    unauthenticated = TestClient(app)

    assert unauthenticated.get("/").status_code == 401
    assert unauthenticated.get("/api/health").status_code == 401
    protected_requests = [
        ("GET", "/api/projects", None),
        ("POST", "/api/projects", {"title": "무단 생성"}),
        ("DELETE", "/api/projects/1", None),
        ("GET", "/api/projects/1/episodes", None),
        ("POST", "/api/projects/1/episodes", {"title": "무단 회차"}),
        ("PUT", "/api/episodes/1", {"title": "무단 수정"}),
        ("DELETE", "/api/episodes/1", None),
        ("GET", "/api/projects/1/lore", None),
        ("POST", "/api/projects/1/lore", {"name": "무단 설정"}),
        ("DELETE", "/api/lore/1", None),
    ]
    for method, path, body in protected_requests:
        response = unauthenticated.request(method, path, json=body)
        assert response.status_code == 401, f"{method} {path} was not protected"

    authenticated = authenticated_client(app, "test-user", "test-password-long-enough")
    assert authenticated.get("/api/projects").json() == []


def test_app_generates_password_when_not_configured(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("WEBNOVEL_AUTH_PASSWORD", raising=False)
    app = create_app(tmp_path / "generated-auth.db")
    generated_password = app.state.generated_auth_password

    assert isinstance(generated_password, str)
    assert len(generated_password) >= 16
    client = authenticated_client(app, app.state.auth_username, generated_password)
    assert client.get("/api/health").status_code == 200


def test_ui_uses_safe_dom_rendering(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "test-password-long-enough")
    client = authenticated_client(
        create_app(tmp_path / "ui.db"), "admin", "test-password-long-enough"
    )

    response = client.get("/")
    assert response.status_code == 200
    assert "innerHTML" not in response.text
    assert "escapeHtml" not in response.text
    assert "textContent" in response.text
    assert "episodeSearch" in response.text
    assert "lastAIOutput" in response.text
    assert "keepalive" in response.text
    assert "deleteEpisode" in response.text
    assert "deleteLore" in response.text


def test_short_auth_password_and_empty_username_rejected(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WEBNOVEL_AUTH_USERNAME", "admin")
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "too-short")
    try:
        create_app(tmp_path / "short-pw.db")
    except ValueError as exc:
        assert "16" in str(exc)
    else:
        raise AssertionError("Expected ValueError for short WEBNOVEL_AUTH_PASSWORD")

    monkeypatch.setenv("WEBNOVEL_AUTH_USERNAME", "   ")
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "valid-password-16-chars")
    try:
        create_app(tmp_path / "empty-user.db")
    except ValueError as exc:
        assert "WEBNOVEL_AUTH_USERNAME" in str(exc)
    else:
        raise AssertionError("Expected ValueError for blank WEBNOVEL_AUTH_USERNAME")


def test_delete_endpoints(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WEBNOVEL_AUTH_USERNAME", "test-user")
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "test-password-long-enough")
    client = authenticated_client(
        create_app(tmp_path / "delete.db"), "test-user", "test-password-long-enough"
    )

    proj = client.post("/api/projects", json={"title": "삭제 테스트"}).json()
    ep = client.get(f"/api/projects/{proj['id']}/episodes").json()[0]
    lore = client.post(
        f"/api/projects/{proj['id']}/lore", json={"category": "인물", "name": "주인공"}
    ).json()

    assert client.delete(f"/api/lore/{lore['id']}").json() == {"deleted": True}
    assert client.delete(f"/api/lore/{lore['id']}").status_code == 404
    assert client.get(f"/api/projects/{proj['id']}/lore").json() == []

    assert client.delete(f"/api/episodes/{ep['id']}").json() == {"deleted": True}
    assert client.delete(f"/api/episodes/{ep['id']}").status_code == 404
    assert client.get(f"/api/projects/{proj['id']}/episodes").json() == []

    assert client.delete(f"/api/projects/{proj['id']}").json() == {"deleted": True}
    assert client.delete(f"/api/projects/{proj['id']}").status_code == 404
    assert client.get("/api/projects").json() == []


def test_ai_assist_rejects_caller_supplied_base_url(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WEBNOVEL_AUTH_PASSWORD", "test-password-long-enough")
    client = authenticated_client(
        create_app(tmp_path / "ai-ssrf.db"), "admin", "test-password-long-enough"
    )
    project = client.post("/api/projects", json={"title": "SSRF test"}).json()
    generate_called = False

    async def fake_generate_text(**kwargs) -> str:
        nonlocal generate_called
        generate_called = True
        return "생성 결과"

    monkeypatch.setattr("webnovel_studio.app.generate_text", fake_generate_text)
    response = client.post(
        "/api/ai/assist",
        json={
            "project_id": project["id"],
            "provider": "openai",
            "api_key": "test-key",
            "base_url": "http://169.254.169.254/latest/meta-data/",
        },
    )

    assert response.status_code == 422
    assert not generate_called
