[한국어](README.md) | [English](README.en.md)

# WebNovel Studio

한국 웹소설 집필 환경에 맞춘 **오픈소스 AI 보조 웹소설 집필 스튜디오**입니다.
로컬 SQLite에 원고와 설정집을 안전하게 보관하며, 공백 포함/제외 글자 수 실시간 계산, 인물·세계관 설정집 관리, BYOK(사용자 API 키) 및 로컬 LLM(Ollama) 연동을 기본 지원합니다.

## 주요 기능

- **한국 웹소설 맞춤 에디터**: 공백 포함/제외 글자 수, 회차 목표(기본 5,500자) 달성률, 대사 비율 실시간 분석
- **인물·세계관 설정집(Lorebook)**: 작품별 인물, 세계관, 사건, 아이템 설정을 등록하고 AI 프롬프트에 자동 반영
- **AI 집필 보조 (BYOK / 로컬 Ollama)**: 장면 이어쓰기, 대사·문체 윤문, 회차 플롯 및 클리프행어 설계
- **원고 내보내기**: 연재 플랫폼 붙여넣기용 `.txt`, 전자책 리더기용 **EPUB 3.0 (`.epub`)**, 전체 백업용 `.md` / `.json` 내보내기
- **검색·백업 복원**: 작품 안의 회차 본문 검색, `.json` 백업을 새 작품으로 불러오기
- **로컬 우선(Local-First) 프라이버시**: 원고는 사용자의 로컬 SQLite DB에만 저장되며 외부 서버로 수집되지 않습니다.

## 빠른 시작 (3줄 실행)

### 1) Python으로 실행 (Python 3.10 이상)

```bash
git clone https://github.com/ohhyeongeun/webnovel-studio-oss-starter.git
cd webnovel-studio-oss-starter
pip install -e ".[dev]" && webnovel-studio
```

실행 후 브라우저에서 `http://127.0.0.1:8000`에 접속하세요.
처음 실행하면 콘솔에 `admin` 계정의 임시 비밀번호가 표시됩니다. 재시작 후에도 같은 비밀번호를 쓰려면 실행 환경에 `WEBNOVEL_AUTH_PASSWORD`를 설정하세요 (최소 16자).

### 2) Docker로 원클릭 실행

```bash
docker compose up -d
```
Docker는 기본적으로 로컬 컴퓨터에서만 접근할 수 있습니다. 처음 실행 시 `docker compose logs webnovel-studio`에서 `admin` 계정의 임시 비밀번호를 확인하세요. 안정적으로 사용할 비밀번호는 `.env`에 `WEBNOVEL_AUTH_PASSWORD`로 설정할 수 있습니다.

데이터는 `./data` 폴더에 저장됩니다. 컨테이너는 시작할 때 이 폴더의 소유권을 앱 사용자(`appuser`, uid 1000)로 맞춘 뒤 그 사용자로 실행되므로, 폴더가 없거나 root 소유여도 그대로 시작할 수 있습니다.

작품 데이터 보호를 위해 모든 페이지와 API에 HTTP Basic 인증이 적용됩니다. 기본 인증은 HTTP 연결에서 암호화되지 않으므로, 로컬 네트워크를 벗어나 서비스할 때는 HTTPS 프록시 뒤에서 사용하세요.

Compose 설정은 `127.0.0.1:8000`에만 포트를 엽니다. 같은 와이파이의 다른 기기에서 쓰려면 포트 설정과 `WEBNOVEL_ALLOWED_HOSTS`에 그 주소를 직접 추가하세요.

## 보안 기본값

- 서버는 기본으로 `127.0.0.1`에서만 열리고, `WEBNOVEL_ALLOWED_HOSTS`에 없는 Host 헤더 요청은 거절합니다(DNS 리바인딩 방지).
- Gemini 키는 URL이 아니라 `x-goog-api-key` 헤더로 보내며, AI 오류 메시지에서는 키·토큰을 가립니다.
- 환경 변수의 AI 엔드포인트 주소는 `http`/`https`만 허용합니다.
- 웹 UI는 작품·회차·설정 이름을 화면에 넣기 전에 HTML 이스케이프합니다.

## AI 연동 안내 (Ollama / OpenAI / Gemini)

- **로컬 무료 모델 (Ollama)**: [Ollama](https://ollama.com)를 설치한 뒤 `ollama run qwen2.5:7b`를 실행하면 API 비용 없이 로컬에서 바로 사용할 수 있습니다.
- **클라우드 API (BYOK)**: 화면 우측 `AI 집필 보조` 탭에서 OpenAI(또는 OpenAI 호환 엔드포인트)나 Gemini API 키를 입력할 수 있습니다. 입력한 키는 사용자의 브라우저 로컬 저장소에만 보관됩니다.

## 프로젝트 구조

```text
webnovel-studio/
├── src/webnovel_studio/   # FastAPI 백엔드, SQLite DB, LLM 클라이언트, 웹 UI
├── prompts/               # 커스터마이징 가능한 웹소설 프롬프트 템플릿
├── tests/                 # pytest 단위·통합 테스트
├── .github/               # CI/CD 워크플로우, Issue/PR 템플릿
├── Dockerfile             # 컨테이너 이미지 정의
└── docker-compose.yml     # 로컬 실행용 Compose 파일
```

## 테스트 및 코드 검사

```bash
pytest
ruff check src tests
```

## 저작권 및 라이선스 안내

- **소스코드 라이선스**: 본 프로젝트의 소스코드에는 [MIT License](./LICENSE)가 적용됩니다.
- **사용자 창작물 권리**: 사용자가 WebNovel Studio를 이용해 작성·편집·생성한 모든 웹소설 원고와 설정집의 권리는 전적으로 사용자 본인에게 귀속됩니다.

## 기여하기

버그 제보, 프롬프트 템플릿 개선, 내보내기 포맷(EPUB 등) 추가 기여를 환영합니다. 자세한 절차는 [CONTRIBUTING.md](./CONTRIBUTING.md)를 참고해 주세요.
