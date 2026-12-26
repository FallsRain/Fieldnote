<div align="center">

<img src="fieldnote/wordmark.svg" width="352" alt="Fieldnote">

[![Offline tests](https://github.com/FallsRain/Fieldnote/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/FallsRain/Fieldnote/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-356e80)](pyproject.toml)
[![HTML, Markdown and RIS](https://img.shields.io/badge/HTML_%C2%B7_Markdown_%C2%B7_RIS-006b61)](docs/report.png)

**Explore a field. Open the passage behind a claim. Keep the papers worth reading.**

**English** · [简体中文](README.zh-CN.md)　|　[Quick start](#quick-start) · [Report preview](docs/report.png) · [Search API](docs/search.md)

</div>

Fieldnote is a terminal research agent for AI literature. Ask a question in English or Chinese. It searches academic indexes, follows citations, reads papers and writes a **Chinese report** you can explore offline. Paper search works without a model key. Writing and follow-ups use DeepSeek.

> How do researchers decide which training examples to keep for fine-tuning? What changes when they select individual tokens?

![Opening the passage on ssToken, adding the paper to the reading list and jumping back to the discussion](docs/reader.gif)

In a generated report, click the citation next to **ssToken** to read how the authors weight each token. Choose **加入待读** to save the paper to your reading list, then jump back to the discussion. [View a report screenshot](docs/report.png)

## Quick start

Install from source in a Python 3.10+ environment.

```bash
git clone https://github.com/FallsRain/Fieldnote.git
cd Fieldnote
python -m pip install .
fieldnote --out runs/attention
```

### Start with a paper

At the `fieldnote ›` prompt, try these commands in the new workspace. They work without a DeepSeek key.

```text
/search https://arxiv.org/abs/1706.03762
/read 1
/read 1 scaled dot-product
/local 1706.03762
```

The first search brings *Attention Is All You Need* onto your shelf. `/read 1` shows its abstract. Add a phrase to find passages in the paper, downloading the text if needed. `/local` searches the shelf offline. In an existing workspace, use the returned **@number**.

### Ask a research question

Type a question directly at the same prompt. Fieldnote asks for a key with hidden input on the first model call, or reads `DEEPSEEK_API_KEY` from the environment.

```text
How have researchers reduced the cost of attention since @1? Explain the main approaches and recent work.
/open
```

The report starts with the research questions, explains what individual methods change, and covers recent work at the end. Click a citation to see the available abstract or passage. The paper detail shows both the report reference **[n]** and the stable shelf ID **@n**. Use the latter in questions.

### Continue where you left off

```text
/history
/budget 1.50
Which methods preserve exact attention? Walk through their algorithms and equations.
/open 2
/quit
```

The first report stays in place. A follow-up reuses the library, notes and previous answer, then writes `report-2.html` and `report-2.md`. The default **¥1.00 CNY** budget covers estimated model usage across the workspace. If you have spent ¥0.90, setting `/budget 1.50` leaves about ¥0.60. Actual billing may differ.

Return with `fieldnote --out runs/attention`. Use `/resume` for unfinished work, `/help` for commands, and a fresh directory for a different topic. Run one process per directory.

## Read and export

| In the offline report | What you can do |
| --- | --- |
| Inline citation | Inspect the passage, switch to another excerpt, or open the publisher or PDF link. |
| 文献索引 · References | Filter by chapter, title, venue, year or shelf ID. Jump back to the first mention in each chapter. |
| 待读 · Reading list | Mark papers while reading. Click **待读**, then **导出 RIS** to export the visible results for Zotero. The selection lasts until you reload or close the page. |
| 打印 / PDF | Print the report with its full bibliography. |

RIS includes the metadata available on the shelf. Check missing authors and publication details after import. For important results, compare the cited passage with the experiment and its original table.

## Run from a script

```bash
# JSON paper search, no model key
fieldnote-search "graph neural networks" --combine --limit 5 --out runs/graphs
fieldnote-search --metrics --out runs/graphs

# One-shot report and follow-up
fieldnote "How do graph neural networks handle heterophily?" --out runs/graphs
fieldnote "Compare the aggregation rules in the cited methods." --out runs/graphs --follow --budget 1.50

# Rebuild an existing edition offline
fieldnote --out runs/graphs --render 1
```

If a run stops early, continue with `fieldnote --out runs/graphs --resume --budget 1.50`.

Use `--model deepseek-flash` (default) or `--model deepseek-v4-pro`. `--turns` limits model calls per invocation, including screening and writing (default 24). For unattended generation, set the key in the environment. See the [search guide](docs/search.md) for venue filters, dates, identifiers, caching and Python examples.

## How Fieldnote researches a topic

1. **Find the vocabulary.** The agent tries several searches, screens candidates against the question and follows references and citing papers.
2. **Revisit coverage.** Survey outlines and taxonomy passages suggest additional terms and research directions. The agent revises its working notes as it reads.
3. **Read the methods.** It can look up equations, algorithms, experimental sections and PDF tables, then request more passages during drafting.
4. **Publish locally.** The renderer connects paper IDs to publication metadata, excerpts and chapter links. Markdown and HTML come from the same draft.

Sources include Semantic Scholar, arXiv, OpenAlex, Crossref, DBLP, OpenReview, Hugging Face Papers and proceedings from ACL Anthology, CVF and PMLR. Access to papers and available budget affect coverage.

<details>
<summary><strong>Workspace files and privacy</strong></summary>

| Files | Contents |
| --- | --- |
| `report.html`, `report.md`, `original.md` | Reading copy, linked Markdown and raw model output |
| `screening.md`, `sources.md`, `research.md` | Screening decisions, reading locations and research notes when available |
| `papers.json`, `citations.json`, `publications.json` | Shelf, citation edges and publication records |
| `session.json`, `retrieval.jsonl`, `reads.log` | Model calls, usage, search attempts and cache activity |
| `papers/`, `notes/` | Cached text, PDFs and agent notes |

Public indexes receive search terms or paper IDs. DeepSeek receives questions, notes and retrieved material during generation. Keep workspace files and keys private. Check embedded excerpts before sharing an HTML report.

</details>

## Development

Run the offline tests with `python -m unittest discover -s tests -v`. They use temporary workspaces and simulated model responses.

[Console](fieldnote/console.py) · [Agent loop](fieldnote/agent.py) · [Research notes](fieldnote/research.py) · [Paper reader](fieldnote/reader.py) · [Writing](fieldnote/writing.py) · [HTML template](fieldnote/report.html)
