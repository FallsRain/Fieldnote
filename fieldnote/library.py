"""Scholarly search and citation traversal. IDs remain stable for a project."""

import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from threading import Lock
from urllib.parse import quote, urlsplit

import requests

S2 = "https://api.semanticscholar.org/graph/v1/paper/"
FIELDS = "title,year,venue,citationCount,externalIds,abstract,authors"
AGENT = "Fieldnote/1.3 (+https://github.com/FallsRain/Fieldnote)"
ARXIV = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


def clean(s):
    return " ".join((s or "").split())


_last = {}
_guard = Lock()


def throttle(url):
    host = urlsplit(url).hostname or ""
    key = "arxiv.org" if host.endswith("arxiv.org") else host
    interval = 3.1 if key == "arxiv.org" else 1.1
    with _guard:
        now = time.monotonic()
        slot = max(now, _last.get(key, now - interval) + interval)
        _last[key] = slot
    if slot > now:
        time.sleep(slot - now)


def get(url, **params):
    throttle(url)
    r = requests.get(url, params=params, timeout=(5, 22), headers={"User-Agent": AGENT})
    r.raise_for_status()
    return r


def save(path, obj):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf8")
    temp.replace(path)


def parse_s2(p):
    ids = p.get("externalIds") or {}
    return dict(
        title=clean(p.get("title")),
        authors=[a["name"] for a in p.get("authors") or [] if a.get("name")],
        year=p.get("year"),
        venue=p.get("venue") or "",
        citations=p.get("citationCount"),
        abstract=clean(p.get("abstract")),
        s2=p.get("paperId"),
        doi=ids.get("DOI"),
        arxiv=ids.get("ArXiv"),
        dblp=ids.get("DBLP"),
    )


def parse_arxiv(text):
    for p in ET.fromstring(text).findall("{*}entry"):
        ax = p.findtext("{*}id").split("/")[-1]
        match = ARXIV.fullmatch(ax)
        if not match:
            continue
        yield dict(
            title=clean(p.findtext("{*}title")),
            authors=[clean(a.text) for a in p.findall("{*}author/{*}name") if a.text],
            arxiv=match[1],
            edition=ax if match[2] else None,
            year=int(p.findtext("{*}published")[:4]),
            abstract=clean(p.findtext("{*}summary")),
            doi=p.findtext("{*}doi"),
            venue=clean(p.findtext("{*}journal_ref")) or "arXiv",
        )


def crossref_authors(p):
    return [
        a.get("name") or ", ".join(filter(None, [a.get("family"), a.get("given")]))
        for a in p.get("author") or []
    ]


def arxiv_id(p):
    return p.get("edition") or p.get("arxiv") or ""


def cache_stem(k, p):
    ax = arxiv_id(p)
    match = ARXIV.fullmatch(ax)
    return f"{k}-{ax}" if match and match[2] else k


def link(p):
    if p.get("edition"):
        return "https://arxiv.org/abs/" + p["edition"]
    if p.get("doi"):
        return "https://doi.org/" + quote(p["doi"], safe="/.:_-")
    if p.get("arxiv"):
        return "https://arxiv.org/abs/" + p["arxiv"]
    if p.get("s2"):
        return "https://www.semanticscholar.org/paper/" + p["s2"]
    return p.get("url", "")


def source_id(p):
    if not any(p.get(k) for k in ("s2", "arxiv", "doi")):
        raise ValueError("No citation graph identifier")
    return p.get("s2") or ("ARXIV:" + p["arxiv"] if p.get("arxiv") else "DOI:" + p["doi"])


def identities(p):
    for k in ("s2", "doi", "arxiv"):
        if p.get(k):
            value = p[k].strip().lower()
            if k == "doi":
                value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value)
                if value.startswith("10.48550/arxiv."):
                    yield ("arxiv", re.sub(r"v\d+$", "", value.split(".", 2)[-1]))
            if k == "arxiv":
                value = re.sub(r"v\d+$", "", value)
            yield (k, value)
    yield ("title", clean(p["title"]).casefold(), p.get("year"))


class Library:
    def __init__(self, folder):
        self.root = Path(folder)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "papers.json"
        self.papers = json.loads(self.path.read_bytes()) if self.path.exists() else {}
        self.index = {identity: k for k, p in self.papers.items() for identity in identities(p)}
        self.edges = set()
        self.edgefile = self.root / "citations.json"
        if self.edgefile.exists():
            self.edges.update(map(tuple, json.loads(self.edgefile.read_bytes())))
        self.cooldown = {}
        self.pages = {}
        self.attempted_editions = set()

    def pin(self, ids):
        """Resolve external index records in batches before their first full-text read."""
        pending = {}
        for k in map(str, ids):
            p = self.papers.get(k, {})
            ax = arxiv_id(p)
            if not ARXIV.fullmatch(ax) or p.get("edition") or k in self.attempted_editions:
                continue
            # A legacy local document cannot be relabelled as a newer revision.
            if any((self.root / "papers" / f"{k}.{ext}").exists() for ext in ("json", "pdf")):
                continue
            pending[ax] = k
        for start in range(0, len(pending), 50):
            group = list(pending)[start : start + 50]
            self.attempted_editions.update(pending[ax] for ax in group)
            try:
                feed = get(
                    "https://export.arxiv.org/api/query", id_list=",".join(group), max_results=len(group)
                )
                records = [p for p in parse_arxiv(feed.content) if p["arxiv"] in group and p["edition"]]
            except (requests.RequestException, ET.ParseError, ValueError, AttributeError, TypeError):
                continue
            if records:
                self.add(records)

    def add(self, records):
        ids = []
        for item in records:
            if not item.get("title") or not link(item):
                continue
            versioned = ARXIV.fullmatch(item.get("arxiv") or "")
            if versioned and versioned[2]:
                item = dict(item, arxiv=versioned[1], edition=versioned[0])
            keys = list(identities(item))
            k = next((self.index[x] for x in keys if x[0] != "title" and x in self.index), None)
            if not k and keys[-1] in self.index:
                candidate = self.index[keys[-1]]
                previous = dict(
                    (x[0], x[1]) for x in identities(self.papers[candidate]) if x[0] != "title"
                )
                conflicts = any(
                    kind in previous and previous[kind] != value
                    for kind, value in keys[:-1]
                    if kind in ("doi", "arxiv")
                )
                if not conflicts:
                    k = candidate
            if not k:
                k = str(len(self.papers) + 1)
            p = self.papers.setdefault(k, {})
            if (
                p
                and item.get("edition")
                and not p.get("edition")
                and any((self.root / "papers" / f"{k}.{ext}").exists() for ext in ("json", "pdf"))
            ):
                ids.append(k)
                continue
            if p.get("edition") and (
                (item.get("edition") and p["edition"] != item["edition"])
                or clean(p["title"]).casefold() != clean(item["title"]).casefold()
            ):
                ids.append(k)
                continue
            # Keep one edition per shelf. Never splice in another version's abstract
            # or reuse old metadata when the canonical record has been retitled.
            if item.get("edition") and not p.get("edition"):
                if p and clean(p["title"]).casefold() != clean(item["title"]).casefold():
                    for field in ("doi", "venue", "publication", "pdf", "year"):
                        p.pop(field, None)
                    p["previous_title"] = p["title"]
                for field in ("title", "abstract", "authors", "edition", "arxiv"):
                    p[field] = item.get(field)
            if item.get("doi") and (p.get("doi") or "").lower().startswith("10.48550/arxiv."):
                p["doi"] = item["doi"]
            for name, value in item.items():
                if p.get("edition") and name in ("title", "abstract", "authors", "edition", "arxiv"):
                    continue
                if value is not None and (not p.get(name) or (name == "venue" and p[name] == "arXiv")):
                    p[name] = value
            for key in keys:
                self.index[key] = k
            ids.append(k)
        save(self.path, self.papers)
        return list(dict.fromkeys(ids))

    def view(self, ids):
        return [
            [k, p["title"], p.get("year"), p.get("venue"), p.get("citations")]
            for k in ids
            for p in [self.papers[k]]
        ]

    def search(self, query, source="scholar", year="", order="cited", offset=0, limit=20, venue=""):
        offset = max(0, int(offset))
        limit = min(100, max(1, int(limit)))
        key = (source, query, str(year), order, venue)
        if source in ("acl", "cvf", "pmlr"):
            from .archives import search

            return self.view(self.add(search(source, venue, query, offset, limit)))
        if source == "local":
            from .analysis import similar

            return self.view(similar(self, query)[offset : offset + limit])
        if source == "scholar":
            if key not in self.pages:
                self.pages[key] = ([], None)
            ids, token = self.pages[key]
            if not ids or (token and len(ids) < offset + limit):
                args = dict(
                    query=query,
                    fields=FIELDS,
                    year=year or None,
                    venue=venue or None,
                    token=token,
                    sort={"cited": "citationCount:desc", "recent": "publicationDate:desc"}.get(order),
                )
                result = get(S2 + "search/bulk", **args).json()
                ids += self.add(parse_s2(p) for p in result.get("data", []))
                self.pages[key] = (ids, result.get("token"))
            return self.view(ids[offset : offset + limit])
        if source == "hf":
            r = get("https://huggingface.co/api/papers/search", q=query, limit=offset + limit).json()
            return self.view(
                self.add(
                    dict(
                        title=p["title"],
                        arxiv=p["id"],
                        year=int(p["publishedAt"][:4]),
                        abstract=p.get("summary"),
                        venue="arXiv",
                    )
                    for item in r[offset:]
                    for p in [item["paper"]]
                    if not year or p["publishedAt"][:4] >= str(year)[:4]
                )
            )
        if source == "crossref":
            if re.match(r"^10\.\d{4,9}/", query):
                p = get("https://api.crossref.org/works/" + quote(query, safe="/")).json()["message"]
                return self.view(
                    self.add(
                        [
                            dict(
                                title=p["title"][0],
                                authors=crossref_authors(p),
                                doi=p["DOI"],
                                year=p.get("published", {"date-parts": [[None]]})["date-parts"][0][0],
                                venue=(p.get("container-title") or [""])[0],
                                abstract=clean(re.sub("<[^>]+>", " ", p.get("abstract", ""))),
                                citations=p.get("is-referenced-by-count"),
                            )
                        ]
                    )
                )
            args = {"query.title": query, "rows": limit, "offset": offset}
            if year:
                args["filter"] = "from-pub-date:" + str(year)[:4]
            if venue:
                args["query.container-title"] = venue
            results = get("https://api.crossref.org/works", **args).json()["message"]["items"]
            return self.view(
                self.add(
                    dict(
                        title=p["title"][0],
                        authors=crossref_authors(p),
                        doi=p["DOI"],
                        venue=(p.get("container-title") or [""])[0],
                        year=p["published"]["date-parts"][0][0],
                        abstract=clean(re.sub("<[^>]+>", " ", p.get("abstract", ""))),
                        citations=p.get("is-referenced-by-count"),
                    )
                    for p in results
                    if p.get("title") and p.get("published")
                )
            )
        if source == "arxiv":
            ax = re.fullmatch(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})", query, re.I)
            if ax:
                r = get("https://export.arxiv.org/api/query", id_list=ax[1])
                return self.view(self.add(parse_arxiv(r.content)))
            q = 'all:"' + query.replace('"', "") + '"'
            if year:
                y = str(year).split("-")
                q += f" AND submittedDate:[{y[0]}01010000 TO {y[-1] or '2099'}12312359]"
            r = get(
                "https://export.arxiv.org/api/query",
                search_query=q,
                start=offset,
                max_results=limit,
                sortBy="submittedDate" if order == "recent" else "relevance",
                sortOrder="descending",
            )
            return self.view(self.add(parse_arxiv(r.content)))
        if source == "openalex":
            filters = {"from_publication_date": str(year)[:4] + "-01-01"} if year else {}
            r = get(
                "https://api.openalex.org/works",
                search=query,
                per_page=limit,
                page=offset // limit + 1,
                filter=",".join(f"{k}:{v}" for k, v in filters.items()) or None,
            ).json()
            papers = []
            for w in r["results"]:
                tokens = sorted(
                    (n, t) for t, idx in (w.get("abstract_inverted_index") or {}).items() for n in idx
                )
                papers.append(
                    dict(
                        title=w["title"],
                        authors=[
                            (a.get("author") or {}).get("display_name")
                            for a in w.get("authorships") or []
                        ],
                        year=w["publication_year"],
                        url=w["id"],
                        doi=(w.get("doi") or "").removeprefix("https://doi.org/"),
                        citations=w.get("cited_by_count"),
                        venue=(
                            ((w.get("primary_location") or {}).get("source") or {}).get("display_name")
                        ),
                        abstract=" ".join(t for _, t in tokens),
                    )
                )
            return self.view(self.add(papers))
        if source == "dblp":
            result = get(
                "https://dblp.org/search/publ/api", q=query, h=limit, f=offset, format="json"
            ).json()
            return self.view(
                self.add(
                    dict(
                        title=x["info"]["title"].rstrip("."),
                        year=int(x["info"]["year"]),
                        doi=x["info"].get("doi"),
                        venue=x["info"].get("venue"),
                        url=x["info"]["url"],
                    )
                    for x in result["result"]["hits"].get("hit", [])
                )
            )
        if source == "openreview":
            result = get(
                "https://api.openreview.net/notes",
                limit=limit,
                offset=offset,
                **{"content.title": query},
            ).json()
            return self.view(
                self.add(
                    dict(
                        title=n["content"]["title"]["value"],
                        abstract=n["content"].get("abstract", {}).get("value", ""),
                        venue=n["content"].get("venue", {}).get("value", "OpenReview"),
                        url="https://openreview.net/forum?id=" + n["id"],
                    )
                    for n in result["notes"]
                )
            )
        raise ValueError("Unknown source")

    def trace(self, paper, direction="references", limit=20, offset=0):
        k = str(paper)
        field = {"references": "citedPaper", "citations": "citingPaper"}[direction]
        r = get(
            S2 + quote(source_id(self.papers[k]), safe=":") + "/" + direction,
            fields=FIELDS,
            limit=min(int(limit), 100),
            offset=int(offset),
        ).json()
        ids = self.add(parse_s2(row[field]) for row in r["data"] if row.get(field))
        for i in ids:
            self.edges.add((k, i) if direction == "references" else (i, k))
        save(self.edgefile, sorted(self.edges))
        return self.view(ids)
