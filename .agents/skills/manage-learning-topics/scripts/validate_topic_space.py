#!/usr/bin/env python3
"""Validate topic entrances, links, naming, cache files, and basic inventory."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path


WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")


def link_target(value: str) -> str:
    target = value.split("|", 1)[0].split("#", 1)[0].replace("\\", "/")
    return Path(target).name.strip()


def validate_topic(value: str) -> str:
    topic = value.strip()
    if not topic or topic in {".", ".."} or re.search(r'[<>:"/\\|?*\x00-\x1f]', topic):
        raise argparse.ArgumentTypeError("主题名不能为空或包含路径非法字符")
    return topic


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--topic", required=True, type=validate_topic)
    parser.add_argument("--output")
    args = parser.parse_args()

    vault = Path(args.vault_root).expanduser().resolve()
    topic = args.topic
    if not (vault / "AGENTS.md").is_file():
        raise SystemExit(f"不是受支持的 Vault：{vault}")

    required = [
        vault / "20_领域" / "学习主题" / topic / f"{topic}领域主页.md",
        vault / "20_领域" / "学习主题" / topic / f"{topic}学习路线.md",
        vault / "20_领域" / "学习主题" / topic / f"{topic}能力图谱.md",
        vault / "20_领域" / "学习主题" / topic / f"{topic}来源索引.md",
        vault / "40_知识库" / topic / "主题地图" / f"{topic}主题地图.md",
    ]
    errors = [
        f"缺少入口：{path.relative_to(vault)}" for path in required if not path.is_file()
    ]
    warnings: list[str] = []

    markdown_files = list(vault.rglob("*.md"))
    known_stems = {path.stem for path in markdown_files}
    unresolved = []
    for path in required:
        if not path.is_file():
            continue
        for raw in WIKILINK.findall(path.read_text(encoding="utf-8-sig")):
            target = link_target(raw)
            if target and target not in known_stems:
                unresolved.append(f"{path.relative_to(vault)} -> {target}")
    errors.extend(f"入口存在未解析链接：{item}" for item in unresolved)

    topic_roots = [
        vault / "20_领域" / "学习主题" / topic,
        vault / "30_资源" / topic,
        vault / "40_知识库" / topic,
        vault / "60_输出" / topic,
        vault / "70_索引" / topic,
    ]
    files = [
        path
        for root in topic_roots
        if root.exists()
        for path in root.rglob("*")
        if path.is_file()
    ]
    cache_files = [
        path for path in files if "__pycache__" in path.parts or path.suffix == ".pyc"
    ]
    warnings.extend(f"可清理缓存：{path.relative_to(vault)}" for path in cache_files)

    homepage = vault / "知识库主页.md"
    if homepage.is_file() and f"[[{topic}领域主页]]" not in homepage.read_text(encoding="utf-8-sig"):
        errors.append("知识库主页缺少主题入口")

    result = {
        "schema_version": 1,
        "topic": topic,
        "validated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "file_count": len(files),
        "total_size": sum(path.stat().st_size for path in files),
        "errors": errors,
        "warnings": warnings,
        "valid": not errors,
    }
    output = (
        Path(args.output).expanduser().resolve()
        if args.output
        else vault / "70_索引" / topic / "运行记录" / "主题空间验收报告.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
