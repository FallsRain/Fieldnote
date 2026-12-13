"""Record what reached the model. A source locator alone is not a fact check."""

import json
from collections import defaultdict

from .library import link


def reading_log(lib, version, ids):
    locations = defaultdict(list)
    for v in range(1, version + 1):
        suffix = "" if v == 1 else f"-{v}"
        session = json.loads((lib.root / f"session{suffix}.json").read_bytes())
        messages = session["messages"]
        screened = {k for c in session["calls"] for k in c.get("abstracts", [])}
        for k in screened:
            locations[k].append("初筛摘要")
        for batch in session.get("writing",{}).get("reads",[]):
            for k, row in batch["result"].items():
                for n, where, text in row.get("passages", []):
                    if text.strip():
                        locations[k].append("摘要" if where.strip().lower()=="abstract" else f"{where} · {n}")
        calls = {}
        for m in messages:
            if m["role"] == "assistant":
                calls.update({c["id"]: c["function"] for c in m.get("tool_calls") or []})
            if m["role"] != "tool":
                continue
            f = calls.get(m["tool_call_id"], {})
            result = json.loads(m["content"])
            if not isinstance(result, dict) or result.get("error"):
                continue
            if f.get("name") == "read":
                for k, row in result.items():
                    if row.get("abstract") and row.get("abstract") != "Abstract unavailable":
                        locations[k].append("摘要")
                    for n, where, text in row.get("passages", []):
                        if text.strip():
                            locations[k].append("摘要" if where.strip().lower() == "abstract"
                                                else f"{where} · {n}")
            if f.get("name") == "figure":
                args = json.loads(f["arguments"])
                locations[str(args["paper"])].append("PDF 第 " + str(args["page"]) + " 页")
    lines = [
        "# 阅读清单",
        "按报告中的引用顺序排列。列出截至这一版曾返回给模型的材料。正文位置是阅读工具的段号。是否支持具体论断仍需查看原文。",
    ]
    for n, k in enumerate(ids, 1):
        p = lib.papers.get(k)
        if not p:
            lines.append(f"{n}. 未知编号 {k}")
            continue
        where = "、".join(dict.fromkeys(locations[k])) or "未返回摘要或正文，仅有题录"
        lines.append(f"{n}. [{p['title']}](<{link(p)}>)  \n   {where}")
    (lib.root / f"sources{suffix}.md").write_text("\n\n".join(lines) + "\n", encoding="utf8")
    if "screen" in session:
        notes = session["screen"]
        shown = {k for c in session["calls"] for k in c.get("screen", [])}
        lines = ["# 候选论文初筛", f"本轮留下 {len(notes)} 条判断。初筛建议可在深入阅读后调整。"]
        for k, p in lib.papers.items():
            level = "摘要" if k in screened else "题录" if k in shown else "未送初筛"
            decision = notes.get(k, "无初筛结论")
            lines.append(f"**{k}** [{p['title']}](<{link(p)}>) · {level}  \n{decision}")
        (lib.root / f"screening{suffix}.md").write_text("\n\n".join(lines) + "\n", encoding="utf8")
    return locations
