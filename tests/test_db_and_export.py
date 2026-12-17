import io
import json
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from webnovel_studio.db import NovelDB
from webnovel_studio.exporter import (
    export_project_epub,
    export_project_json,
    export_project_markdown,
    format_korean_webnovel_txt,
)


def test_crud_and_exports(tmp_path: Path) -> None:
    db = NovelDB(tmp_path / "test.db")
    project = db.create_project("회귀자의 공방", "판타지", "장인이 회귀했다.", 5500)
    ep = db.create_episode(project["id"], "첫 망치질", content='"불을 지펴라."\n\n화덕이 타올랐다.')
    lore = db.create_lore(project["id"], "인물", "강현", "전설의 대장장이")

    assert len(db.list_projects()) == 1
    assert len(db.list_episodes(project["id"])) == 1
    assert lore["name"] == "강현"

    txt = format_korean_webnovel_txt([ep], project["title"])
    assert "《회귀자의 공방》" in txt
    assert "1화. 첫 망치질" in txt

    md = export_project_markdown(project, [ep], [lore])
    assert "## 설정집 (Lorebook)" in md
    assert "### [인물] 강현" in md

    parsed = json.loads(export_project_json(project, [ep], [lore]))
    assert parsed["project"]["title"] == "회귀자의 공방"
    assert len(parsed["episodes"]) == 1

    epub_bytes = export_project_epub(project, [ep], author="테스트 작가")
    with zipfile.ZipFile(io.BytesIO(epub_bytes), "r") as zf:
        infos = zf.infolist()
        assert infos[0].filename == "mimetype"
        assert infos[0].compress_type == zipfile.ZIP_STORED
        assert zf.read("mimetype") == b"application/epub+zip"
        assert "META-INF/container.xml" in zf.namelist()
        assert "OEBPS/content.opf" in zf.namelist()
        assert "OEBPS/nav.xhtml" in zf.namelist()
        ep_html = zf.read("OEBPS/ep_001.xhtml").decode("utf-8")
        assert "1화. 첫 망치질" in ep_html
        assert "화덕이 타올랐다." in ep_html


def test_epub_escapes_xml_special_characters() -> None:
    project = {
        "title": '검 & 마법 <1부> "서막"',
        "genre": "판타지 & 액션",
        "synopsis": "a < b & c > d",
    }
    episodes = [
        {
            "number": 1,
            "title": "<프롤로그> & 시작",
            "content": 'if a < b && c > d:\n"안녕 & <세계>"',
        }
    ]
    epub_bytes = export_project_epub(project, episodes, author='작가 <A & "B">')

    with zipfile.ZipFile(io.BytesIO(epub_bytes), "r") as zf:
        for name in (
            "META-INF/container.xml",
            "OEBPS/content.opf",
            "OEBPS/title.xhtml",
            "OEBPS/nav.xhtml",
            "OEBPS/ep_001.xhtml",
        ):
            xml_body = zf.read(name).decode("utf-8")
            ET.fromstring(xml_body)

        ep_xml = zf.read("OEBPS/ep_001.xhtml").decode("utf-8")
        assert "&lt;프롤로그&gt; &amp; 시작" in ep_xml
        assert "&lt;세계&gt;" in ep_xml


def test_parent_project_updated_at_touched_on_episode_delete_and_lore_changes(
    tmp_path: Path, monkeypatch
) -> None:
    ticks = iter(
        [
            "2026-01-01T00:00:01+00:00",
            "2026-01-01T00:00:02+00:00",
            "2026-01-01T00:00:03+00:00",
            "2026-01-01T00:00:04+00:00",
            "2026-01-01T00:00:05+00:00",
            "2026-01-01T00:00:06+00:00",
        ]
    )
    monkeypatch.setattr("webnovel_studio.db._utc_now", lambda: next(ticks))

    db = NovelDB(tmp_path / "touch.db")
    proj = db.create_project("타임스탬프 테스트")
    assert proj["updated_at"] == "2026-01-01T00:00:01+00:00"

    ep = db.create_episode(proj["id"], "1화")
    assert db.get_project(proj["id"])["updated_at"] == "2026-01-01T00:00:02+00:00"

    assert db.delete_episode(ep["id"]) is True
    assert db.get_project(proj["id"])["updated_at"] == "2026-01-01T00:00:03+00:00"

    lore = db.create_lore(proj["id"], "인물", "강현", "설명")
    assert db.get_project(proj["id"])["updated_at"] == "2026-01-01T00:00:04+00:00"

    db.update_lore(lore["id"], description="수정된 설명")
    assert db.get_project(proj["id"])["updated_at"] == "2026-01-01T00:00:05+00:00"

    assert db.delete_lore(lore["id"]) is True
    assert db.get_project(proj["id"])["updated_at"] == "2026-01-01T00:00:06+00:00"
