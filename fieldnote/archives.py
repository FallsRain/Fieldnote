"""Read official conference catalogues, retaining the publisher's article links."""

import re
import xml.etree.ElementTree as ET
from functools import lru_cache

from bs4 import BeautifulSoup

from .library import clean, get


@lru_cache(maxsize=4)
def catalogue(source, venue):
    if source == "acl" and re.fullmatch(r"20\d\d\.[a-z0-9-]+", venue):
        root = ET.fromstring(
            get(
                "https://raw.githubusercontent.com/acl-org/acl-anthology/master/data/xml/"
                + venue
                + ".xml"
            ).content
        )
        rows = []
        for v in root.findall("volume"):
            for p in v.findall("paper"):
                slug = f"{venue}-{v.get('id')}.{p.get('id')}"

                def txt(name, p=p):
                    return clean("".join(p.find(name).itertext())) if p.find(name) is not None else ""

                rows.append(
                    dict(
                        title=txt("title"),
                        year=int(venue[:4]),
                        venue=venue[5:].upper() + " " + v.get("id"),
                        abstract=txt("abstract"),
                        url=f"https://aclanthology.org/{slug}/",
                        pdf=f"https://aclanthology.org/{slug}.pdf",
                    )
                )
        return rows
    if source == "cvf" and re.fullmatch(r"(CVPR|ICCV|WACV)20\d\d", venue):
        host = "https://openaccess.thecvf.com"
        soup = BeautifulSoup(get(host + "/" + venue, day="all").content, "html.parser")
        return [
            dict(
                title=clean(a.get_text()),
                year=int(venue[-4:]),
                venue=venue[:-4],
                url=host + a["href"],
                pdf=host + a["href"].replace("/html/", "/papers/").replace(".html", ".pdf"),
            )
            for a in soup.select('.ptitle a[href^="/content"]')
        ]
    if source == "pmlr" and re.fullmatch(r"v\d{1,4}", venue):
        bib = get(f"https://proceedings.mlr.press/{venue}/assets/bib/bibliography.bib").content.decode()
        rows = []
        for block in bib.split("@InProceedings{")[1:]:
            d = dict(re.findall(r"^  (\w+)\s*=\s*\{(.*)\},?\s*$", block, re.M))
            if d.get("url") and d.get("title"):
                rows.append(
                    dict(
                        title=clean(d["title"].replace("{", "").replace("}", "")),
                        year=int(d["year"]),
                        venue=clean(d.get("booktitle")) or "PMLR " + venue,
                        abstract=clean(d.get("abstract")),
                        url=d["url"],
                        pdf=d.get("pdf"),
                    )
                )
        return rows
    raise ValueError("Use acl + 2024.acl, cvf + CVPR2024, or pmlr + v235")


def search(source, venue, query, offset, limit):
    terms = re.findall(r"\w+", query.lower())
    hits = [
        p
        for p in catalogue(source, venue)
        if all(t in (p["title"] + " " + p.get("abstract", "")).lower() for t in terms)
    ]
    hits.sort(key=lambda p: -sum(t in p["title"].lower() for t in terms))
    return hits[offset : offset + limit]
