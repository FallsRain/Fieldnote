"""Multi-source academic search, usable with or without a model."""

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path
from xml.etree.ElementTree import ParseError

import requests

from .library import Library, clean, link, save

TTL = 86400
DEFAULT = ["scholar", "arxiv", "hf", "openalex", "crossref"]
SOURCES = ("auto", *DEFAULT, "dblp", "openreview", "acl", "cvf", "pmlr", "local")
STOP = set("in the of on and for a an with to from is are by using".split())


def identifier(query):
    """Resolve complete identifiers only. Leave free-text queries intact."""
    text = query.strip('"')
    ax = re.fullmatch(
        r"(?:(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf|html)/)|arxiv:\s*)?"
        r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?(?:[?#].*)?",
        text, re.I,
    )
    if ax:
        return "10.48550/arXiv." + ax[1]
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text, flags=re.I)
    return doi if re.fullmatch(r"10\.\d{4,9}/\S+", doi) else ""


def route(query, source="auto", venue="", order="cited"):
    if source == "local":
        return "local", ["local"]
    if venue:
        if source in {"acl", "cvf", "pmlr"}:
            return "catalogue", [source, "scholar", "crossref"]
        if source != "auto":
            return "venue", [source] if source in {"scholar", "crossref"} else []
        for regex, name in [
            (r"20\d\d\.[a-z0-9-]+", "acl"),
            (r"(CVPR|ICCV|WACV)20\d\d", "cvf"),
            (r"v\d+", "pmlr"),
        ]:
            if re.fullmatch(regex, venue):
                return "catalogue", [name, "scholar", "crossref"]
        return "venue", ["scholar", "crossref"]
    if source != "auto":
        return "explicit", list(dict.fromkeys([source, *DEFAULT]))
    doi = identifier(query)
    if doi.lower().startswith("10.48550/arxiv."):
        return "preprint-id", ["arxiv", "openalex", "crossref"]
    if doi or query.startswith('"'):
        return "metadata", ["crossref", "dblp", "scholar", "arxiv"]
    if order == "recent" or re.search(r"\b(preprints?|recent|latest)\b|近期|最新", query, re.I):
        return "recent", ["arxiv", "hf", "openalex", "scholar"]
    if re.search(r"\b(survey|review|taxonomy|overview)\b|综述", query, re.I):
        return "overview", ["openalex", "scholar", "arxiv", "crossref", "hf"]
    return "topic", DEFAULT.copy()


def terms(s):
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", clean(s).casefold())) - STOP


def relevance(query, p):
    q = terms(query)
    if not q:
        return 0.0
    if clean(query).strip('"').casefold() == clean(p["title"]).casefold():
        return 1.0
    title = terms(p["title"])
    abstract = terms(p.get("abstract"))
    return round((0.70 * len(q & title) + 0.30 * len(q & (abstract | title))) / len(q), 5)


def matches_year(value, year):
    if not year:
        return True
    first, sep, last = str(year).partition("-")
    return bool(value and int(first or 0) <= int(value) <= int((last or 9999) if sep else first))


def cached(lib, source, q, params, log):
    if source == "local":
        log["cache"] = "bypass"
        if identifier(q):
            # IDs are not words in the title or abstract used by semantic search.
            k = lib.index.get(("doi", q.casefold()))
            if not k and q.lower().startswith("10.48550/arxiv."):
                k = lib.index.get(("arxiv", q.split(".", 2)[-1]))
            return lib.view([k]) if k and not params["offset"] else []
        return lib.search(q, source="local", **params)
    key = json.dumps([source, q, params], sort_keys=True, ensure_ascii=False)
    path = lib.root / "query-cache" / (hashlib.sha256(key.encode()).hexdigest() + ".json")
    try:
        data = json.loads(path.read_bytes())
        if (
            0 <= time.time() - data["stamp"] < TTL
            and data["key"] == key
            and data["titles"]
            and all(lib.papers[k]["title"] == title for k, title in data["titles"].items())
        ):
            log["cache"] = "hit"
            return lib.view(data["titles"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if lib.cooldown.get(source, 0) > time.monotonic():
        log["cache"] = "bypass"
        log["status"] = "cooldown"
        return []
    log["cache"] = "miss"
    rows = lib.search(q, source=source, **params)
    if rows:
        path.parent.mkdir(exist_ok=True)
        save(path, dict(key=key, stamp=time.time(), titles={r[0]: r[1] for r in rows}))
    return rows


def search(
    lib, query, source="auto", year="", order="cited", offset=0, limit=20, venue="", combine=False
):
    q = clean(query)
    if not q:
        raise ValueError("Enter a non-empty search query.")
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source}")
    if source == "local" and venue:
        raise ValueError("Local search does not support --venue. Use --source auto for a venue search.")
    if source in {"acl", "cvf", "pmlr"} and not venue:
        raise ValueError("A proceedings search requires --venue.")
    if year:
        year = str(year)
        if not re.fullmatch(r"\d{4}(?:-(?:\d{4})?)?", year) or (len(year) == 9 and year[:4] > year[-4:]):
            raise ValueError("Use a year or ascending range, e.g. 2024, 2024- or 2022-2024.")
    intent, plan = route(q, source, venue, order)
    if not plan:
        raise ValueError("This source does not support --venue. Use --source auto.")
    limit = max(1, min(100, int(limit)))
    params = dict(year=str(year), order=order, offset=max(0, int(offset)), limit=limit, venue=venue)
    if intent == "recent":
        params["order"] = "recent"
    doi = identifier(q)
    exact = bool(doi)
    lookup = doi or q.strip('"')
    if re.fullmatch(r"(CVPR|ICCV|WACV)20\d\d", venue) and "dblp" not in plan:
        plan.append("dblp")
    if not venue and source != "local":
        plan.append("local")
    found = {}
    steps = []
    start = time.perf_counter()
    for provider in plan:
        if provider == "local" and found:
            break
        t = time.perf_counter()
        step = {"source": provider, "status": "ok", "count": 0, "cache": "bypass"}
        steps.append(step)
        try:
            scoped = params.copy()
            cv = re.fullmatch(r"(CVPR|ICCV|WACV)(20\d\d)", venue)
            if cv and provider in ("scholar", "crossref", "dblp"):
                scoped.update(venue=cv[1], year=cv[2])
            name = f"{lookup} venue:{cv[1]}: year:{cv[2]}:" if cv and provider == "dblp" else lookup
            rows = cached(lib, provider, name, scoped, step)
            for row in rows:
                k = row[0]
                p = lib.papers[k]
                if provider == "local" and source != "local" and not exact:
                    # Shared generic vocabulary can produce irrelevant semantic neighbours.
                    keywords = terms(lookup)
                    corpus = terms(p.get("abstract")) | terms(p["title"])
                    if len(keywords & corpus) * 2 < len(keywords):
                        continue
                if not matches_year(p.get("year"), year):
                    continue
                if cv and provider in ("scholar", "crossref", "dblp"):
                    if p.get("year") != int(cv[2]) or not re.search(
                        r"\b" + cv[1] + r"\b", p.get("venue") or "", re.I
                    ):
                        continue
                elif (
                    venue
                    and provider in ("scholar", "crossref")
                    and clean(venue).casefold() != clean(p.get("venue")).casefold()
                ):
                    continue
                if exact and identifier(p.get("doi") or "").casefold() != doi.casefold():
                    if not p.get("arxiv") or identifier(p["arxiv"]).casefold() != doi.casefold():
                        continue
                step["count"] += 1
                sources = found.setdefault(k, [])
                if provider not in sources:
                    sources.append(provider)
            if not step["count"] and step["status"] == "ok":
                step["status"] = "empty"
        except (
            requests.RequestException,
            ParseError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
            OSError,
            ArithmeticError,
        ) as e:
            response = getattr(e, "response", None)
            status = getattr(response, "status_code", None)
            step["status"] = str(status or type(e).__name__)
            if status == 429 or (status and status >= 500) or isinstance(e, requests.Timeout):
                delay = str(getattr(response, "headers", {}).get("Retry-After", ""))
                lib.cooldown[provider] = time.monotonic() + max(15, int(delay) if delay.isdigit() else 0)
        finally:
            step["ms"] = round(1000 * (time.perf_counter() - t), 3)
        if found and (not combine and (len(found) >= limit or source != "auto" or exact)):
            break
    records = []
    for k, sources in found.items():
        p = lib.papers[k]
        records.append(
            dict(
                id=k,
                title=clean(p["title"]),
                year=p.get("year"),
                venue=p.get("venue") or "",
                url=link(p),
                citations=p.get("citations"),
                sources=sources,
                score=1.0 if exact else relevance(lookup, p),
            )
        )
    records.sort(key=lambda x: (x["score"], x["year"] or 0, x["citations"] or 0), reverse=True)
    if order == "recent" or intent == "recent":
        records.sort(key=lambda x: x["year"] or 0, reverse=True)
    counts = Counter(s["cache"] for s in steps)
    total = counts["hit"] + counts["miss"]
    report = dict(
        query=q,
        intent=intent,
        plan=plan,
        parameters=params,
        steps=steps,
        retrieved=sum(s["count"] for s in steps),
        unique=len(records),
        hits=counts["hit"],
        misses=counts["miss"],
        hit_rate=round(counts["hit"] / total, 4) if total else None,
        ms=round(1000 * (time.perf_counter() - start), 3),
        results=records[:limit],
    )
    with (lib.root / "retrieval.jsonl").open("a", encoding="utf8") as f:
        f.write(json.dumps(report, ensure_ascii=False) + "\n")
    return report


def metrics(root, session="session.json"):
    root = Path(root)
    path = root / "retrieval.jsonl"
    logs = (
        [json.loads(line) for line in path.read_text("utf8").splitlines() if line]
        if path.exists()
        else []
    )
    hits = sum(x["hits"] for x in logs)
    misses = sum(x["misses"] for x in logs)
    body = (
        Counter((root / "reads.log").read_text().splitlines())
        if (root / "reads.log").exists()
        else Counter()
    )
    data = json.loads((root / session).read_bytes()) if (root / session).exists() else {}
    calls = data.get("calls", [])
    usage = Counter(prompt_tokens=0, completion_tokens=0, prompt_cache_hit_tokens=0)
    for c in calls:
        for k in ("prompt_tokens", "completion_tokens", "prompt_cache_hit_tokens"):
            usage[k] += c["usage"].get(k, 0)
    return dict(
        searches=len(logs),
        hits=hits,
        misses=misses,
        hit_rate=hits / (hits + misses) if hits + misses else None,
        fulltext_hits=body["hit"],
        fulltext_misses=body["miss"],
        fulltext_hit_rate=body["hit"] / sum(body.values()) if body else None,
        calls=len(calls),
        unpriced_calls=sum(c.get("unpriced", False) for c in calls),
        **usage,
        estimated_cny=data.get("cost", 0),
    )


def main():
    cli = argparse.ArgumentParser(
        description="Search papers or inspect a Fieldnote workspace. No model key required."
    )
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("query", nargs="?", help="Topic, title or DOI")
    mode.add_argument("--metrics", action="store_true", help="Summarize cached searches and model usage")
    cli.add_argument("--out", default="study", help="Workspace directory (default: study)")
    cli.add_argument(
        "--source", choices=SOURCES, default="auto", help="Preferred index, or local for offline search"
    )
    cli.add_argument(
        "--venue", default="", help="Proceedings identifier such as CVPR2024, 2024.acl or v235"
    )
    cli.add_argument("--year", default="", help="Publication year or range, e.g. 2023-")
    cli.add_argument(
        "--limit", type=int, default=5, help="Maximum records returned (1 to 100, default: 5)"
    )
    cli.add_argument("--recent", action="store_true", help="Prefer recent papers")
    cli.add_argument(
        "--combine", action="store_true", help="Query all sources in the route before ranking"
    )
    cli.add_argument(
        "--session", default="session.json", help="Usage record for --metrics, e.g. session-2.json"
    )
    a = cli.parse_args()
    if not 1 <= a.limit <= 100:
        cli.error("--limit must be between 1 and 100")
    try:
        if a.metrics:
            result = metrics(a.out, a.session)
        else:
            result = search(
                Library(a.out),
                a.query,
                source=a.source,
                venue=a.venue,
                year=a.year,
                limit=a.limit,
                order="recent" if a.recent else "cited",
                combine=a.combine,
            )
    except (ValueError, OSError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
