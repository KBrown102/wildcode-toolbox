"""把同一文件夹里的 txt 章节按阅读顺序合成 EPUB 3（同时带 NCX 目录，兼容旧阅读器）。"""

from __future__ import annotations

import html
import io
import os
import re
import unicodedata
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BOOK_EXTS = {"txt"}
EBOOK_MAX_CHAPTERS = 1000
EBOOK_MAX_TOTAL_BYTES = 64 * 1024 * 1024
EBOOK_MAX_CHAPTER_BYTES = 8 * 1024 * 1024

SKIP_BOOK_NAMES = {"desktop.ini", "thumbs.db", "readme.txt", "说明.txt"}

_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_CHAPTER_RE = re.compile(r"第\s*([0-9零〇一二两三四五六七八九十百千万]+)\s*[章节回集卷部篇话]")
_LEADING_NUM_RE = re.compile(r"^\s*0*(\d{1,5})(?:\D|$)")
_FRONT_RE = re.compile(r"^(楔子|序章|序幕|序言|自序|总序|前言|引子|引子章|开篇)")
_BACK_RE = re.compile(r"^(尾声|终章|后记|大结局|番外|附录|跋)")
_INVALID_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class EbookError(ValueError):
    """文件夹不能转成电子书，或内容读取失败。"""


def parse_cn_number(text: str) -> int:
    """把 1–99999 的中文数字（含混合阿拉伯数字）转成整数；解析不了返回 0。"""
    raw = unicodedata.normalize("NFKC", str(text or "")).strip()
    if not raw:
        return 0
    if raw.isdigit():
        return int(raw)
    total = 0
    section = 0
    number = 0
    for ch in raw:
        if ch.isdigit():
            number = number * 10 + int(ch)
        elif ch in _CN_DIGITS:
            number = _CN_DIGITS[ch]
        elif ch in ("十", "百", "千"):
            unit = _CN_UNITS[ch]
            section += (number if number else 1) * unit
            number = 0
        elif ch == "万":
            section = (section + number) * 10000
            total += section
            section = 0
            number = 0
        else:
            return 0
    return total + section + number


def _natural_tokens(text: str) -> tuple[tuple[int, Any], ...]:
    parts = re.split(r"(\d+)", unicodedata.normalize("NFKC", text).casefold())
    tokens: list[tuple[int, Any]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            tokens.append((0, int(part)))
        else:
            tokens.append((1, part))
    return tuple(tokens)


def chapter_sort_key(name: str) -> tuple[Any, ...]:
    """章节文件名排序：序/楔子在前，正文按 第N章 的数字排，番外/后记放最后。"""
    stem = os.path.splitext(str(name or ""))[0].strip()
    norm = unicodedata.normalize("NFKC", stem)
    tokens = _natural_tokens(stem)
    folded = stem.casefold()
    if _FRONT_RE.match(norm):
        return (0, 0, tokens, folded)
    match = _CHAPTER_RE.search(norm)
    if match:
        number = parse_cn_number(match.group(1))
        return (1, number if number > 0 else 10 ** 9, tokens, folded)
    leading = _LEADING_NUM_RE.match(norm)
    if leading:
        return (1, int(leading.group(1)), tokens, folded)
    if _BACK_RE.match(norm):
        return (3, 0, tokens, folded)
    return (2, 0, tokens, folded)


def scan_chapters(folder: Path, rel_prefix: str = "") -> list[dict[str, Any]]:
    """扫描文件夹第一层的 txt 章节，按阅读顺序返回（带内部 _abs 字段）。"""
    chapters: list[dict[str, Any]] = []
    try:
        with os.scandir(folder) as it:
            for entry in it:
                name = entry.name
                if name.startswith(".") or name.casefold() in SKIP_BOOK_NAMES:
                    continue
                if os.path.splitext(name)[1].lower().lstrip(".") not in BOOK_EXTS:
                    continue
                try:
                    if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                rel = f"{rel_prefix}/{name}" if rel_prefix else name
                chapters.append({
                    "name": name,
                    "path": rel,
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                    "_abs": str(Path(folder) / name),
                })
    except OSError as exc:
        raise EbookError("读取文件夹失败") from exc
    chapters.sort(key=lambda item: chapter_sort_key(item["name"]))
    return chapters


def chapter_meta(chapters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """去掉内部字段，给接口返回用。"""
    return [
        {"name": c["name"], "path": c["path"], "size": c["size"], "mtime": c["mtime"]}
        for c in chapters
    ]


def decode_text(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    elif raw.startswith(b"\xef\xbb\xbf"):
        text = raw.decode("utf-8-sig", errors="replace")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("gb18030", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INVALID_XML_RE.sub("", text)
    return text.replace("\x00", "")


def _xml_escape(value: str) -> str:
    return html.escape(str(value), quote=True)


def _chapter_title(name: str) -> str:
    return os.path.splitext(name)[0].strip() or name


def _paragraphs_html(text: str, title: str) -> str:
    lines = text.split("\n")
    first_idx = 0
    while first_idx < len(lines) and not lines[first_idx].strip():
        first_idx += 1
    # 正文第一行如果就是章节标题，省掉重复的一行
    if first_idx < len(lines):
        first = lines[first_idx].strip()
        if first == title or (len(first) <= 40 and _CHAPTER_RE.fullmatch(first.replace(" ", ""))):
            first_idx += 1
    out: list[str] = []
    for line in lines[first_idx:]:
        clean = line.strip(" \t\u3000")
        if not clean:
            continue
        out.append(f"<p>{_xml_escape(clean)}</p>")
    return "".join(out) or '<p class="empty">（本章没有正文）</p>'


def _xhtml_page(title: str, body: str, css_href: str = "../style.css") -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">\n'
        '<head>\n'
        '  <meta charset="utf-8"/>\n'
        f'  <title>{_xml_escape(title)}</title>\n'
        f'  <link rel="stylesheet" type="text/css" href="{_xml_escape(css_href)}"/>\n'
        '</head>\n'
        f'{body}\n'
        '</html>\n'
    )


def build_epub(title: str, chapters: list[dict[str, Any]]) -> bytes:
    """根据章节列表生成 EPUB 字节；调用前章节需带 _abs。"""
    book_title = str(title or "").strip() or "未命名电子书"
    if len(chapters) < 2:
        raise EbookError("这个文件夹里至少要有两个 txt 章节文件")
    if len(chapters) > EBOOK_MAX_CHAPTERS:
        raise EbookError(f"章节太多了（最多 {EBOOK_MAX_CHAPTERS} 个 txt）")

    total_declared = 0
    for item in chapters:
        try:
            total_declared += int(item.get("size") or 0)
        except (TypeError, ValueError):
            pass
    if total_declared > EBOOK_MAX_TOTAL_BYTES:
        raise EbookError("这些章节加起来太大了，超过 64 MB，不适合在文件站里直接转成电子书")

    rendered: list[tuple[str, str, str]] = []
    used_bytes = 0
    for item in chapters:
        path = Path(str(item.get("_abs") or ""))
        name = str(item.get("name") or path.name)
        chapter_title = _chapter_title(name)
        try:
            size = path.stat().st_size
            with path.open("rb") as fh:
                raw = fh.read(EBOOK_MAX_CHAPTER_BYTES + 1)
        except OSError as exc:
            raise EbookError(f"读取章节失败：{name}") from exc
        truncated = len(raw) > EBOOK_MAX_CHAPTER_BYTES
        raw = raw[:EBOOK_MAX_CHAPTER_BYTES]
        used_bytes += len(raw)
        if used_bytes > EBOOK_MAX_TOTAL_BYTES:
            raise EbookError("这些章节加起来太大了，超过 64 MB，不适合在文件站里直接转成电子书")
        text = decode_text(raw)
        if truncated:
            text += "\n\n（本章文件过大，电子书只收录了前 8 MB。）"
        body = (
            '<body epub:type="bodymatter">\n'
            '  <section class="chapter" epub:type="chapter">\n'
            f'    <h1 class="chapter-title">{_xml_escape(chapter_title)}</h1>\n'
            f'    <div class="chapter-body">{_paragraphs_html(text, chapter_title)}</div>\n'
            '  </section>\n'
            '</body>'
        )
        rendered.append((name, chapter_title, _xhtml_page(chapter_title, body)))

    book_id = "urn:uuid:" + str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        "wildcode-fstation-ebook:" + book_title + "|" + "|".join(title for _, title, _ in rendered),
    ))
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    css = (
        "html, body { margin: 0; padding: 0; }\n"
        "body { padding: 1.2em 6% 2em; line-height: 1.85; font-family: \"Songti SC\", \"STSong\", \"Noto Serif CJK SC\", serif; }\n"
        "h1.chapter-title { margin: 1.2em 0 1.1em; font-size: 1.35em; line-height: 1.5; text-align: center; font-weight: 700; }\n"
        "p { margin: 0 0 .42em; text-indent: 2em; font-size: 1em; }\n"
        "p.empty { text-indent: 0; text-align: center; color: #777; }\n"
        ".title-page { margin-top: 24%; text-align: center; }\n"
        ".title-page h1 { margin: 0 0 .8em; font-size: 2em; letter-spacing: .06em; }\n"
        ".title-page p { text-indent: 0; color: #666; font-size: .95em; }\n"
    )

    title_body = (
        '<body epub:type="frontmatter">\n'
        '  <section class="title-page">\n'
        f'    <h1>{_xml_escape(book_title)}</h1>\n'
        f'    <p>共 {len(rendered)} 章</p>\n'
        '  </section>\n'
        '</body>'
    )
    title_xhtml = _xhtml_page(book_title, title_body, "style.css")

    # nav.xhtml（EPUB 3 目录）
    nav_items = "\n".join(
        f'        <li><a href="text/ch{idx:04d}.xhtml">{_xml_escape(chapter_title)}</a></li>'
        for idx, (_, chapter_title, _) in enumerate(rendered, 1)
    )
    nav_xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<!DOCTYPE html>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="zh-CN" lang="zh-CN">\n'
        '<head>\n'
        '  <meta charset="utf-8"/>\n'
        f'  <title>{_xml_escape(book_title)} · 目录</title>\n'
        '  <link rel="stylesheet" type="text/css" href="style.css"/>\n'
        '</head>\n'
        '<body>\n'
        '  <nav epub:type="toc" id="toc">\n'
        '    <h1>目录</h1>\n'
        '    <ol>\n'
        '      <li><a href="title.xhtml">书名页</a></li>\n'
        f'{nav_items}\n'
        '    </ol>\n'
        '  </nav>\n'
        '</body>\n'
        '</html>\n'
    )

    # toc.ncx（EPUB 2 兼容）
    nav_points = ["    <navPoint id=\"nav-title\" playOrder=\"1\"><navLabel><text>书名页</text></navLabel>"
                  "<content src=\"title.xhtml\"/></navPoint>"]
    for idx, (_, chapter_title, _) in enumerate(rendered, 1):
        nav_points.append(
            f'    <navPoint id="nav-{idx}" playOrder="{idx + 1}">'
            f'<navLabel><text>{_xml_escape(chapter_title)}</text></navLabel>'
            f'<content src="text/ch{idx:04d}.xhtml"/></navPoint>'
        )
    toc_ncx = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="zh-CN">\n'
        '  <head>\n'
        f'    <meta name="dtb:uid" content="{_xml_escape(book_id)}"/>\n'
        '    <meta name="dtb:depth" content="1"/>\n'
        '    <meta name="dtb:totalPageCount" content="0"/>\n'
        '    <meta name="dtb:maxPageNumber" content="0"/>\n'
        '  </head>\n'
        f'  <docTitle><text>{_xml_escape(book_title)}</text></docTitle>\n'
        '  <navMap>\n' + "\n".join(nav_points) + '\n  </navMap>\n'
        '</ncx>\n'
    )

    manifest_items = [
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '    <item id="css" href="style.css" media-type="text/css"/>',
        '    <item id="title" href="title.xhtml" media-type="application/xhtml+xml"/>',
    ]
    spine_items = ['    <itemref idref="title"/>']
    for idx in range(1, len(rendered) + 1):
        manifest_items.append(
            f'    <item id="ch{idx:04d}" href="text/ch{idx:04d}.xhtml" media-type="application/xhtml+xml"/>'
        )
        spine_items.append(f'    <itemref idref="ch{idx:04d}"/>')

    content_opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid" xml:lang="zh-CN">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="bookid">{_xml_escape(book_id)}</dc:identifier>\n'
        f'    <dc:title>{_xml_escape(book_title)}</dc:title>\n'
        '    <dc:language>zh-CN</dc:language>\n'
        f'    <meta property="dcterms:modified">{modified}</meta>\n'
        '  </metadata>\n'
        '  <manifest>\n' + "\n".join(manifest_items) + '\n  </manifest>\n'
        '  <spine toc="ncx">\n' + "\n".join(spine_items) + '\n  </spine>\n'
        '</package>\n'
    )

    container_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '  <rootfiles>\n'
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        '  </rootfiles>\n'
        '</container>\n'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # mimetype 必须是 zip 里的第一个文件，且不压缩
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        info.external_attr = 0o644 << 16
        zf.writestr(info, "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container_xml)
        zf.writestr("OEBPS/content.opf", content_opf)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml)
        zf.writestr("OEBPS/toc.ncx", toc_ncx)
        zf.writestr("OEBPS/style.css", css)
        zf.writestr("OEBPS/title.xhtml", title_xhtml)
        for idx, (_, _, page) in enumerate(rendered, 1):
            zf.writestr(f"OEBPS/text/ch{idx:04d}.xhtml", page)
    return buf.getvalue()