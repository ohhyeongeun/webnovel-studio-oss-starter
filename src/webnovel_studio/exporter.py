"""Export utilities for Korean web novel platforms, EPUB 3.0, and local backups."""

from __future__ import annotations

import html
import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any


def format_korean_webnovel_txt(episodes: list[dict[str, Any]], project_title: str) -> str:
    """Format episodes into clean TXT with mobile-friendly paragraph spacing."""
    blocks: list[str] = [f"《{project_title}》", ""]
    for ep in episodes:
        blocks.append(f"{ep['number']}화. {ep['title']}")
        blocks.append("")
        lines = [line.strip() for line in ep["content"].replace("\r\n", "\n").split("\n")]
        cleaned = "\n\n".join(line for line in lines if line)
        blocks.append(cleaned)
        blocks.append("\n" + "=" * 40 + "\n")
    return "\n".join(blocks).strip() + "\n"


def export_project_markdown(
    project: dict[str, Any],
    episodes: list[dict[str, Any]],
    lore_entries: list[dict[str, Any]],
) -> str:
    """Export the complete project, lorebook, and episodes as Markdown."""
    out: list[str] = [
        f"# {project['title']}",
        "",
        f"- **장르**: {project['genre']}",
        f"- **회차 목표 글자 수**: {project['target_chars']}자",
        "",
        "## 시놉시스",
        "",
        project["synopsis"] or "(작성된 시놉시스 없음)",
        "",
        "## 설정집 (Lorebook)",
        "",
    ]
    if not lore_entries:
        out.append("(등록된 설정 없음)")
    else:
        for item in lore_entries:
            tag_suffix = f" `{item['tags']}`" if item["tags"] else ""
            out.append(f"### [{item['category']}] {item['name']}{tag_suffix}")
            out.append("")
            out.append(item["description"] or "(설명 없음)")
            out.append("")

    out.extend(["## 본문", ""])
    for ep in episodes:
        out.append(f"### {ep['number']}화. {ep['title']}")
        out.append("")
        if ep["summary"]:
            out.append(f"> 회차 요약: {ep['summary']}")
            out.append("")
        out.append(ep["content"] or "(내용 없음)")
        out.append("")
    return "\n".join(out).strip() + "\n"


def export_project_json(
    project: dict[str, Any],
    episodes: list[dict[str, Any]],
    lore_entries: list[dict[str, Any]],
) -> str:
    """Export full structured JSON backup."""
    payload = {
        "schema_version": "1.0",
        "project": project,
        "lore_entries": lore_entries,
        "episodes": episodes,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def export_project_epub(
    project: dict[str, Any],
    episodes: list[dict[str, Any]],
    author: str = "WebNovel Studio Author",
) -> bytes:
    """Generate a standards-compliant EPUB 3.0 archive using only the stdlib."""
    book_id = f"urn:uuid:{uuid.uuid4()}"
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    esc_title = html.escape(project["title"])
    esc_author = html.escape(author)
    esc_genre = html.escape(project.get("genre", ""))
    esc_synopsis = html.escape(project.get("synopsis", "") or "시놉시스 없음")

    style_css = """body {
  font-family: "Noto Serif KR", "Batang", serif;
  line-height: 1.85;
  margin: 1.5em;
  color: #1e293b;
}
h1, h2 { font-family: "Noto Sans KR", sans-serif; line-height: 1.4; }
p { margin: 0 0 0.9em 0; text-indent: 0; }
.meta { color: #64748b; font-size: 0.9em; margin-bottom: 1.5em; }
"""

    container_xml = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

    title_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="ko" lang="ko">
<head>
  <meta charset="UTF-8"/>
  <title>{esc_title}</title>
  <link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
  <h1>{esc_title}</h1>
  <p class="meta">장르: {esc_genre} · 저자: {esc_author}</p>
  <p>{esc_synopsis}</p>
</body>
</html>
"""

    manifest_items = [
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '<item id="css" href="style.css" media-type="text/css"/>',
        '<item id="titlepage" href="title.xhtml" media-type="application/xhtml+xml"/>',
    ]
    spine_items = ['<itemref idref="titlepage"/>']
    nav_links = [f'<li><a href="title.xhtml">{esc_title} (표지)</a></li>']
    chapter_files: list[tuple[str, str]] = []

    for idx, ep in enumerate(episodes, start=1):
        ep_filename = f"ep_{idx:03d}.xhtml"
        ep_id = f"ep_{idx:03d}"
        heading = html.escape(f"{ep['number']}화. {ep['title']}")
        raw_lines = [line.strip() for line in ep["content"].replace("\r\n", "\n").split("\n")]
        paragraphs = "\n  ".join(f"<p>{html.escape(line)}</p>" for line in raw_lines if line)
        if not paragraphs:
            paragraphs = "<p>(내용 없음)</p>"

        ep_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="ko" lang="ko">
<head>
  <meta charset="UTF-8"/>
  <title>{heading}</title>
  <link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
  <h2>{heading}</h2>
  {paragraphs}
</body>
</html>
"""
        chapter_files.append((f"OEBPS/{ep_filename}", ep_xhtml))
        manifest_items.append(
            f'<item id="{ep_id}" href="{ep_filename}" media-type="application/xhtml+xml"/>'
        )
        spine_items.append(f'<itemref idref="{ep_id}"/>')
        nav_links.append(f'<li><a href="{ep_filename}">{heading}</a></li>')

    nav_xhtml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml"
      xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ko" lang="ko">
<head>
  <meta charset="UTF-8"/>
  <title>목차</title>
  <link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
  <nav epub:type="toc" id="toc">
    <h1>목차</h1>
    <ol>
      {"".join(nav_links)}
    </ol>
  </nav>
</body>
</html>
"""

    content_opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0"
         unique-identifier="pub-id" xml:lang="ko">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="pub-id">{book_id}</dc:identifier>
    <dc:title>{esc_title}</dc:title>
    <dc:creator>{esc_author}</dc:creator>
    <dc:language>ko</dc:language>
    <meta property="dcterms:modified">{modified}</meta>
  </metadata>
  <manifest>
    {"".join(manifest_items)}
  </manifest>
  <spine>
    {"".join(spine_items)}
  </spine>
</package>
"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        # EPUB spec requires 'mimetype' to be first and stored uncompressed
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container_xml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/style.css", style_css, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/title.xhtml", title_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/content.opf", content_opf, compress_type=zipfile.ZIP_DEFLATED)
        for path, body in chapter_files:
            zf.writestr(path, body, compress_type=zipfile.ZIP_DEFLATED)

    return buf.getvalue()
