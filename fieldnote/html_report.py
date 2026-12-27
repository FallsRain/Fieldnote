"""Standalone reading edition. Render local materials only."""
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from latex2mathml.converter import convert
from markdown_it import MarkdownIt
from mdit_py_plugins.dollarmath import dollarmath_plugin

from .library import arxiv_id, clean, link
from .publication import label


def mathml(tex, options):
    try:
        return convert(tex, display="block" if options["display_mode"] else "inline")
    except Exception:
        return "<code>" + escape(tex) + "</code>"


def external(url, text):
    if not url or urlsplit(url).scheme not in ("http", "https"):
        return ""
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(text)} ↗</a>'


def passage_html(text):
    """Render short inline formulas while keeping the surrounding extract literal."""
    parts = re.split(r"(\$[^$\n]{1,280}\$)", text)
    return "".join(
        mathml(s[1:-1], {"display_mode": False}) if i % 2 else escape(s)
        for i, s in enumerate(parts)
    )


def ris(paper):
    """Export known metadata only. A generic record does not imply peer review."""
    pub = paper.get("publication") or paper
    fields = [("TY", "GEN"), ("TI", paper["title"])]
    fields.extend(("AU", a) for a in paper.get("authors") or [] if isinstance(a, str))
    fields.extend([("PY", pub.get("year")), ("T2", pub.get("venue")), ("DO", paper.get("doi"))])
    url = link(paper)
    if url and urlsplit(url).scheme in ("http", "https"):
        fields.append(("UR", url))
    lines = [f"{tag}  - {clean(str(value))}" for tag, value in fields if value and clean(str(value))]
    return "\n".join(lines + ["ER  -", ""])


def write_html(path, body, ids, lib, locations, excerpts):
    md = MarkdownIt("commonmark", {"html": False}).enable("table")
    md.use(dollarmath_plugin, renderer=mathml)
    article = body.rsplit("\n\n## 参考文献\n\n", 1)[0] if ids else body
    doc = BeautifulSoup(md.render(article), "html.parser")
    title = doc.h1.extract().get_text() if doc.h1 else "学术调研报告"
    nav = []
    for i, h in enumerate(doc.select("h2"), 1):
        h["id"] = f"part-{i}"
        name = re.sub(r"^(?:[一二三四五六七八九十百]+、|\d+[.、]\s*)", "", h.get_text())
        if h.contents and isinstance(h.contents[0], str):
            h.contents[0].replace_with(re.sub(r"^(?:[一二三四五六七八九十百]+、|\d+[.、]\s*)", "", h.contents[0]))
        h["data-no"] = f"{i:02}"
        nav.append(f'<a href="#part-{i}" title="{escape(name)}"><b>{i:02}</b><span>{escape(name)}</span></a>')
    seen = set()
    for a in doc.select('a[href^="#ref-"]'):
        key = a["href"][5:]
        if not key.isdecimal() or not 1 <= int(key) <= len(ids):
            continue
        paper = lib.papers[ids[int(key)-1]]
        pointer = a.get("title", "").removeprefix("source-")
        if pointer and pointer in excerpts.get(ids[int(key)-1], {}):
            location, text = excerpts[ids[int(key)-1]][pointer]
            a["data-source"] = pointer
            a["data-place"] = location
        name = a.get_text().removesuffix(f"（{label(paper)} · {key}）")
        a.clear()
        a["class"] = "cite"
        a["title"] = clean(paper["title"])
        scope = (id(a.find_parent(["p", "li", "td"])), key)
        if pointer and scope in seen and name.startswith("《"):
            a["class"] = "cite pinpoint"
            a.string = "〔" + key + "·" + ("摘要" if pointer == "0" else pointer) + "〕"
            continue
        seen.add(scope)
        if name:
            a.append(name)
        meta = doc.new_tag("small")
        meta.string = f"{label(paper)} · {key}"
        a.append(meta)
    # Long groups of source links can be opened without leaving the paragraph.
    for first in doc.select("a.cite"):
        if first.parent.has_attr("data-bundle"):
            continue
        group = [first]
        node = first.next_sibling
        while node and str(node) == "、":
            sibling = node.next_sibling
            if not sibling or sibling.name != "a" or "cite" not in sibling.get("class", []):
                break
            group.append(sibling)
            node = sibling.next_sibling
        if len(group) < 3:
            continue
        button = doc.new_tag("button", attrs={"class":"show-refs", "aria-expanded":"false"})
        button.string = f"查看依据 · {len(group)}"
        bundle = doc.new_tag("span", attrs={"data-bundle":"", "hidden":""})
        first.insert_before(button)
        button.insert_after(bundle)
        for idx, a in enumerate(group):
            if idx:
                a.previous_sibling.extract()
                bundle.append("、")
            bundle.append(a.extract())
    refs = []
    years = set()
    for n, k in enumerate(ids, 1):
        p = lib.papers[k]
        year = str((p.get("publication") or {}).get("year") or p.get("year") or "")
        if re.fullmatch(r"[12][0-9]{3}", year):
            years.add(year)
        pdf = "https://arxiv.org/pdf/" + arxiv_id(p) if p.get("arxiv") else p.get("pdf")
        links = external(link(p), "论文主页") + external(pdf, "PDF")
        links += external(p.get("publication", {}).get("url"), "发表记录")
        material = locations.get(k, [])
        level = "原文片段" if any(x not in ("初筛摘要", "摘要") for x in material) else (
            "摘要" if material else "题录"
        )
        passages = "".join(
            f'<div hidden data-passage="{code}"><div class="meta">原文定位　{escape(place)}</div>'
            f'<blockquote lang="en">{passage_html(text)}</blockquote></div>'
            for code, (place, text) in excerpts.get(k, {}).items() if code != "0"
        )
        refs.append(
            f'<li id="ref-{n}" data-ris="{escape(ris(p))}">'
            '<button class="save" aria-pressed="false">'
            '<svg class="icon" aria-hidden="true"><use href="#i-bookmark"/></svg>'
            '<span>加入待读</span></button>'
            f'<div class="meta"><span>[{n}]　{escape(label(p))}</span> '
            f'<span class="type">{level}</span> <span class="shelf">书架 @{escape(k)}</span></div>'
            f'<h3>{escape(clean(p["title"]))}</h3><div class="links">{links}</div>'
            f'<div class="mentions"></div>'
            f'{passages}<details><summary>查看摘要</summary><p lang="en">{escape(clean(p.get("abstract")) or "未获取摘要")}</p></details></li>'
        )
    summary = []
    if nav:
        summary.append(f"<span>{len(nav)} 章</span>")
    if ids:
        summary.append(f'<a href="#library">{len(ids)} 篇参考文献</a>')
    if years:
        span = min(years) if len(years) == 1 else f"{min(years)}–{max(years)}"
        summary.append(f"<span>文献年份 {span}</span>")
    heading = escape(title)
    main, sep, subtitle = title.partition("：")
    if sep and main and subtitle:
        heading = f'{escape(main)}<span class="subtitle"><span>：</span>{escape(subtitle)}</span>'
    values = dict(
        title=escape(title), heading=heading, summary="".join(summary), article=str(doc),
        nav="".join(nav), count=str(len(ids)), refs="".join(refs),
    )
    values["wordmark"] = Path(__file__).with_name("wordmark.svg").read_text("utf8")
    template = Path(__file__).with_name("report.html").read_text("utf8")
    path.write_text(re.sub(r"{{(\w+)}}", lambda m: values[m[1]], template), "utf8")


