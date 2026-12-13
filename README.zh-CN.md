<div align="center">

# Fieldnote

**从一个研究问题出发，沿着论文追下去。**

面向 AI 研究的命令行调研助手，生成可离线阅读、可回查原文的 HTML 和 Markdown 报告。

[English](README.md) · **简体中文**　|　[快速开始](#快速开始) · [调研过程](#调研过程) · [使用说明](#使用说明)

</div>

> 大模型微调时，研究者怎么决定哪些训练样本值得保留？过去一年又出现了哪些新做法？

把这样一个问题交给 Fieldnote。它会检索学术数据库，沿引用关系追查论文，选读原文，再围绕研究问题组织报告。想知道某个实验结果从何而来，点击 HTML 正文中的引用就能看到 Agent 当时读到的材料。

**支持用中文或英文提问，默认生成中文报告。** 检索论文无需密钥，生成报告需要调用 DeepSeek API。报告生成后可离线阅读。

![大模型微调数据选择的实际报告，左侧是章节目录，右上角可检索 45 篇参考文献](docs/report.png)

*一次真实调研的阅读界面。这份报告分五章，依次介绍模型评分、强化学习微调、词元级选择、数据混合与近期研究热点。章节与引用数量随问题和预算变化。*

## 快速开始

使用 Python 3.10 或更高版本，建议在虚拟环境中安装。

```bash
git clone https://github.com/FallsRain/Fieldnote.git
cd Fieldnote
python -m pip install .
```

### 检索论文，无需模型密钥

```bash
fieldnote-search "graph neural networks" --combine --limit 5 --out runs/graphs
fieldnote-search "graph neural networks" --source local --out runs/graphs
fieldnote-search --metrics --out runs/graphs
```

第一条命令查询公开学术来源并保存到本地书架。第二条只检索该书架，无需联网。第三条查看缓存命中、未命中和模型用量。检索结果以 JSON 输出，便于查看来源或接入其他工具。

按 DOI、会议或年份检索的示例见[检索指南](docs/search.md#中文速查)。也可以用 `python -m fieldnote.gateway` 代替 `fieldnote-search`。

### 使用 DeepSeek 生成调研报告

```bash
python -m fieldnote "帮我调研大模型微调中的数据选择，介绍主要方法和近一年的研究热点。" --out runs/selection
```

看到提示后输入密钥，终端会隐藏输入内容。也可以提前设置环境变量 `DEEPSEEK_API_KEY`。默认按 **1 元人民币**控制模型调用的估算费用，实际扣费可能有所不同。

完成后，用浏览器打开 **`runs/selection/report.html`**，无需启动服务器。左侧目录可以跳转章节，文献索引支持按标题、会议、期刊或年份搜索。点击右上角的「打印 / PDF」即可打印或另存为 PDF。

### 怎样核对一条结论

假设报告提到，某种方法只用了更少的训练样本，准确率反而提高了。点击这句话旁边的引用，看看原文用了哪个数据集、跟谁比较、训练预算是否相同。若弹窗里只有摘要，可以沿论文链接打开实验章节，核对具体设置。

### 沿着报告继续追问

沿用同一输出目录，Agent 会接着使用已有书架、研究笔记和上一版回答。

```bash
python -m fieldnote "哪些方法能细化到单个 token？结合原论文的公式，分别解释它们如何给 token 打分。" --out runs/selection --follow --budget 1.50
```

追问结果另存为 `report-2.html` 和 `report-2.md`，首稿仍然保留。这里的 1.50 元**包含之前的估算用量**。如果首轮已用 0.90 元，这次约有 0.60 元可用。

## 调研过程

| 阶段 | Agent 做什么 |
| --- | --- |
| 探索领域 | 用不同术语检索，按标题和可用摘要初筛，再追查代表作引用了谁、后续又有哪些工作引用它。 |
| 补查遗漏 | 从综述目录和分类段落中找出陌生术语与遗漏的研究路线。补查得到的论文重新进入初筛。 |
| 定点阅读 | 按章节和关键词定位方法、公式与算法，也可按页提取 PDF 表格。写作中遇到细节问题还能回查原文。 |
| 更新笔记 | 随着阅读深入，修订对领域的认识。后续检索、提纲和追问会参考笔记，正文引用仍指向实际取回的材料。 |
| 组织报告 | 先解释基础问题和主要思路，再展开各项工作的动机、方法与发现，最后看近期研究出现了哪些变化。 |

可用来源包括 Semantic Scholar、arXiv、Hugging Face Papers、OpenAlex、Crossref、DBLP、OpenReview，以及 ACL Anthology、CVF、PMLR 的会议论文目录。检索服务的可用性、全文访问条件和剩余预算都会影响最终覆盖范围。

## 使用说明

```bash
python -m fieldnote --help
```

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `--out` | `study` | 保存同一个调研问题和后续追问的工作目录 |
| `--model` | `deepseek-flash` | 也可选择 `deepseek-v4-pro` |
| `--budget` | `1.00` | 该任务累计估算费用上限，单位为人民币元 |
| `--turns` | `24` | 本次运行允许的模型调用次数，包含初筛和写作 |
| `--follow` | 关闭 | 在已有报告基础上追问 |
| `--render N` | 关闭 | 离线重新排版第 N 版报告，不调用模型 |

**中断后续跑**　使用原问题和原目录重新执行同一条命令。如果预算已耗尽，可提高累计上限。换研究主题时请换一个目录，同一目录只运行一个任务。

**重新排版**　修改 [HTML 模板](fieldnote/report.html) 后，执行以下命令即可重新生成第一版阅读文件。程序会覆盖该版本的排版结果，保留模型原稿。

```bash
python -m fieldnote --out runs/selection --render 1
```

<details>
<summary><strong>输出目录里有哪些文件？</strong></summary>

| 文件 | 用途 |
| --- | --- |
| `report.html`、`report.md` | 阅读报告、查看引用和书目 |
| `original.md` | 查看模型未经修改的输出，保留内部文献编号 |
| `sources.md`、`screening.md` | 核对阅读位置和初筛理由 |
| `research.md` | 查看本次生成的研究笔记，如有 |
| `retrieval.jsonl`、`reads.log` | 查看各来源检索记录与原文缓存使用情况 |
| `papers.json`、`citations.json`、`publications.json` | 查看论文题录、引用关系和发表信息 |
| `session.json` | 续跑任务，查看模型调用、工具结果和费用估算 |
| `papers/`、`notes/` | 复用本地缓存的论文和笔记 |

</details>

## 分享报告之前

- **核对重要结论。** 引用能帮你找到相关材料。关键数字、公式和发表信息仍需对照原文，尤其要注意 PDF 表格提取时可能出现的列错位。
- **了解调研范围。** 进入初筛、读过正文片段、最终被引用是三个不同阶段。近期热点由本次检索到的工作归纳得出，不能视为全领域热度排名。
- **保护私人信息。** DeepSeek 会收到问题、笔记和检索材料，学术服务会收到检索词和论文标识。HTML 可能包含原文片段，分享之前请检查内容。请勿公开会话文件或密钥。

## 开发与测试

在仓库根目录运行离线测试。测试使用临时书架和模拟 API 响应，无需密钥。

```bash
python -m unittest discover -s tests -v
```

阅读源码可以从 [Agent 主循环](fieldnote/agent.py)、[综述与研究记忆](fieldnote/research.py)、[原文阅读](fieldnote/reader.py) 或 [报告写作](fieldnote/writing.py) 开始。
