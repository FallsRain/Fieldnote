import argparse
import math
import sys

from .agent import export_report
from .console import interact, research


def main():
    cli = argparse.ArgumentParser(description="Fieldnote · 自主学术调研")
    cli.add_argument("question", nargs="?", help="调研问题，可用 @编号 指定书架论文。省略时进入交互模式")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument(
        "--render", type=int, metavar="VERSION", help="离线从原稿重新生成 Markdown 和 HTML"
    )
    mode.add_argument("--follow", action="store_true", help="从上次记录追问，保留原稿")
    mode.add_argument("--resume", action="store_true", help="直接续跑目录中未完成的问题或追问")
    cli.add_argument("--out", default="study", help="工作目录，默认 study")
    cli.add_argument("--budget", type=float, default=1.0, help="累计估算上限，人民币")
    cli.add_argument("--turns", type=int, default=24, help="本次运行的模型调用上限")
    cli.add_argument("--model", choices=["deepseek-flash", "deepseek-v4-pro"], default="deepseek-flash")
    args = cli.parse_args()
    if not math.isfinite(args.budget) or args.budget <= 0 or args.turns < 1:
        cli.error("预算、轮数必须为正")
    if args.resume and args.question is not None:
        cli.error("--resume 自动读取上次的问题，无需提供新问题")
    if args.follow and not args.question:
        cli.error("--follow 需要提供追问")
    try:
        if args.render is not None:
            if args.render < 1 or args.question is not None:
                cli.error("离线渲染请指定正整数版本号，不传新问题")
            print(export_report(args.out, args.render)[0])
        elif args.question is not None or args.resume:
            research(args, args.question, follow=args.follow)
        else:
            interact(args)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("已中断。可用 --resume 继续已保存的任务。")


if __name__ == "__main__":
    main()
