"""Read source text at a requested location. Never download a URL supplied by the model."""

import json
import re
from urllib.parse import urlsplit

import pymupdf
import requests
from bs4 import BeautifulSoup

from .library import clean, get, link, save, throttle


def pdf_file(lib, k, p):
    path = lib.root / "papers" / (k + ".pdf")
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        url = p.get("pdf", "")
        ax = p.get("arxiv") or ""
        if re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", ax):
            url = "https://arxiv.org/pdf/" + ax
        trusted_archive = re.fullmatch(
            r"https://raw\.githubusercontent\.com/mlresearch/v[0-9]+/main/assets/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\.pdf",
            url or "",
        )
        if not trusted_archive and (
            not url
            or urlsplit(url).scheme != "https"
            or urlsplit(url).hostname
            not in {"arxiv.org", "aclanthology.org", "proceedings.mlr.press", "openaccess.thecvf.com"}
        ):
            raise ValueError("No verified full-text link")
        content = get(url).content
        if b"%PDF-" not in content[:1024]:
            raise ValueError("The publisher did not return a PDF")
        path.write_bytes(content)
    return path


def pages(lib, k, p):
    cache = lib.root / "papers"
    cache.mkdir(exist_ok=True)
    path = cache / (k + ".json")
    doc = None
    if path.exists():
        try:
            doc = json.loads(path.read_bytes())
        except ValueError:
            pass
    with (lib.root / "reads.log").open("a", encoding="utf8") as f:
        f.write("hit\n" if doc else "miss\n")
    if doc:
        return doc
    ax = p.get("arxiv", "")
    doc = []
    try:
        if not ax or not re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", ax):
            raise ValueError("PDF only")
        r = get("https://arxiv.org/html/" + ax)
        soup = BeautifulSoup(r.content, "html.parser")
        for m in soup.find_all("math"):
            m.replace_with(" $" + m.get("alttext", m.get_text()) + "$ ")
        section = "Abstract"
        for row in soup.select("article h2,article h3,article p,article figure,article .ltx_equation"):
            if row.name in {"h2", "h3"}:
                section = clean(row.get_text(" "))
                continue
            if row.find_parent("figure"):
                continue
            if row.get("class") and "ltx_equation" in row["class"] and row.find_parent("p"):
                continue
            text = clean(row.get_text(" "))
            if text:
                doc.append([section, text])
    except (requests.RequestException, ValueError):
        pass
    if len(doc) < 6:
        doc = []
        pdf = pdf_file(lib, k, p)
        with pymupdf.open(pdf) as file:
            for i, page in enumerate(file):
                doc.append([f"PDF page {i + 1}", page.get_text(sort=True)])
    save(path, doc)
    return doc


def core_passages(doc, chars):
    """Sample the body across sections. Preserve the original page/paragraph offsets."""
    groups = {"method": [], "results": [], "conclusion": [], "other": []}
    for i, (name, text) in enumerate(doc, 1):
        pdf = name.startswith("PDF page")
        heading = name.lower()
        if pdf:
            # PDF text has page markers but often lacks section metadata.
            heading = text[:500].lower()
            if (i == 1 and len(doc) > 1) or re.search(r"(?m)^\s*(references|bibliography)\s*$", heading):
                continue
        elif re.search(r"abstract|introduction|related work|references|acknowledg|bibliograph", heading):
            continue
        if len(text.strip()) < 35:
            continue
        if re.search("conclu|discussion|limitation", heading):
            kind = "conclusion"
        elif re.search(
            "theorem|convergence|proof|algorithm|method|approach|propos|design|architecture|framework|protocol|formulation",
            heading,
        ):
            kind = "method"
        elif re.search(
            "experiment|evaluat|result|ablation|comparison|performance|accuracy|benchmark|empirical",
            heading,
        ):
            kind = "results"
        elif re.search(r"\b(table|figure|outperform|improvement|accuracy)\b", text, re.I):
            kind = "results"
        else:
            kind = "other"
        groups[kind].append((i, name, text))

    def merit(row):
        text = row[2]
        return (
            bool(
                re.search(
                    r"outperform|compared (to|with)|improv(es|ement)|speedup|better than|theorem \d|we propose",
                    text,
                    re.I,
                )
            ),
            bool(re.search(r"\b(algorithm|table|we show)\b|\d%", text, re.I)),
            min(len(text), 700),
        )

    for rows in groups.values():
        rows.sort(key=merit, reverse=True)
    if not groups["method"] and groups["other"]:
        groups["method"].append(groups["other"].pop(0))
    if groups["method"] and groups["results"]:
        groups["other"].clear()
    selected = []
    while chars > 0:
        active = [rows for rows in groups.values() if rows]
        if not active:
            break
        for j, rows in enumerate(active):
            width = chars // (len(active) - j)
            if j < 2 and len(active) == 3 and active[-1] is groups["conclusion"]:
                width = chars * 2 // (5 - 2 * j)
            if width < 60 and selected:
                return selected
            i, name, text = rows.pop(0)
            width = max(1, width)
            hit = re.search(
                r"\b(table|theorem|algorithm|outperform|we propose|compared)\b|\d%", text, re.I
            )
            pos = (
                max(0, min(len(text) - width, hit.start() - width // 3))
                if hit and hit.start() >= width
                else 0
            )
            excerpt = text[pos : pos + width]
            selected.append([i, name, excerpt])
            chars -= len(excerpt)
            if chars <= 0:
                break
    return selected


def survey_passages(doc, chars):
    """Sample taxonomy prose and distinct headings, keeping original locators."""
    by_heading = {}
    cue = re.compile(
        r"\b(taxonomy|categorize\w*|categorise\w*|classif\w+|divide\w*|group\w* into|families|categories)\b",
        re.I,
    )
    for i, (name, text) in enumerate(doc, 1):
        if not text.strip() or re.search(r"references|bibliography|acknowledg|^abstract", name, re.I):
            continue
        hit = cue.search(text)
        if name not in by_heading or (hit and not by_heading[name][0]):
            by_heading[name] = (hit, i, text)
    ranked = sorted(by_heading.items(), key=lambda pair: not pair[1][0])
    result = []
    for name, (hit, i, text) in ranked:
        if chars <= 0:
            break
        pos = max(0, hit.start() - 100) if hit else 0
        excerpt = text[pos : pos + min(chars, 640 if hit else 300)]
        result.append([i, name, excerpt])
        chars -= len(excerpt)
    return result


def repository(lib, k, p, chars):
    """Only read README text from a public GitHub URL found in the paper."""
    text = p.get("abstract") or ""
    try:
        text += "\n" + "\n".join(t for _, t in pages(lib, k, p))
    except (ValueError, RuntimeError, requests.RequestException):
        pass
    repos = list(
        dict.fromkeys(
            x.removesuffix(".git")
            for x in re.findall(r"https?://github\.com/([\w-]+/[\w.-]+)", text, re.I | re.ASCII)
            if x.split("/")[-1] not in (".", "..")
        )
    )
    result = dict(title=p["title"], repositories=["https://github.com/" + x.rstrip(".") for x in repos])
    if not repos:
        return dict(result, error="正文中没有可识别的 GitHub 项目链接")
    repo = repos[0].rstrip(".")
    if not repo.split("/")[-1]:
        return dict(result, error="无效的项目链接")
    url = f"https://raw.githubusercontent.com/{repo}/HEAD/README.md"
    cache = lib.root / "papers" / f"{k}-README.md"
    if not cache.exists():
        throttle(url)
        with requests.get(url, timeout=(5, 15), stream=True, allow_redirects=False) as response:
            if response.status_code != 200:
                return dict(result, error=f"README HTTP {response.status_code}")
            cache.parent.mkdir(exist_ok=True)
            with cache.open("wb") as out:
                for chunk in response.iter_content(16384):
                    out.write(chunk[: 131072 - out.tell()])
                    if out.tell() >= 131072:
                        break
    return dict(
        result,
        source=url,
        passages=[[1, "README " + url, cache.read_text("utf8", errors="replace")[:chars]]],
    )


def read(lib, papers, section="", find="", start=1, chars=3500):
    result = {}
    for key in papers:
        k = str(key)
        if k not in lib.papers:
            result[k] = dict(error="未知论文编号")
            continue
        p = lib.papers[k]
        entry = result[k] = dict(title=p["title"], url=link(p), year=p.get("year"), venue=p.get("venue"))
        if not section and not find:
            entry["abstract"] = p.get("abstract") or "Abstract unavailable"
            continue
        try:
            width = max(1, min(int(chars), 24000))
            if section == "repository":
                result[k] = repository(lib, k, p, width)
                continue
            if section == "table":
                page = max(1, int(start))
                data = figure(lib, k, page)
                text = json.dumps(data["tables"], ensure_ascii=False) if data["tables"] else data["text"]
                entry["passages"] = [
                    [page, "PDF tables" if data["tables"] else "PDF page", text[:width]]
                ]
                continue
            doc = pages(lib, k, p)
            if not doc:
                raise ValueError("未解析出可读正文")
            entry["source"] = (
                (
                    "https://arxiv.org/"
                    + ("pdf/" if doc[0][0].startswith("PDF page") else "html/")
                    + p["arxiv"]
                )
                if p.get("arxiv")
                else p.get("pdf") or link(p)
            )
            entry["sections"] = list(dict.fromkeys(row[0] for row in doc))[:60]
            if section == "survey":
                entry["passages"] = survey_passages(doc, width)
                entry["abstract"] = p.get("abstract")
                continue
            if section == "contents":
                continue
            if section in ("all", "core") and not find and int(start) == 1:
                entry["passages"] = core_passages(doc, max(1, min(int(chars), 24000)))
                entry["selection"] = "分散摘取正文。可按章节、段号或关键词继续阅读。"
                if not entry["passages"]:
                    entry["abstract"] = p.get("abstract")
                continue
            matches = [
                i
                for i, (name, text) in enumerate(doc)
                if i >= int(start) - 1
                and (section in ("", "all", "core", "sequential") or section.lower() in name.lower())
                and (not find or find.lower() in text.lower())
            ]
            if not matches and find:
                entry["selection"] = "未找到关键词，可查看目录或改用其他关键词。"
            if not matches and not find and section not in ("", "all", "core", "sequential"):
                matches = [
                    i
                    for i, (_, text) in enumerate(doc)
                    if i >= int(start) - 1
                    and section.lower() in text.lower()
                    and (not find or find.lower() in text.lower())
                ]
                entry["selection"] = "章节名未匹配，以下为正文词语匹配位置。按目录中的章节名可精确打开。"
                if not matches:
                    entry["selection"] = "没有匹配，按目录重试或用 all 读取正文。"
                    entry["starts"] = {
                        name: next(i for i, (part, _) in enumerate(doc, 1) if name == part)
                        for name in entry["sections"]
                    }
            parts = []
            left = max(1, min(int(chars), 24000))
            for i in matches:
                name, text = doc[i]
                if left <= 0:
                    break
                needle = find or (section if "selection" in entry else "")
                pos = max(0, text.lower().find(needle.lower()) - left // 3) if needle else 0
                parts.append([i + 1, name, text[pos : pos + left]])
                left -= len(text) - pos
            entry["passages"] = parts
            if len(matches) > len(parts):
                entry["continue_at"] = matches[len(parts)] + 1
        except (ValueError, RuntimeError, OSError, requests.RequestException) as exc:
            entry.update(error=str(exc)[:140], abstract=p.get("abstract"))
    return result


def figure(lib, paper, page):
    k = str(paper)
    pdf = pdf_file(lib, k, lib.papers[k])
    cache = pdf.parent
    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= len(doc):
            raise ValueError("Page out of bounds")
        sheet = doc[page - 1]
        png = cache / f"{k}-p{page}.png"
        sheet.get_pixmap(dpi=130).save(png)
        return dict(
            image_for_user=str(png.relative_to(lib.root)),
            text=sheet.get_text(sort=True),
            tables=[t.extract() for t in sheet.find_tables().tables],
        )
