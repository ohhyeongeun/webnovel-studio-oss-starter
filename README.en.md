[한국어](README.md) | [English](README.en.md)

# WebNovel Studio

An **open-source AI-assisted web novel writing studio** tailored to the
Korean web novel writing environment. It stores manuscripts and setting
bibles safely in a local SQLite database, counts characters in real time with
and without spaces, manages character/worldbuilding setting bibles, and
supports BYOK (bring your own API key) and local LLM (Ollama) integration out
of the box.

## Key features

- **Editor tailored to Korean web novels**: real-time analysis of character
  counts with/without spaces, progress toward the episode goal (5,500
  characters by default), and dialogue ratio
- **Character/worldbuilding setting bible (Lorebook)**: register characters,
  worldbuilding, events, and items per work, automatically reflected in AI
  prompts
- **AI writing assistance (BYOK / local Ollama)**: continue a scene, polish
  dialogue and style, design episode plots and cliffhangers
- **Manuscript export**: `.txt` for pasting into serialization platforms,
  **EPUB 3.0 (`.epub`)** for e-book readers, and `.md` / `.json` for full
  backups
- **Search and backup restore**: search episode text within a work, import a
  `.json` backup as a new work
- **Local-first privacy**: manuscripts are stored only in the user's local
  SQLite DB and are not collected by any external server.

## Quick start (3-line run)

### 1) Run with Python (Python 3.10 or later)

```bash
git clone https://github.com/ohhyeongeun/webnovel-studio-oss-starter.git
cd webnovel-studio-oss-starter
pip install -e ".[dev]" && webnovel-studio
```

After starting it, open `http://127.0.0.1:8000` in your browser.
On first run, a temporary password for the `admin` account is shown in the
console. To keep using the same password after a restart, set
`WEBNOVEL_AUTH_PASSWORD` in the runtime environment (at least 16 characters).

### 2) One-click run with Docker

```bash
docker compose up -d
```
By default, Docker is accessible only from the local computer. On first run,
check the temporary password for the `admin` account in
`docker compose logs webnovel-studio`. A stable password can be set as
`WEBNOVEL_AUTH_PASSWORD` in `.env`.

Data is stored in the `./data` folder. At startup, the container adjusts the
ownership of this folder to the app user (`appuser`, uid 1000) and then runs
as that user, so it can start as-is even if the folder does not exist or is
owned by root.

To protect work data, HTTP Basic authentication is applied to all pages and
APIs. Basic authentication is not encrypted over an HTTP connection, so when
serving beyond the local network, use it behind an HTTPS proxy.

The Compose configuration opens the port only on `127.0.0.1:8000`. To use it
from another device on the same Wi-Fi, add that address to the port settings
and to `WEBNOVEL_ALLOWED_HOSTS` yourself.

## Security defaults

- The server opens only on `127.0.0.1` by default and rejects requests whose
  Host header is not in `WEBNOVEL_ALLOWED_HOSTS` (DNS rebinding protection).
- The Gemini key is sent in the `x-goog-api-key` header rather than the URL,
  and keys/tokens are masked in AI error messages.
- AI endpoint addresses from environment variables allow only `http`/`https`.
- The web UI HTML-escapes work, episode, and setting names before putting them
  on screen.

## AI integration guide (Ollama / OpenAI / Gemini)

- **Local free model (Ollama)**: install [Ollama](https://ollama.com), then run
  `ollama run qwen2.5:7b` to use it locally right away at no API cost.
- **Cloud API (BYOK)**: in the `AI 집필 보조` (AI writing assistance) tab on
  the right side of the screen, you can enter an OpenAI (or
  OpenAI-compatible endpoint) or Gemini API key. Entered keys are kept only in
  the user's browser local storage.

## Project structure

```text
webnovel-studio/
├── src/webnovel_studio/   # FastAPI backend, SQLite DB, LLM client, web UI
├── prompts/               # Customizable web novel prompt templates
├── tests/                 # pytest unit/integration tests
├── .github/               # CI/CD workflows, Issue/PR templates
├── Dockerfile             # Container image definition
└── docker-compose.yml     # Compose file for local runs
```

## Tests and code checks

```bash
pytest
ruff check src tests
```

## Copyright and license notice

- **Source code license**: this project's source code is under the
  [MIT License](./LICENSE).
- **Rights to user creations**: all rights to web novel manuscripts and
  setting bibles that the user writes, edits, or generates using WebNovel
  Studio belong entirely to the user.

## Contributing

Bug reports, prompt template improvements, and contributions adding export
formats (such as EPUB) are welcome. See [CONTRIBUTING.md](./CONTRIBUTING.md)
for details.
