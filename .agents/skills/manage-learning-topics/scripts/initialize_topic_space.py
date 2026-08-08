#!/usr/bin/env python3
"""Create an idempotent Chinese learning-topic space from Vault templates."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from pathlib import Path


def validate_topic(value: str) -> str:
    topic = value.strip()
    if not topic or topic in {".", ".."} or re.search(r'[<>:"/\\|?*\x00-\x1f]', topic):
        raise argparse.ArgumentTypeError("主题名不能为空或包含路径非法字符")
    return topic


def render(template: Path, topic: str, created: str) -> str:
    return (
        template.read_text(encoding="utf-8-sig")
        .replace("{{主题}}", topic)
        .replace("{{日期}}", created)
    )


def add_home_link(homepage: Path, topic: str) -> bool:
    link = f"- [[{topic}领域主页]]"
    text = homepage.read_text(encoding="utf-8-sig")
    if link in text:
        return False
    marker = "## 学习主题"
    if marker not in text:
        raise SystemExit(f"知识库主页缺少章节：{marker}")
    updated = text.replace(marker, f"{marker}\n\n{link}", 1)
    homepage.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--topic", required=True, type=validate_topic)
    parser.add_argument("--date", default=date.today().isoformat())
    args = parser.parse_args()

    vault = Path(args.vault_root).expanduser().resolve()
    if not (vault / "AGENTS.md").is_file() or not (vault / "80_模板").is_dir():
        raise SystemExit(f"不是受支持的 Vault：{vault}")

    topic = args.topic
    directories = [
        vault / "20_领域" / "学习主题" / topic,
        vault / "30_资源" / topic,
        *(vault / "40_知识库" / topic / name for name in (
            "概念", "命题", "规则", "方法", "案例", "反例", "争议", "来源", "主题地图"
        )),
        vault / "60_输出" / topic,
        vault / "70_索引" / topic / "运行记录",
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)

    templates = {
        vault / "20_领域" / "学习主题" / topic / f"{topic}领域主页.md": "主题领域主页模板.md",
        vault / "20_领域" / "学习主题" / topic / f"{topic}学习路线.md": "学习路线模板.md",
        vault / "20_领域" / "学习主题" / topic / f"{topic}能力图谱.md": "能力图谱模板.md",
        vault / "20_领域" / "学习主题" / topic / f"{topic}来源索引.md": "来源索引模板.md",
        vault / "40_知识库" / topic / "主题地图" / f"{topic}主题地图.md": "主题地图模板.md",
    }
    created_files: list[str] = []
    existing_files: list[str] = []
    for destination, template_name in templates.items():
        if destination.exists():
            existing_files.append(str(destination.relative_to(vault)))
            continue
        template = vault / "80_模板" / template_name
        if not template.is_file():
            raise SystemExit(f"缺少模板：{template}")
        destination.write_text(render(template, topic, args.date), encoding="utf-8")
        created_files.append(str(destination.relative_to(vault)))

    homepage_updated = add_home_link(vault / "知识库主页.md", topic)
    manifest = {
        "schema_version": 1,
        "task": "初始化主题空间",
        "topic": topic,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "created_files": created_files,
        "existing_files": existing_files,
        "homepage_updated": homepage_updated,
        "deleted_files": [],
    }
    report = (
        vault
        / "70_索引"
        / topic
        / "运行记录"
        / f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}_主题初始化.json"
    )
    report.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
