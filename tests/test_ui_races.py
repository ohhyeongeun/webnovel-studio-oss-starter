import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = REPO_ROOT / "src" / "webnovel_studio" / "static" / "index.html"
HARNESS = Path(__file__).with_name("ui_race_harness.js")


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js가 필요합니다")
def test_ui_search_and_delete_races() -> None:
    result = subprocess.run(
        ["node", str(HARNESS), str(INDEX_HTML)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ALL PASS" in result.stdout
