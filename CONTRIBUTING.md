# WebNovel Studio 기여 가이드

WebNovel Studio에 관심을 가져 주셔서 감사합니다. 작은 오타 수정부터 새 기능 제안까지 모든 기여를 환영합니다.

## 개발 환경 세팅

```bash
git clone https://github.com/ohhyeongeun/webnovel-studio-oss-starter.git
cd webnovel-studio-oss-starter
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## 기여 절차

1. 큰 기능을 작업하기 전에 먼저 GitHub Issue를 열어 방향을 논의해 주세요.
2. `main` 브랜치에서 작업 브랜치를 생성합니다. (예: `feat/epub-export`, `fix/char-count`)
3. 변경 사항에 대한 테스트를 `tests/`에 추가하고 아래 명령어가 통과하는지 확인합니다.

```bash
pytest
ruff check src tests
```

4. 커밋 메시지는 Conventional Commits 형식을 권장합니다.
   - `feat:` 새 기능 추가
   - `fix:` 버그 수정
   - `docs:` 문서 수정
   - `refactor:` 리팩터링
   - `test:` 테스트 추가·수정
5. Pull Request를 생성하고 템플릿에 맞춰 변경 내용과 확인 방법을 적어 주세요.

## 보안 주의

- `.env` 파일, 개인 API 키, 개인 웹소설 원고 파일(`data/*.db`)은 절대 커밋하지 마세요.
