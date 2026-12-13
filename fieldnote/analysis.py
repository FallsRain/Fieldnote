"""Local latent semantic indexing; no paid model calls."""

from collections import Counter, defaultdict
from itertools import combinations

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits


def vectors(lib, ids, query=None):
    text = [lib.papers[k]["title"] + " " + (lib.papers[k].get("abstract") or "")[:1500] for k in ids]
    v = TfidfVectorizer(stop_words="english", max_features=24000, ngram_range=(1, 2), sublinear_tf=True)
    counts = v.fit_transform(text)
    x = counts if query is None else v.transform([*text, query])
    if min(counts.shape) > 8:
        with threadpool_limits(limits=2):
            svd = TruncatedSVD(n_components=min(96, min(counts.shape) // 2), random_state=1).fit(counts)
            x = normalize(svd.transform(x))
    return x, counts, v.get_feature_names_out()


def similar(lib, query):
    keys = list(lib.papers)
    if not keys:
        return []
    x, _, _ = vectors(lib, keys, query)
    scores = x[:-1] @ x[-1:].T
    if hasattr(scores, "toarray"):
        scores = scores.toarray()
    return [keys[i] for i in np.argsort(-scores.flatten()) if scores[i, 0] > 0.001]


def analyze(lib, papers=None, clusters=None):
    keys = list(dict.fromkeys(map(str, papers))) if papers else list(lib.papers)
    if not keys:
        return {}
    x, counts, terms = vectors(lib, keys)
    n = min(len(keys), int(clusters or min(10, max(1, len(keys) ** 0.5))))
    with threadpool_limits(limits=2):
        model = KMeans(n_clusters=n, random_state=1, n_init=3).fit(x)
        dist = model.transform(x)
    groups = []
    for i in range(n):
        idx = np.where(model.labels_ == i)[0]
        if not len(idx):
            continue
        weights = np.asarray(counts[idx].mean(axis=0)).flatten()
        ranked = idx[np.argsort(dist[idx, i])]
        groups.append(
            dict(
                size=len(idx),
                terms=terms[np.argsort(-weights)[:8]].tolist(),
                examples=lib.view([keys[j] for j in ranked[:4]]),
                years=Counter(str(lib.papers[keys[j]].get("year")) for j in idx),
            )
        )
    refs = defaultdict(set)
    selected = set(keys)
    for a, b in lib.edges:
        if a in selected:
            refs[a].add(b)
    cited = Counter(i for targets in refs.values() for i in targets)
    pairs = Counter(pair for targets in refs.values() for pair in combinations(sorted(targets), 2))
    return dict(
        total=len(keys),
        topics=groups,
        observed_edges=sum(cited.values()),
        cited=cited.most_common(15),
        co_cited=pairs.most_common(10),
    )
