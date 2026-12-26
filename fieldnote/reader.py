"""Read source text at a requested location. Never download a URL supplied by the model."""

import json
import re
from urllib.parse import urlsplit

import pymupdf
import requests
from bs4 import BeautifulSoup

from .library import ARXIV, arxiv_id, cache_stem, clean, get, link, save, throttle


def pdf_file(lib, k, p):
    path = lib.root / "papers" / (cache_stem(k, p) + ".pdf")
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        url = p.get("pdf", "")
        ax = arxiv_id(p)
        if ARXIV.fullmatch(ax):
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
        if ax:
            with pymupdf.open(stream=content, filetype="pdf") as doc:
                stamp = re.search(r"arXiv:\s*(\d{4}\.\d{4,5}v\d+)", doc[0].get_text())
                if stamp and (stamp[1] != ax if "v" in ax else stamp[1].split("v")[0] != ax):
                    raise ValueError("下载的 PDF 与所选论文版本不同")
        path.write_bytes(content)
    return path


def pages(lib, k, p):
    cache = lib.root / "papers"
    cache.mkdir(exist_ok=True)
    path = cache / (cache_stem(k, p) + ".json")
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
    ax = arxiv_id(p)
    doc = []
    try:
        if not ARXIV.fullmatch(ax):
            raise ValueError("PDF only")
        r = get("https://arxiv.org/html/" + ax)
        actual = ARXIV.fullmatch(str(getattr(r, "url", "")).rstrip("/").split("/")[-1])
        if actual and actual[0] != ax and ("v" in ax or actual[1] != ax):
            raise ValueError("HTML 版本与题录不同，改读 PDF")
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


def check_abstract(paper, doc):
    """Reject a clearly unrelated cached abstract when revision metadata is absent."""
    if paper.get("edition") or not paper.get("abstract") or not paper.get("arxiv"):
        return
    abstract = " ".join(t for h, t in doc if h.strip().lower() == "abstract")
    if not abstract:
        return

    def terms(text):
        return set(re.findall(r"[a-z]{4,}", text.casefold()))

    a, b = terms(abstract), terms(paper["abstract"])
    shorter = min(len(a), len(b))
    if shorter >= 20 and len(a & b) < shorter * 0.35:
        raise ValueError("未标注版本的正文与题录摘要不一致，保留题录摘要，跳过正文")


def motivation(doc, chars):
    """Look for the authors' own account of the problem and earlier approaches."""
    if chars < 160:
        return None
    candidates = []
    for i, (heading, text) in enumerate(doc, 1):
        if not re.search(
            r"introduction|background|related work|motivation|^PDF page [12]$", heading, re.I
        ):
            continue
        for match in re.finditer(
            r"\b(?:build(?:ing|s)? (?:on|upon)|in contrast to|unlike|we (?:extend|replace|adapt|revisit)|"
            r"previous (?:work|methods|approaches)|existing (?:methods|approaches)|prior work|"
            r"to (?:address|overcome|avoid|alleviate) (?:these|this))\b",
            text,
            re.I,
        ):
            pos = text.rfind(". ", 0, match.start()) + 2
            start = pos if pos > 1 and match.start() - pos < chars // 2 else max(0, match.start() - 70)
            window = text[start : start + chars]
            score = (
                bool(re.search(r"\b(?:we |our |propos|introduc)", window, re.I)),
                bool(re.search(r"\[\d+|et al\.|\b[A-Z]{2,}\b", window)),
                len(window),
            )
            candidates.append((score, [i, heading, window]))
    return max(candidates, key=lambda pair: pair[0])[1] if candidates else None


def core_passages(doc, chars):
    """Sample the body across sections. Preserve the original page/paragraph offsets."""
    groups = {"method": [], "results": [], "conclusion": [], "other": []}
    parents = {m[1]: name for name, _ in doc if (m := re.match(r"^(\d+)\.?\s+\D", name))}
    appendix = re.compile(r"^\s*(?:appendix\b|supplementary\b|[A-Z]\.\d+)", re.I)
    mechanism = re.compile(
        r"\b(?:we (?:derive|define|introduce|propose|construct|compute|obtain|design|formulate)|"
        r"our (?:algorithm|method|approach)|update rule|objective function|given by|defined as)\b",
        re.I,
    )
    for i, (name, text) in enumerate(doc, 1):
        pdf = name.startswith("PDF page")
        heading = name.lower()
        parent = re.match(r"^(\d+)\.\d+", name)
        if parent:
            heading = parents.get(parent[1], "").lower() + " " + heading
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
            "experiment|evaluat|result|ablation|comparison|performance|accuracy|benchmark|empirical",
            heading,
        ):
            kind = "results"
        elif (
            re.search(
                "theorem|convergence|proof|algorithm|method|approach|propos|design|architecture|framework|protocol|formulation",
                heading,
            )
            or mechanism.search(text)
            or ("$" in text and "=" in text)
        ):
            kind = "method"
        elif re.search(r"\b(table|figure|outperform|improvement|accuracy)\b", text, re.I):
            kind = "results"
        else:
            kind = "other"
        groups[kind].append((i, name, text))

    def merit(row, kind):
        _, heading, text = row
        return (
            not appendix.search(heading),
            not re.search(r"background|preliminar|notation", heading, re.I),
            kind == "method" and bool(mechanism.search(text)),
            kind == "method" and ("=" in text or "algorithm" in text.lower()),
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

    for kind, rows in groups.items():
        rows.sort(key=lambda row: merit(row, kind), reverse=True)
    if groups["other"] and (
        not groups["method"]
        or (appendix.search(groups["method"][0][1]) and not appendix.search(groups["other"][0][1]))
    ):
        groups["method"].insert(0, groups["other"].pop(0))
    if groups["method"] and groups["results"]:
        groups["other"].clear()
    context = motivation(doc, min(750, chars // 5))
    if context:
        chars -= len(context[2])
    selected = [context] if context else []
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
    if section or find:
        lib.pin(papers)
    for key in papers:
        k = str(key)
        if k not in lib.papers:
            result[k] = dict(error="未知论文编号")
            continue
        p = lib.papers[k]
        entry = result[k] = dict(title=p["title"], url=link(p), year=p.get("year"), venue=p.get("venue"))
        if p.get("previous_title"):
            entry["previous_title"] = p["previous_title"]
            entry["abstract"] = p.get("abstract")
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
            check_abstract(p, doc)
            entry["source"] = (
                (
                    "https://arxiv.org/"
                    + ("pdf/" if doc[0][0].startswith("PDF page") else "html/")
                    + arxiv_id(p)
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
    lib.pin([k])
    pdf = pdf_file(lib, k, lib.papers[k])
    cache = pdf.parent
    with pymupdf.open(pdf) as doc:
        if not 1 <= page <= len(doc):
            raise ValueError("Page out of bounds")
        sheet = doc[page - 1]
        png = cache / f"{pdf.stem}-p{page}.png"
        sheet.get_pixmap(dpi=130).save(png)
        return dict(
            image_for_user=str(png.relative_to(lib.root)),
            text=sheet.get_text(sort=True),
            tables=[t.extract() for t in sheet.find_tables().tables],
        )
