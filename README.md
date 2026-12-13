<div align="center">

# Fieldnote

**Ask a research question. Follow the literature. Check the evidence.**

A command-line research agent for AI papers, with local HTML and Markdown reports.

**English** · [简体中文](README.zh-CN.md)　|　[Quick start](#quick-start) · [How it works](#how-it-works) · [Usage](#usage)

</div>

> How do researchers decide which examples to keep for language model fine-tuning? How has that changed over the past year?

Fieldnote starts with a question like this. It searches academic indexes, follows citations, reads selected passages, and writes a report organized around the research problems it finds. Click a citation in the HTML report to see what the agent read.

**The CLI accepts English or Chinese questions. Reports are written in Chinese by default.** Paper search works without a key. Report generation uses the DeepSeek API. You can read the finished report offline.

![Fieldnote report on data selection for language model fine-tuning, with chapter navigation and a searchable index of 45 papers](docs/report.png)

*An actual run on fine-tuning data selection. Its five chapters cover model-based scoring, reinforcement learning, token-level selection, data mixtures, and recent research. The outline and paper count vary by question and budget.*

## Quick start

Install from source with Python 3.10 or newer. A virtual environment is recommended.

```bash
git clone https://github.com/FallsRain/Fieldnote.git
cd Fieldnote
python -m pip install .
```

### Search papers without an API key

```bash
fieldnote-search "graph neural networks" --combine --limit 5 --out runs/graphs
fieldnote-search "graph neural networks" --source local --out runs/graphs
fieldnote-search --metrics --out runs/graphs
```

The first command queries public indexes and saves a local library. The second searches that library offline. The third shows cache hits, misses, and model usage. Results are JSON so you can inspect individual source attempts or feed records into another tool.

For a DOI, a conference, or recent papers, see the [search guide](docs/search.md). You can also run `python -m fieldnote.gateway` in place of `fieldnote-search`.

### Generate a research report with DeepSeek

```bash
python -m fieldnote "How do researchers select data for LLM fine-tuning? Include recent research trends." --out runs/selection
```

Enter the API key at the hidden prompt, or set `DEEPSEEK_API_KEY` in your environment. The default budget is **¥1.00 CNY in estimated API usage**. Actual charges can differ.

Open **`runs/selection/report.html`** in a browser. No server is required. Use the chapter list to navigate, search the bibliography by title, venue, or year, and choose **打印 / PDF** to print or save a PDF.

### Check a claim

Suppose the report says a smaller training set improved accuracy. Click the citation beside that result. Check which dataset, baseline, and training budget the authors used. A passage locator points to the retrieved text. If only an abstract was available, open the paper link to check the experiment itself.

### Ask a follow-up

Use the same output directory to keep the paper library, research notes, and previous answer.

```bash
python -m fieldnote "Which of these methods select individual tokens? Explain how each computes its score, with the original equations." --out runs/selection --follow --budget 1.50
```

The follow-up creates `report-2.html` and `report-2.md` alongside the first report. The ¥1.50 estimate **includes** the earlier run. If the first run used ¥0.90, about ¥0.60 remains.

## How it works

| Stage | What the agent does |
| --- | --- |
| Explore | Searches with complementary terms, screens titles and available abstracts, and follows references and citing papers. |
| Find gaps | Reads survey outlines and taxonomy passages to discover unfamiliar terms and missing lines of work. New candidates go back through screening. |
| Read selectively | Opens sections, looks up equations and algorithms by keyword, and extracts tables from PDF pages. It can request more passages while drafting. |
| Keep notes | Revises a Markdown notebook as evidence arrives. The notebook informs later searches, the outline, and follow-ups. Citations point to retrieved sources. |
| Write | Introduces the core problems, explains individual methods in context, then examines what recent work has changed. |

The agent can use Semantic Scholar, arXiv, Hugging Face Papers, OpenAlex, Crossref, DBLP, OpenReview, and proceedings from ACL Anthology, CVF, and PMLR. Source availability, access to full text, and the remaining budget affect coverage.

## Usage

```bash
python -m fieldnote --help
```

| Option | Default | Purpose |
| --- | --- | --- |
| `--out` | `study` | Working directory for one research question and its follow-ups |
| `--model` | `deepseek-flash` | Also accepts `deepseek-v4-pro` |
| `--budget` | `1.00` | Cumulative estimated model spend in CNY |
| `--turns` | `24` | Model calls allowed for this invocation, including screening and writing |
| `--follow` | Off | Ask a new question about the previous report |
| `--render N` | Off | Rebuild version N locally without calling the model |

**Resume an interrupted run** by repeating the original command with the same question and directory. Increase the cumulative budget if it was exhausted. Use a new directory for an unrelated topic. Run only one process per directory.

**Rebuild the reading copy** after changing the [HTML template](fieldnote/report.html). This overwrites the rendered files for that version and keeps the model's original Markdown.

```bash
python -m fieldnote --out runs/selection --render 1
```

<details>
<summary><strong>What gets saved?</strong></summary>

| File | Use it to |
| --- | --- |
| `report.html`, `report.md` | Read the report and follow citations |
| `original.md` | Inspect the model's unedited output with internal source IDs |
| `sources.md`, `screening.md` | Check reading locations and screening decisions |
| `research.md` | Review the latest research notes, when generated |
| `retrieval.jsonl`, `reads.log` | Inspect per-source search attempts and full-text cache activity |
| `papers.json`, `citations.json`, `publications.json` | Inspect paper records, citation links, and publication metadata |
| `session.json` | Resume work or inspect model calls, tool results, and cost estimates |
| `papers/`, `notes/` | Reuse cached papers and agent notes |

</details>

## Before sharing a report

- **Check important claims.** An accessible citation lets you inspect the evidence. Verify key numbers, formulas, and publication details against the paper. PDF extraction can misalign table columns.
- **Check what was covered.** Screening, reading passages, and citing a paper are separate steps. Recent trends reflect the papers retrieved, not a field-wide popularity ranking.
- **Keep private data private.** DeepSeek receives the question, notes, and retrieved material. Search providers receive queries and paper identifiers. The HTML can contain paper excerpts. Review it before sharing and keep session files and credentials out of public repositories.

## Development

Run the offline tests from the repository root. They use temporary libraries and simulated API responses. No API key is required.

```bash
python -m unittest discover -s tests -v
```

Start with the [agent loop](fieldnote/agent.py), [survey and research memory](fieldnote/research.py), [paper reader](fieldnote/reader.py), or [report writer](fieldnote/writing.py).
