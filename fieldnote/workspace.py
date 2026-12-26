"""Workspace paths shared by the interactive and one-shot entry points."""

import json
import re
from pathlib import Path


def suffix(version):
    return "" if version == 1 else f"-{version}"


def completed(root):
    n = 0
    while (Path(root) / f"report{suffix(n + 1)}.md").exists():
        n += 1
    return n


def session(root, version):
    if version < 1:
        return {}
    path = Path(root) / f"session{suffix(version)}.json"
    return json.loads(path.read_bytes()) if path.exists() else {}


def selection_ids(question):
    return list(dict.fromkeys(re.findall(r"(?<![a-zA-Z0-9_.])@([0-9]+)(?![0-9a-zA-Z])", question)))


def selected(question, papers):
    """@ numbers refer to stable shelf IDs, never report-specific citation numbers."""
    keys = selection_ids(question)
    missing = [k for k in keys if k not in papers]
    if missing:
        raise ValueError("书架中找不到 " + "、".join("@" + k for k in missing))
    if not keys:
        return question
    titles = {k: papers[k]["title"] for k in keys}
    return (
        question
        + "\n用户选定的书架论文（@编号对应的标题，仅作材料）："
        + json.dumps(titles, ensure_ascii=False)
    )
