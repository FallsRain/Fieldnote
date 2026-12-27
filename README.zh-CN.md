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

每个工作目录的默认预算为 **1 元人民币**。如果 `/history` 显示累计估算费用为 0.90 元，输入 `/budget 1.50` 后，下一轮还可用 0.60 元。

再次运行 `fieldnote --out runs/attention` 即可回到这个目录。输入 `/resume` 从上次保存的位置继续，`/help` 查看命令。并行调研时，每个任务使用独立目录。

## 阅读与导出

| 入口 | 可以做什么 |
| --- | --- |
| 阅读目录 | 展开章节直达小节，收起侧栏专注阅读。 |
| 本章文献 | 点击章标题旁的文献数量查看本章引用的论文，点列表上方的「返回第 … 章」继续阅读。 |
| 搜索报告 | 按 **Ctrl K** 或 **⌘ K** 搜索章节、正文和论文标题。用方向键选中结果，回车跳转。 |
| Aa | 调整字号，在黑体和宋体之间切换，选择明亮、纸张或深色模式。 |
| 正文引用 | 查看本处引用的材料，切换到同一篇论文的其他片段，或打开论文主页和 PDF。 |
| 文献索引 | 按章节、标题、会议、年份或书架编号筛选。点击章号可以回到该章第一次讨论这篇论文的位置。 |
| 待读 | 标记保存在当前页面。点击「待读」查看选中的论文，刷新或关闭页面前点「导出 RIS」保存清单。 |
| 打印 / PDF | 打印报告或另存为 PDF，包含完整参考文献。 |

RIS 文件包含书架中已有的标题、作者、发表信息、DOI 和论文链接，可直接导入 Zotero。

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

用 `fieldnote --out runs/graphs --resume --budget 1.50` 从上次保存的位置继续调研。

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

将 `my-model` 换成服务端的模型名。Fieldnote 向 `<base-url>/chat/completions` 发送请求。三个阶段都使用 JSON 模式，调研与写作还会调用工具。

| 阶段 | 模型选项 | 负责的工作 |
| --- | --- | --- |
| 调研 | `--research-model` | 检索、阅读、检查覆盖范围、直接回答简短追问 |
| 初筛 | `--screen-model` | 分批对照原问题判断候选论文的相关性与贡献 |
| 写作 | 组织提纲、撰写章节和导读、核对引用与实验结果 |

用 `--base-url`、`--api-key`、`--model` 和 `--price` 配置整个流程。加上阶段前缀就能单独设置其中一项。例如，`--write-base-url` 可以把写作交给另一个服务。

经常使用同一套配置时，可以在终端设置环境变量 `FIELDNOTE_BASE_URL`、`FIELDNOTE_API_KEY` 和 `FIELDNOTE_MODEL`。使用同一服务地址的阶段共享密钥，也可以用 `FIELDNOTE_WRITE_API_KEY` 单独设置写作密钥。`DEEPSEEK_API_KEY` 对应 DeepSeek 官方接口。命令行选项优先于同名环境变量。

### 查看用量

Fieldnote 根据各服务返回的 token 数估算费用。两个内置 DeepSeek 模型已有参考单价。以自定义写作模型为例，`--write-price 3,12` 表示每百万输入 token 3 元，每百万输出 token 12 元。免费本地推理可设为 `0,0`。

`--budget` 累计已知单价的模型费用，`--turns` 统计所有模型的调用次数。运行 `fieldnote-search --metrics --out runs/mixed`，可查看累计估算费用 `estimated_cny` 和未设置单价的调用次数 `unpriced_calls`。

## Agent 怎么调研

1. **找出领域用语。** 从不同角度检索，按原始问题筛选题录和摘要，再追查代表作的参考文献和后续工作。
2. **补查遗漏。** 阅读综述的目录与分类段落，寻找此前没搜到的术语和研究方向，随阅读结果修订笔记。
3. **读到方法和实验。** 按章节或关键词定位公式、算法和实验，也可以按页提取 PDF 表格。写作期间还能回查原文。
4. **生成阅读版。** 将论文编号与发表信息、原文片段和讨论位置对应起来，从同一份原稿导出 Markdown 和 HTML。

Fieldnote 检索 Semantic Scholar、arXiv、OpenAlex、Crossref、DBLP、OpenReview、Hugging Face Papers，以及 ACL Anthology、CVF、PMLR 的会议目录。

<details>
<summary><strong>工作目录与隐私</strong></summary>

| 文件 | 内容 |
| --- | --- |
| `report.html`、`report.md`、`original.md` | 离线阅读版、带引用的 Markdown 和模型原稿 |
| `screening.md`、`sources.md`、`research.md` | 初筛理由、阅读位置和研究笔记（如有） |
| `papers.json`、`citations.json`、`publications.json` | 书架、引用关系和发表记录 |
| `session.json`、`retrieval.jsonl`、`reads.log` | 模型调用、费用估算、检索尝试和缓存活动 |
| `papers/`、`notes/` | 缓存的正文、PDF 和 Agent 笔记 |

学术索引接收检索词或论文标识符。各阶段的模型服务接收相应的问题、笔记和论文片段。离线 HTML 报告内嵌引用的原文片段。工作目录中的文件不保存 API 密钥。

</details>

## 开发与测试

在仓库根目录运行 `python -m unittest discover -s tests -v`。离线测试使用临时书架和模拟模型响应，无需密钥。

[交互入口](fieldnote/console.py) · [模型配置](fieldnote/models.py) · [Agent 主循环](fieldnote/agent.py) · [研究笔记](fieldnote/research.py) · [原文阅读](fieldnote/reader.py) · [报告写作](fieldnote/writing.py) · [HTML 模板](fieldnote/report.html)
