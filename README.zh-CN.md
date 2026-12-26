<div align="center">

<img src="fieldnote/wordmark.svg" width="352" alt="Fieldnote">

[![Offline tests](https://github.com/FallsRain/Fieldnote/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/FallsRain/Fieldnote/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-356e80)](pyproject.toml)
[![HTML, Markdown and RIS](https://img.shields.io/badge/HTML_%C2%B7_Markdown_%C2%B7_RIS-006b61)](docs/report.png)

**从一个问题开始调研，读到感兴趣的地方，就翻回论文原文。**

[English](README.md) · **简体中文**　|　[快速开始](#快速开始) · [配置模型](#配置模型) · [报告截图](docs/report.png) · [检索接口](docs/search.md#中文速查)

</div>

Fieldnote 是面向 AI 研究的命令行调研助手。用中文或英文提问，它会检索学术网站、追踪引用、选读原文，生成一份可以离线阅读的**中文调研报告**。查论文无需模型密钥。自动调研默认使用 DeepSeek，也可接入兼容 OpenAI Chat Completions 的服务。

> 微调大模型时，研究者怎么决定哪些样本值得保留？如果把选择的粒度缩小到单个词元，方法会有什么变化？

![在报告中打开 ssToken 的方法原文，加入待读，再从文献索引跳回正文](docs/reader.gif)

在生成的报告中，点击 **ssToken** 旁的引用，就能读到作者如何解释公式中的权重。点「加入待读」保存论文，再跳回刚才读到的段落。[查看报告截图](docs/report.png)

## 快速开始

建议在 Python 3.10 或更高版本的虚拟环境中安装。

```bash
git clone https://github.com/FallsRain/Fieldnote.git
cd Fieldnote
python -m pip install .
fieldnote --out runs/attention
```

### 先查一篇论文

在新目录的 `fieldnote ›` 提示符下，依次输入下面几行。整个过程无需模型密钥。

```text
/search https://arxiv.org/abs/1706.03762
/read 1
/read 1 scaled dot-product
/local 1706.03762
```

第一行把《Attention Is All You Need》加入书架。第二行查看摘要。第三行在原文中定位缩放点积注意力，首次读取可能需要下载论文。第四行只查本地书架，断网也能用。在已有目录里，请按实际返回的 **@编号** 操作。

### 以这篇论文为起点调研

在同一个提示符下直接输入问题。默认配置会读取环境变量 `DEEPSEEK_API_KEY`，未设置时可在终端隐藏输入密钥。

```text
从 @1 开始，大家是怎么降低注意力计算成本的？介绍主要路线和最近的工作。
/open
```

报告先交代领域里有哪些研究问题，再逐篇解释方法和发现，最后介绍近期进展。点击引用，就能看到相应的摘要或原文片段。论文详情里有两个编号，**[n]** 表示该篇论文在本版报告中的次序，**@n** 是书架里的固定编号，追问时用后者。

### 沿着上次的结果追问

```text
/history
/budget 1.50
其中哪些方法保留了精确注意力？结合公式解释算法是怎么实现的。
/open 2
/quit
```

追问会沿用书架、研究笔记和上一版回答，结果另存为 `report-2.html` 和 `report-2.md`。第一版仍可通过 `/open 1` 打开。

默认预算是 **1 元人民币**，按工作目录累计估算已知单价的模型费用。如果首轮已用 0.90 元，输入 `/budget 1.50` 后还剩约 0.60 元可用。实际扣费以服务商为准。

下次运行 `fieldnote --out runs/attention` 就能回到这个目录。输入 `/resume` 续跑未完成的任务，`/help` 查看命令。换主题时请换一个目录，每个目录同时只运行一个任务。

## 阅读与导出

| 入口 | 可以做什么 |
| --- | --- |
| 正文引用 | 查看本处引用的材料，切换到同一篇论文的其他片段，或打开论文主页和 PDF。 |
| 文献索引 | 按章节、标题、会议、年份或书架编号筛选。点击章号可以回到该章第一次讨论这篇论文的位置。 |
| 待读 | 阅读时标记论文。点击「待读」，再点「导出 RIS」，即可将当前筛选结果导入 Zotero。刷新或关闭页面前请先导出。 |
| 打印 / PDF | 打印报告或另存为 PDF，包含完整参考文献。 |

RIS 使用书架中已有的题录信息。导入后可补齐缺失的作者和发表记录。核对关键结果时，可以从引用片段回到论文的实验设置和原始表格。

## 在脚本里运行

```bash
# 只检索，输出 JSON，无需模型密钥
fieldnote-search "graph neural networks" --combine --limit 5 --out runs/graphs
fieldnote-search --metrics --out runs/graphs

# 一次性生成报告并追问
fieldnote "图神经网络怎样处理异配图？" --out runs/graphs
fieldnote "对比这些方法的邻居聚合规则。" --out runs/graphs --follow --budget 1.50

# 从原稿离线重新排版第一版报告
fieldnote --out runs/graphs --render 1
```

如果任务中途停止，用 `fieldnote --out runs/graphs --resume --budget 1.50` 继续。无人值守运行时请提前设置密钥环境变量。

`--turns` 限制本次运行的模型调用总次数，默认 24 次，各阶段共用。按会议、年份、标识符检索及 Python 用法见[检索指南](docs/search.md#中文速查)。

## 配置模型

默认使用 `deepseek-flash`。用 `--model` 切换整个流程的模型，也可以只换其中一个阶段。

```bash
# 调研和初筛沿用默认模型，写作使用 Pro
fieldnote "注意力机制如何扩展到长序列？" --write-model deepseek-v4-pro --out runs/mixed

# 全程使用本地 Chat Completions 服务
fieldnote --base-url http://localhost:8000/v1 --model my-model --price 0,0 --out runs/local

# 只把初筛交给本地模型
fieldnote --screen-base-url http://localhost:8000/v1 --screen-model my-model --screen-price 0,0 --out runs/hybrid
```

将 `my-model` 换成服务端提供的模型名。Fieldnote 会自动补齐 `/chat/completions`，已包含该路径时不会重复追加。服务需支持 JSON 模式，调研与写作还会调用工具。

| 阶段 | 模型选项 | 负责的工作 |
| --- | --- | --- |
| 调研 | `--research-model` | 检索、阅读、检查覆盖范围、直接回答简短追问 |
| 初筛 | `--screen-model` | 分批对照原问题判断候选论文的相关性与贡献 |
| 写作 | `--write-model` | 组织提纲、撰写章节、核查证据、生成导读和最终交稿 |

`--base-url`、`--api-key`、`--model` 和 `--price` 是全局选项。给任一选项加上 `research-`、`screen-` 或 `write-` 前缀即可单独设置该阶段。所有选项都支持对应的环境变量，例如 `FIELDNOTE_BASE_URL`、`FIELDNOTE_MODEL`、`FIELDNOTE_WRITE_API_KEY`。命令行选项优先于同名环境变量。续跑或追问时请沿用原配置。

推荐通过 `FIELDNOTE_API_KEY` 提供密钥，避免密钥留在命令历史中。单独更换某阶段的服务地址后，如需认证，请为它单独设置密钥。自定义服务未配密钥时不发送认证头。`DEEPSEEK_API_KEY` 仅用于 DeepSeek 官方接口。

**费用估算。** 两个内置 DeepSeek 模型已有参考单价。其他模型可用 `--write-price 3,12` 这样的选项设置每百万输入、输出 token 的人民币单价。仅当地址和模型相同时才继承全局单价。免费模型可设为 `0,0`。未配置单价的调用会在 `--metrics` 中标为 `unpriced_calls`，不计入人民币预算。所有模型都受轮数限制。

## Agent 怎么调研

1. **找出领域用语。** 从不同角度检索，按原始问题筛选题录和摘要，再追查代表作的参考文献和后续工作。
2. **补查遗漏。** 阅读综述的目录与分类段落，寻找此前没搜到的术语和研究方向，随阅读结果修订笔记。
3. **读到方法和实验。** 按章节或关键词定位公式、算法和实验，也可以按页提取 PDF 表格。写作期间还能回查原文。
4. **生成阅读版。** 将论文编号与发表信息、原文片段和讨论位置对应起来，从同一份原稿导出 Markdown 和 HTML。

可用来源包括 Semantic Scholar、arXiv、OpenAlex、Crossref、DBLP、OpenReview、Hugging Face Papers，以及 ACL Anthology、CVF、PMLR 的会议目录。覆盖范围受全文可用性与预算影响。

<details>
<summary><strong>工作目录与隐私</strong></summary>

| 文件 | 内容 |
| --- | --- |
| `report.html`、`report.md`、`original.md` | 离线阅读版、带引用的 Markdown 和模型原稿 |
| `screening.md`、`sources.md`、`research.md` | 初筛理由、阅读位置和研究笔记（如有） |
| `papers.json`、`citations.json`、`publications.json` | 书架、引用关系和发表记录 |
| `session.json`、`retrieval.jsonl`、`reads.log` | 模型调用、费用估算、检索尝试和缓存活动 |
| `papers/`、`notes/` | 缓存的正文、PDF 和 Agent 笔记 |

学术服务会收到检索词或论文标识符。各阶段使用的模型服务会收到相应的问题、笔记和检索材料。请妥善保管工作目录和密钥，分享 HTML 前检查其中的原文片段。

</details>

## 开发与测试

在仓库根目录运行 `python -m unittest discover -s tests -v`。离线测试使用临时书架和模拟模型响应，无需密钥。

[交互入口](fieldnote/console.py) · [模型配置](fieldnote/models.py) · [Agent 主循环](fieldnote/agent.py) · [研究笔记](fieldnote/research.py) · [原文阅读](fieldnote/reader.py) · [报告写作](fieldnote/writing.py) · [HTML 模板](fieldnote/report.html)
