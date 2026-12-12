"""CLI entry point for WebNovel Studio."""

from __future__ import annotations

import os

import uvicorn

from .app import create_app


def main() -> None:
    host = os.getenv("WEBNOVEL_HOST", "127.0.0.1")
    port = int(os.getenv("WEBNOVEL_PORT", "8000"))
    app = create_app()
    print(f"WebNovel Studio 실행 중: http://{host}:{port}")
    if app.state.generated_auth_password:
        print(f"로그인 계정: {app.state.auth_username}")
        print(f"초기 비밀번호: {app.state.generated_auth_password}")
        print("비밀번호를 안전한 곳에 보관하세요. 재시작 시 새 비밀번호가 생성됩니다.")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
