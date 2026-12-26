# Searching papers

[README](../README.md) · [中文速查](#中文速查)

The CLI and the research agent use the same search function. Every command below returns JSON. Search runs without a language model. Public indexes can rate-limit requests.

```bash
fieldnote-search "10.48550/arXiv.1706.03762" --out runs/papers
fieldnote-search "https://arxiv.org/abs/1706.03762" --out runs/papers
fieldnote-search "1706.03762" --source local --out runs/papers
fieldnote-search "image segmentation" --venue CVPR2024 --out runs/papers
fieldnote-search "machine translation" --venue 2024.acl --out runs/papers
fieldnote-search "diffusion models" --year 2024- --recent --out runs/papers
fieldnote-search "graph neural networks" --combine --limit 10 --out runs/papers
```

The first three commands look up the same paper. Modern arXiv IDs, abstract links and PDF links resolve to the paper regardless of version suffix. A local lookup by ID uses the shelf index directly. To inspect a result interactively, run `fieldnote --out runs/papers` and type `/read` followed by the returned ID.

## Read a result

- `intent` and `plan` describe how the query was routed. `steps` lists the sources actually tried, with status, cache outcome, record count, and elapsed milliseconds. Check these when a query returns no papers.
- `retrieved` counts eligible records across sources. `unique` counts distinct library IDs. `results` contains up to `--limit` ranked records, each with its contributing sources.
- `score` measures query-term overlap with the title (70%) and the combined title and abstract (30%). An exact title or DOI match scores 1. Recent searches sort by year first.
- Use `--source` to set a preferred provider. Eligible alternatives may be tried when it returns no records. Use `--source local` for strictly offline lookup. Venue filters require a network source.
- Search results are cached per provider for 24 hours. Queries, article IDs and retrieved text can be sensitive. Keep the output directory private.

## Use from Python

```python
from fieldnote.gateway import metrics, search
from fieldnote.library import Library

library = Library("runs/papers")
batch = search(library, "graph neural networks", combine=True, limit=10)
for paper in batch["results"]:
    print(paper["title"], paper["url"])
print(metrics(library.root))
```

## Inspect usage

```bash
fieldnote-search --out runs/papers --metrics
fieldnote-search --out runs/selection --metrics --session session-2.json
```

Cache statistics cover the workspace. Model usage comes from the selected session, including earlier calls carried into a follow-up. A null hit rate means there were no eligible lookups. Local searches and skipped providers are excluded. `estimated_cny` includes priced calls only. `unpriced_calls` counts calls without a configured rate. Token counts include usage reported by all models.

## 中文速查

- 可以直接输入 DOI、现代格式的 arXiv 编号、摘要页或 PDF 链接。带版本号的链接按论文合并查询。加 `--source local` 可以离线按编号查找。使用同一目录启动 `fieldnote --out runs/papers` 后，用 `/read 编号` 读取对应记录。
- 直接传 DOI 可定位论文。用 `--venue CVPR2024`、`--venue 2024.acl` 或 `--venue v235` 指定会议目录。用 `--year 2024-` 查 2024 年以来的论文，`--recent` 优先展示近期结果。
- `--combine` 汇总路由中的多个来源再排序。通常 `--source` 表示首选来源，`--source local` 只查本地书架，不发出网络请求。
- `steps` 记录每次尝试的来源、状态、缓存和耗时。`retrieved`、`unique`、`results` 分别对应各来源的有效记录总数、去重后篇数与最终展示的条目。分数反映检索词与题名、摘要的重合程度。
- 每个来源分别缓存 24 小时。`--metrics` 汇总目录内的缓存活动。模型用量取自指定的会话文件，默认 `session.json`。追问的累计费用包含前次调用。`estimated_cny` 只累计已知单价的费用，`unpriced_calls` 单列未计价次数。输出目录包含查询词和原文片段，请妥善保管。
