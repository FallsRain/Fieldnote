"""Pair venue and year from the same record, keeping retrieval metadata intact."""

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from difflib import get_close_matches
from html import unescape

import requests

from .library import arxiv_id, clean, get, save

SHORT = {
    "Annual International ACM SIGIR Conference on Research and Development in Information Retrieval in the Asia Pacific Region": "SIGIR-AP",
    "International ACM SIGIR Conference on Research and Development in Information Retrieval": "SIGIR",
    "International Conference on Learning Representations": "ICLR",
    "International Conference on Machine Learning": "ICML",
    "Annual Meeting of the Association for Computational Linguistics": "ACL",
    "Conference on Empirical Methods in Natural Language Processing": "EMNLP",
    "IEEE International Conference on Computer Vision": "ICCV",
    "Advances in Neural Information Processing Systems": "NeurIPS",
    "Neural Information Processing Systems": "NeurIPS",
    "IEEE Conference on Computer Vision and Pattern Recognition": "CVPR",
    "ACM Multimedia": "ACM MM",
    "ACM International Conference on Multimedia": "ACM MM",
    "AAAI Conference on Artificial Intelligence": "AAAI",
    "North American Chapter of the Association": "NAACL",
    "Nations of the Americas Chapter of the Association": "NAACL",
    "Monthly Notices of the Royal Astronomical Society": "MNRAS",
    "Journal of Artificial Intelligence Research": "JAIR",
}


def short(name):
    name = clean(name)
    if "workshop" in name.lower():
        return name
    findings = re.search(r"Findings of .*?\b([A-Z]{3,10})\s+20\d\d", name)
    if findings:
        return "Findings of " + findings[1]
    for full, abbr in SHORT.items():
        if full.lower() in name.lower():
            return ("Findings of " if "findings" in name.lower() else "") + abbr
    acronym = re.search(r"\(([A-Z][A-Z0-9]{2,10})\)$", name)
    return acronym[1] if acronym else re.sub(r"^(?:Proceedings of (?:the )?)?(?:20\d\d )?", "", name)


def method_names(raw, papers):
    """Link repeated unambiguous method names, leaving the model's prose untouched."""
    names = {}
    for k in set(re.findall(r"\[\[(\d+)\]\]", raw)) & papers.keys():
        p = papers[k]
        title, sep, _ = clean(p["title"]).partition(":")
        aliases = [title] if sep and len(title.split()) <= 4 else []
        aliases += re.findall(r"\(([A-Z][A-Z0-9-]{2,})\)", title)
        abstract = clean(p.get("abstract"))
        aliases += re.findall(
            r"(?:we (?:introduce|propose|present|develop)|named|called) ([A-Z][A-Za-z0-9-]{2,})[ ,.]",
            abstract,
        )
        aliases += [s.upper() for s in re.findall(r"we present ([a-z]{3,}) \(short for", abstract)]
        for name in aliases:
            if name in raw and (sum(c.isupper() for c in name) >= 2 or name == title):
                names.setdefault(name, set()).add(k)
    return {name: next(iter(ids)) for name, ids in names.items() if len(ids) == 1}


def inline_names(raw, papers):
    aliases = method_names(raw, papers)
    if not aliases:
        return raw
    pattern = re.compile(
        r"(?<![A-Za-z0-9_-])(?:"
        + "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
        + r")(?![A-Za-z0-9_-])"
    )

    chunks = re.split(r"(\$\$.*?\$\$|\$[^$\n]+\$|\x60[^\x60]*\x60)", raw, flags=re.S)
    for i in range(0, len(chunks), 2):
        for match in reversed(list(pattern.finditer(chunks[i]))):
            name = match[0]
            marker = "[[" + aliases[name] + "]]"
            tail = chunks[i][match.end() :]
            # Move a sentence-final reference next to its method rather than doubling it.
            if re.match(r"(?:\*\*)?\s*" + re.escape(marker), tail):
                continue
            before, _, after = tail.partition(marker)
            if after and not re.search(r"[。！？\n]", before) and not pattern.search(before):
                tail = before + after
            chunks[i] = chunks[i][: match.end()] + marker + tail
    return "".join(chunks)


def label(p):
    if p.get("publication"):
        pub = p["publication"]
        name = short(pub["venue"])
        return name if str(pub["year"]) in name else f"{name} {pub['year']}"
    venue = clean(p.get("venue"))
    year = p.get("year") or "年份待核"
    if venue.lower().startswith("arxiv") or venue == "CoRR" or (p.get("arxiv") and not venue):
        return f"arXiv {year}"
    if (
        not venue
        or venue.lower() == "openreview"
        or re.search("submission|withdraw|reject", venue, re.I)
    ):
        return f"出处待核 {year}"
    # A merged record can pair a venue with the preprint's upload date.
    if p.get("arxiv") and p.get("s2") and not re.search(r"\b20\d\d\b", venue):
        return f"{short(venue)} 年份待核，arXiv 20{p['arxiv'][:2]}"
    return short(venue) if str(year) in short(venue) else f"{short(venue)} {year}"


def normalize(title):
    return re.sub(r"[\W_]", "", title.casefold())


def proceedings(papers, pubs):
    """Match complete titles in the official virtual conference programmes."""
    years = {}
    for k, p in papers.items():
        if k in pubs or not p.get("arxiv") or not p.get("year"):
            continue
        for y in (p["year"], p["year"] + 1):
            if 2020 <= y <= date.today().year:
                years.setdefault(y, {}).setdefault(normalize(p["title"]), []).append(k)
    for year, titles in years.items():
        for name in ("ICLR", "ICML", "NeurIPS"):
            host = f"https://{name.lower()}.cc"
            try:
                html = get(f"{host}/virtual/{year}/papers.html").text
            except requests.RequestException:
                continue
            links = re.findall(
                r'<a href="(/virtual/\d+/(?:loc/[^/]+/)?(?:poster|oral)/\d+)">([^<]+)</a>', html
            )
            catalogue = {normalize(unescape(title)): host + path for path, title in links}
            for title, keys in titles.items():
                for k in keys:
                    if k in pubs:
                        continue
                    if title in catalogue:
                        pubs[k] = dict(venue=name, year=year, url=catalogue[title])
                        continue
                    # Some camera-ready titles change. Require independent venue and abstract evidence.
                    p = papers[k]
                    abstract = normalize(p.get("abstract") or "")
                    if short(p.get("venue")) != name or len(abstract) < 300:
                        continue
                    for near in get_close_matches(title, catalogue, n=1, cutoff=0.85):
                        try:
                            page = normalize(unescape(get(catalogue[near]).text))
                        except requests.RequestException:
                            continue
                        if abstract[:200] in page:
                            pubs[k] = dict(venue=name, year=year, url=catalogue[near])


def crossref(p):
    rows = get(
        "https://api.crossref.org/works",
        **{
            "query.title": clean(p["title"]),
            "rows": 4,
            "select": "title,container-title,published,DOI,type",
        },
    ).json()["message"]["items"]
    for row in rows:
        if row.get("type") not in ("proceedings-article", "journal-article"):
            continue
        if not row.get("title") or normalize(row["title"][0]) != normalize(p["title"]):
            continue
        if not row.get("container-title") or not row.get("published"):
            continue
        year = row["published"]["date-parts"][0][0]
        if p.get("year") and abs(year - p["year"]) > 3:
            continue
        return dict(venue=row["container-title"][0], year=year, url="https://doi.org/" + row["DOI"])


def enrich(lib, ids):
    path = lib.root / "publications.json"
    pubs = json.loads(path.read_bytes()) if path.exists() else {}
    for k in ids:
        if k in pubs and pubs[k].get("edition") != lib.papers[k].get("edition"):
            pubs.pop(k)
    papers = {k: lib.papers[k] for k in ids if k in lib.papers and k not in pubs}
    by_ax = {p["arxiv"]: k for k, p in papers.items() if p.get("arxiv")}
    for start in range(0, len(by_ax), 50):
        group = list(by_ax)[start : start + 50]
        try:
            data = get(
                "https://export.arxiv.org/api/query",
                id_list=",".join(arxiv_id(papers[by_ax[ax]]) for ax in group), max_results=len(group)
            )
            for entry in ET.fromstring(data.content).findall("{*}entry"):
                url = entry.findtext("{*}id") or ""
                ax = re.sub(r"v\d+$", "", url.split("/")[-1])
                if ax in by_ax:
                    edition = papers[by_ax[ax]].get("edition")
                    if edition and edition != url.split("/")[-1]:
                        continue
                comment = clean(entry.findtext("{*}comment"))
                if ax not in by_ax or re.search(
                    "submitted|submission|withdraw|reject|under review|workshop", comment, re.I
                ):
                    continue
                match = re.search(
                    r"(?:^|accepted (?:to|by|at) |published (?:at|in) )((?:Findings of )?[A-Z][A-Za-z0-9]{1,10})[ -]?(20\d\d)\b",
                    comment,
                )
                if match and (
                    match[1] in SHORT.values()
                    or match[1]
                    in {"ECCV", "COLM", "COLING", "IJCAI", "KDD", "AISTATS", "ICASSP", "WACV", "SIGIR"}
                ):
                    pubs[by_ax[ax]] = dict(venue=match[1], year=int(match[2]), url=url, note=comment)
        except (requests.RequestException, ET.ParseError):
            pass
    proceedings(papers, pubs)
    for k, p in papers.items():
        if k in pubs:
            continue
        try:
            hit = crossref(p)
            if hit:
                pubs[k] = hit
        except requests.HTTPError as exc:
            if exc.response.status_code == 429:
                break
        except (requests.RequestException, ValueError, KeyError, TypeError, IndexError):
            continue
    for k in papers.keys() & pubs.keys():
        if papers[k].get("edition"):
            pubs[k]["edition"] = papers[k]["edition"]
    save(path, pubs)
    for k in ids:
        if k in pubs:
            lib.papers[k]["publication"] = pubs[k]
