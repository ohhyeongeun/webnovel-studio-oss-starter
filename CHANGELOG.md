# Changelog

이 프로젝트는 [Semantic Versioning](https://semver.org/)을 따릅니다.

## [Unreleased]

### Fixed
- Docker Compose 첫 실행 시 `./data` 폴더가 root 소유로 만들어져 SQLite를 열지 못하고 서비스가 시작되지 않던 문제 (시작 시 데이터 폴더 소유권을 `appuser`로 넘긴 뒤 권한을 버리고 실행)
- 작품을 바꾼 뒤 이전 작품의 검색 응답이 늦게 도착하면 새 작품의 회차 목록을 덮어쓰던 문제
- 자동 저장 전에 회차 삭제를 시도했다가 삭제가 실패하면 저장되지 않은 편집 내용이 사라지던 문제

## [0.2.0] - 2026-12-16

### Added
- 작품 정보 수정(`PUT /api/projects/{id}`), 설정 항목 수정(`PUT /api/lore/{id}`), 회차 단건 조회 API
- 작품 안 회차 본문 검색(`GET /api/projects/{id}/search?q=`)
- `.json` 백업을 새 작품으로 불러오는 `POST /api/import`와 웹 UI의 "백업 불러오기" 버튼
- 보안·기능 테스트 12개 추가 (총 19개)

### Fixed
- 회차를 빠르게 바꿀 때 자동 저장이 다른 회차에 덮어쓰이던 문제
- SQLite 연결이 요청마다 닫히지 않던 문제
- 작품 제목에 한글·특수문자가 있을 때 내보내기 파일 이름이 깨지던 문제
- 프롬프트 템플릿에 모르는 `{변수}`가 있으면 AI 요청이 500 오류로 끝나던 문제

### Security
- Host 헤더 검사로 DNS 리바인딩 차단(`WEBNOVEL_ALLOWED_HOSTS`)
- Gemini API 키를 URL 대신 헤더로 전송, 오류 메시지의 키·토큰 가림
- 환경 변수로 넣는 AI 엔드포인트 주소를 `http`/`https`로 제한, 모델 이름·API 키 등 입력 길이 제한 추가

## [0.1.0] - 2026-12-12

### Added
- 작품·회차·설정집(인물/세계관/사건/아이템) 로컬 SQLite CRUD API
- 한국 웹소설 기준 공백 포함/제외 글자 수, 5,500자 목표 달성률, 대사 비율 분석기
- BYOK(OpenAI, Gemini) 및 로컬 LLM(Ollama) 기반 AI 집필 보조(이어쓰기·윤문·플롯 설계)
- `.txt` / `.md` / `.json` / **EPUB 3.0 (`.epub`)** 원고 내보내기
- `docs/LAUNCH_POSTS.md` 첫 릴리즈 커뮤니티 홍보글 템플릿
- 빌드 과정이 필요 없는 3단 웹소설 스튜디오 웹 UI
- Docker, GitHub Actions CI/Release 워크플로우, MIT 오픈소스 문서 세트
