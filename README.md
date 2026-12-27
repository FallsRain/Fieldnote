<div align="center">

<img src="fieldnote/wordmark.svg" width="352" alt="Fieldnote">

[![Offline tests](https://github.com/FallsRain/Fieldnote/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/FallsRain/Fieldnote/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-356e80)](pyproject.toml)
[![HTML, Markdown and RIS](https://img.shields.io/badge/HTML_%C2%B7_Markdown_%C2%B7_RIS-006b61)](docs/report.png)

**Explore a field. Open the passage behind a claim. Keep the papers worth reading.**

**English** · [简体中文](README.zh-CN.md)　|　[Quick start](#quick-start) · [Models](#choose-models) · [Report preview](docs/report.png) · [Search API](docs/search.md)

</div>

Fieldnote is a terminal research agent for AI literature. Ask a question in English or Chinese. It searches academic indexes, follows citations, reads papers and writes a **Chinese report** you can explore offline. Paper search works without a model key. Use DeepSeek by default or connect an OpenAI-compatible Chat Completions service.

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

At the `fieldnote ›` prompt, try these commands in the new workspace. They work without a model key.

```text
/search https://arxiv.org/abs/1706.03762
/read 1
/read 1 scaled dot-product
/local 1706.03762
```

The first search brings *Attention Is All You Need* onto your shelf. `/read 1` shows its abstract. Add a phrase to find passages in the paper, downloading the text if needed. `/local` searches the shelf offline. In an existing workspace, use the returned **@number**.

### Ask a research question

Type a question directly at the same prompt. With the default setup, Fieldnote reads `DEEPSEEK_API_KEY` or prompts for it with hidden input.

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

A follow-up reuses the library, notes and previous answer. Fieldnote saves it as `report-2.html` and `report-2.md`. Use `/open 1` to return to the first report.

Each workspace starts with a **¥1.00 CNY** budget. If `/history` shows ¥0.90 in estimated usage, `/budget 1.50` leaves ¥0.60 for the next question.

Run `fieldnote --out runs/attention` to return to this workspace. Use `/resume` to continue a run and `/help` to list commands. Give each concurrent task its own directory.

## Read and export

| In the offline report | What you can do |
| --- | --- |
| Contents | Expand a chapter to jump to a subsection. Collapse the sidebar to focus on the text. |
| Chapter references | Click the paper count beside a chapter heading to see the papers it cites. Use the return link above the list to resume reading. |
| Search | Press **Ctrl K** or **⌘ K** to find a section, passage or paper. Use the arrow keys and Enter to jump to a match. |
| Aa | Adjust the font size and typeface. Choose light, paper or dark mode. |
| Inline citation | Inspect the passage, switch to another excerpt, or open the publisher or PDF link. |
| 文献索引 · References | Filter by chapter, title, venue, year or shelf ID. Jump back to the first mention in each chapter. |
| 待读 · Reading list | Mark papers while reading. Click **待读**, then **导出 RIS** to export the visible results for Zotero. The selection lasts until you reload or close the page. |
| 打印 / PDF | Print the report with its full bibliography. |

The RIS export uses the titles, authors, publication details, DOIs and links on your shelf.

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

Resume from the last saved step with `fieldnote --out runs/graphs --resume --budget 1.50`.

`--turns` limits model calls per invocation across all stages (default 24). See the [search guide](docs/search.md) for venue filters, dates, identifiers, caching and Python examples.

## Choose models

Fieldnote uses `deepseek-flash` for all three stages by default. Set `--model` once for the whole run or pick a model for each stage.

```bash
# Use the default for research and screening, then write with Pro
fieldnote "How do attention mechanisms scale?" --write-model deepseek-v4-pro --out runs/mixed

# Use a local Chat Completions server for every stage
fieldnote --base-url http://localhost:8000/v1 --model my-model --price 0,0 --out runs/local

# Send only screening to the local server
fieldnote --screen-base-url http://localhost:8000/v1 --screen-model my-model --screen-price 0,0 --out runs/hybrid
```

Replace `my-model` with the model name your server exposes. Fieldnote sends requests to `<base-url>/chat/completions`. All stages use JSON mode. Research and writing also use tool calls.

| Stage | Model option | Work |
| --- | --- | --- |
| Research | `--research-model` | Search, reading, coverage checks and direct answers to short questions |
| Screening | `--screen-model` | Assess candidates against the question in independent batches |
| Writing | `--write-model` | Outline, chapters, evidence checks, introductions and final delivery |

Set the service with `--base-url`, `--api-key`, `--model` and `--price`. Add a stage prefix to override one setting. For example, `--write-base-url` routes writing to a second service.

For repeated runs, set `FIELDNOTE_BASE_URL`, `FIELDNOTE_API_KEY` and `FIELDNOTE_MODEL` in your shell. Each stage can use its own key, such as `FIELDNOTE_WRITE_API_KEY`. Fieldnote shares a key across stages with the same endpoint. `DEEPSEEK_API_KEY` selects the key for the official DeepSeek service. Command-line flags take precedence over matching environment variables.

### Estimate usage

Fieldnote estimates costs from the token counts each service returns. It includes rates for both built-in DeepSeek models. For a custom writer, `--write-price 3,12` sets ¥3 per million input tokens and ¥12 per million output tokens. Use `0,0` for free local inference.

`--budget` tracks the total for priced calls. `--turns` counts every call. Run `fieldnote-search --metrics --out runs/mixed` to see the estimate in `estimated_cny` and the number of calls without a rate in `unpriced_calls`.

## How Fieldnote researches a topic

1. **Find the vocabulary.** The agent tries several searches, screens candidates against the question and follows references and citing papers.
2. **Revisit coverage.** Survey outlines and taxonomy passages suggest additional terms and research directions. The agent revises its working notes as it reads.
3. **Read the methods.** It can look up equations, algorithms, experimental sections and PDF tables, then request more passages during drafting.
4. **Publish locally.** The renderer connects paper IDs to publication metadata, excerpts and chapter links. Markdown and HTML come from the same draft.

Fieldnote searches Semantic Scholar, arXiv, OpenAlex, Crossref, DBLP, OpenReview, Hugging Face Papers and proceedings from ACL Anthology, CVF and PMLR.

<details>
<summary><strong>Workspace files and privacy</strong></summary>

| Files | Contents |
| --- | --- |
| `report.html`, `report.md`, `original.md` | Reading copy, linked Markdown and raw model output |
| `screening.md`, `sources.md`, `research.md` | Screening decisions, reading locations and research notes when available |
| `papers.json`, `citations.json`, `publications.json` | Shelf, citation edges and publication records |
| `session.json`, `retrieval.jsonl`, `reads.log` | Model calls, usage, search attempts and cache activity |
| `papers/`, `notes/` | Cached text, PDFs and agent notes |

Academic indexes receive search terms or paper IDs. Each model service receives the questions, notes and paper excerpts used in its stage. The offline HTML report embeds cited passages. API keys stay out of the workspace files.

</details>

## Development

Run the offline tests with `python -m unittest discover -s tests -v`. They use temporary workspaces and simulated model responses.

[Console](fieldnote/console.py) · [Model settings](fieldnote/models.py) · [Agent loop](fieldnote/agent.py) · [Research notes](fieldnote/research.py) · [Paper reader](fieldnote/reader.py) · [Writing](fieldnote/writing.py) · [HTML template](fieldnote/report.html)
