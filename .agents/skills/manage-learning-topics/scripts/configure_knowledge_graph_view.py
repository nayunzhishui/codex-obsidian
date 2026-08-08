#!/usr/bin/env python3
"""Configure Obsidian's default graph to show reviewed knowledge objects instead of evidence files."""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path


GROUPS = [
    {"query": "[type:concept] OR [type:概念]", "color": {"a": 1, "rgb": 4244991}},
    {"query": "[type:method] OR [type:方法] OR [type:process] OR [type:流程]", "color": {"a": 1, "rgb": 16753920}},
    {"query": "[type:claim] OR [type:命题] OR [type:rule] OR [type:规则]", "color": {"a": 1, "rgb": 3394611}},
    {"query": "[type:case] OR [type:案例] OR [type:counterexample] OR [type:反例]", "color": {"a": 1, "rgb": 14507213}},
    {"query": "[type:controversy] OR [type:争议]", "color": {"a": 1, "rgb": 15105570}},
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    vault = Path(args.vault_root).expanduser().resolve()
    path = vault / ".obsidian" / "graph.json"
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    updated = dict(data)
    updated.update({
        "search": "[graph_scope:knowledge]",
        "showOrphans": False,
        "hideUnresolved": True,
        "showArrow": True,
        "showAttachments": False,
        "colorGroups": GROUPS,
    })
    if not args.apply:
        print(json.dumps({"path": str(path), "before": data, "after": updated}, ensure_ascii=False, indent=2))
        return 0
    if path.is_file():
        archive = vault / "99_归档" / "图谱配置" / datetime.now().strftime("%Y%m%d-%H%M%S")
        archive.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, archive / "graph.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"updated": str(path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
