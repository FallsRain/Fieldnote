"""Interactive research in an ordinary Fieldnote directory."""

import getpass
import math
import sys
import webbrowser
from pathlib import Path

from .agent import run
from .gateway import search
from .library import Library, clean, link
from .models import configured_models, spend
from .publication import label
from .reader import read
from .workspace import completed, selected, session, suffix

HELP = """直接输入问题开始调研，已有报告时自动追问。用 @编号 指定书架上的论文。
  /search 英文关键词、DOI 或 arXiv 链接     检索并加入书架
  /local 关键词或标识符                     只查本地书架
  /read 12                                查看 @12 的摘要和链接
  /read 12 loss function                  在原文中找词，必要时下载
  /history                                查看各版问题、进度和估算用量
  /open [版本号]                           用浏览器打开报告，默认最新版
  /resume                                 继续未完成的问题
  /budget 1.50                            设置会话的累计上限（元）
  /help · /quit                           查看帮助 · 退出"""


def status(root, budget, history=False):
    n = completed(root)
    pending = session(root, n + 1)
    last = pending or session(root, n)
    print(f"  {root}  ·  {n} 份报告  ·  估算 {spend(last)} / ¥{budget:.2f}")
    if history:
        for v in range(1, n + 1):
            row = session(root, v)
            print(f"  {v:02}  {row.get('request', row.get('question', ''))}  ·  report{suffix(v)}.html")
    if pending:
        print("  /resume 继续  · ", pending.get("request", pending["question"]))


def lookup(root, query, local):
    lib = Library(root)
    batch = search(lib, query, source="local" if local else "auto", limit=8)
    print("  " + "  ·  ".join(f"{s['source']} {s['count'] or s['status']}" for s in batch["steps"]))
    for item in batch["results"]:
        k = item["id"]
        print(f"  @{k}  {item['title']}  ·  {label(lib.papers[k])}")
    if batch["results"]:
        print("  /read 编号 查看摘要，或在问题中用 @编号 指定论文。")
    else:
        print("  未取回匹配论文。可试试英文关键词或论文标识符。")


def inspect_paper(root, arg):
    key, _, term = arg.partition(" ")
    key = key.removeprefix("@")
    lib = Library(root)
    if key not in lib.papers:
        raise ValueError("请用 /read 编号 [英文关键词]，编号取自 /search 或 /local。")
    p = lib.papers[key]
    print(f"  @{key}  {clean(p['title'])}  ·  {label(p)}\n  {link(p)}")
    if not term.strip():
        print(clean(p.get("abstract")) or "未获取摘要。")
        return
    result = read(lib, [key], find=term.strip(), chars=1800)[key]
    for number, section, text in result.get("passages", []):
        print(f"\n  {section} · {number}\n{clean(text)}")
    if not result.get("passages"):
        print(result.get("error") or result.get("selection") or "未找到可读的匹配段落。")


def research(args, question=None, *, follow=False, key=None):
    root = Path(args.out)
    n = completed(root)
    pending = session(root, n + 1)
    if question is None:
        if not pending:
            raise ValueError("没有未完成的调研。")
        question = pending.get("request", pending["question"])
        follow = bool(n)
    if n and not follow:
        raise ValueError("已有报告，请用 --follow 追问或用 --out 指定新目录。")
    if pending and question != pending.get("request", pending["question"]):
        raise ValueError("请先续跑未完成的问题，或用 --out 指定新目录。")
    if not question.strip():
        raise ValueError("请输入问题。")
    selected(question, Library(root).papers)
    previous = pending or session(root, n)
    finished = pending.get("messages", [{}])[-1]
    ready = finished.get("role") == "assistant" and not finished.get("tool_calls")
    if not ready and previous.get("cost", 0) >= args.budget:
        raise ValueError("已达到累计预算。可提高 --budget 或在会话内使用 /budget。")
    models = configured_models(args, key)
    writing_only = args.turns == 1 or "writing" in pending
    active = [models["write"]] if writing_only else models.values()
    if not ready and any(m.deepseek and not m.api_key for m in active):
        if sys.stdin.isatty():
            key = getpass.getpass("DeepSeek API key: ").strip()
        if not key:
            raise ValueError("生成报告需要 DEEPSEEK_API_KEY。检索和查看书架无需密钥。")
        models = configured_models(args, key)
    try:
        run(question, args.out, budget=args.budget, turns=args.turns, follow=follow and n > 0, models=models)
    except Exception as exc:
        message = str(exc)
        for client in models.values():
            if client.api_key:
                message = message.replace(client.api_key, "***")
        raise ValueError(f"{type(exc).__name__} · {message[:300]}") from None
    return key


def interact(args):
    root = Path(args.out)
    key = None
    print("\n  Fieldnote   /   学术调研\n")
    status(root, args.budget)
    print("  输入问题开始调研或追问。免密钥检索可试 /search graph learning")
    print("  /local 查书架   /history 历史   /open 打开报告   /help 帮助   /quit 退出")
    while True:
        try:
            line = input("\nfieldnote › ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not line:
            continue
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        try:
            if line.lower() in ("/quit", "quit", "exit"):
                return
            if not line.startswith("/"):
                key = research(args, line, follow=True, key=key)
            elif cmd == "/help":
                print(HELP)
            elif cmd in ("/search", "/local"):
                lookup(root, arg, cmd == "/local")
            elif cmd == "/read":
                inspect_paper(root, arg)
            elif cmd == "/resume":
                key = research(args, key=key)
            elif cmd == "/history":
                status(root, args.budget, history=True)
            elif cmd == "/budget":
                amount = float(arg)
                if not math.isfinite(amount) or amount <= 0:
                    raise ValueError("请输入正数，例如 /budget 1.50。")
                args.budget = amount
                status(root, amount)
            elif cmd == "/open":
                v = int(arg) if arg else completed(root)
                path = root / f"report{suffix(v)}.html"
                if v < 1 or not path.is_file():
                    raise ValueError("没有这版报告。用 /history 查看已有版本。")
                print(path.resolve())
                webbrowser.open(path.resolve().as_uri())
            else:
                print("未识别命令，输入 /help 查看用法。")
        except KeyboardInterrupt:
            print("\n已中断。用 /history 查看已保存的进度。")
        except (ValueError, OSError, webbrowser.Error) as exc:
            print(f"  {exc}")
