import argparse
import getpass
import os
import sys

from .agent import export_report, run


def main():
    cli = argparse.ArgumentParser(description="Fieldnote · 自主学术调研")
    cli.add_argument("question", nargs="?")
    cli.add_argument("--render", type=int, metavar="VERSION", help="离线从原稿重新生成 Markdown 和 HTML")
    cli.add_argument("--out", default="study")
    cli.add_argument("--follow", action="store_true", help="从上次记录追问，保留原稿")
    cli.add_argument("--budget", type=float, default=1.0, help="累计估算上限，人民币")
    cli.add_argument("--turns", type=int, default=24)
    cli.add_argument("--model", choices=["deepseek-flash", "deepseek-v4-pro"], default="deepseek-flash")
    args = cli.parse_args()
    if args.render is not None:
        if args.render < 1 or args.question:
            cli.error("离线渲染请指定正整数版本号，不传新问题")
        print(export_report(args.out, args.render)[0])
        return
    if not args.question:
        cli.error("请提供调研问题")
    if not 0 < args.budget or not 1 <= args.turns:
        cli.error("预算、轮数必须为正")
    key = os.environ.get("DEEPSEEK_API_KEY") or getpass.getpass("DeepSeek API key: ")
    if not key:
        cli.error("缺少密钥")
    try:
        run(args.question, args.out, key, args.budget, args.turns, args.model, args.follow)
    except Exception as e:
        sys.exit(f"{type(e).__name__} · {str(e).replace(key, '***')[:300]}")


if __name__ == "__main__":
    main()
