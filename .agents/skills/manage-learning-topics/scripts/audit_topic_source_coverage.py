#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path
from typing import Iterable

from validate_textbook_knowledge_page import net_body, yaml_value


TEXT_SUFFIXES = {".md", ".json", ".jsonl", ".csv", ".txt"}


def ids_in_text(text: str, pattern: re.Pattern[str]) -> set[str]:
    return set(pattern.findall(text))


def ids_in_small_files(root: Path, pattern: re.Pattern[str], max_bytes: int = 20_000_000) -> set[str]:
    found: set[str] = set()
    if not root.exists():
        return found
    paths = [root] if root.is_file() else root.rglob("*")
    for path in paths:
        if not path.is_file():
            continue
        found.update(ids_in_text(str(path), pattern))
        if path.suffix.lower() not in TEXT_SUFFIXES or path.stat().st_size > max_bytes:
            continue
        try:
            found.update(ids_in_text(path.read_text(encoding="utf-8", errors="ignore"), pattern))
        except OSError:
            continue
    return found


def ids_in_paths(root: Path, pattern: re.Pattern[str], suffix: str | None = None) -> set[str]:
    found: set[str] = set()
    if not root.exists():
        return found
    for path in root.rglob("*"):
        if not path.is_file() or (suffix and path.suffix.lower() != suffix):
            continue
        found.update(ids_in_text(str(path), pattern))
    return found


def nonblank_lines(path: Path) -> int | None:
    if not path.exists():
        return None
    return sum(1 for line in path.read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip())


def jsonl_items(path: Path) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    if not path.exists():
        return items
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            items.append(value)
    return items


def first_existing(paths: Iterable[Path]) -> Path | None:
    return next((path for path in paths if path.exists()), None)


def markdown_depth(root: Path, pattern: re.Pattern[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    if not root.exists():
        return rows
    for path in root.rglob("*.md"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        frontmatter_match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
        frontmatter = frontmatter_match.group(1) if frontmatter_match else ""
        graph_match = re.search(r"(?m)^graph_scope\s*:\s*([^\n#]+)", frontmatter)
        type_match = re.search(r"(?m)^type\s*:\s*([^\n#]+)", frontmatter)
        graph_scope = graph_match.group(1).strip().strip("'\"") if graph_match else ""
        page_type = type_match.group(1).strip().strip("'\"") if type_match else ""
        excluded_types = {"source-synthesis", "来源学习稿", "来源证据", "navigation", "导航", "证据缺口", "question", "问题"}
        legacy_textbook_candidate = (
            graph_scope == "knowledge"
            and page_type not in excluded_types
            and "来源" not in path.relative_to(root).parts
            and "主题地图" not in path.relative_to(root).parts
        )
        explicit_textbook = page_type.lower() in {"教材", "textbook", "教材型知识页"}
        chinese = len(re.findall(r"[\u3400-\u9fff]", net_body(text)))
        raw_chinese = len(re.findall(r"[\u3400-\u9fff]", text))
        timestamps = len(re.findall(r"\b\d{2}:\d{2}:\d{2}\b", text))
        video_sources = ids_in_text(text, pattern)
        book_sources = set(re.findall(r"book:[A-Za-z0-9_\-\u3400-\u9fff]+", text))
        github_sources = set(re.findall(r"github:[A-Za-z0-9_.\-/]+", text, re.I))
        book_locators = len(re.findall(r"oldid=\d+|修订号[：:]?\s*\d+", text))
        github_locators = len(re.findall(r"github\.com/[^\s)]+/(?:blob|tree)/[0-9a-f]{7,40}/", text, re.I))
        web_locators = len(re.findall(r"https?://[^\s)]+", text))
        if video_sources:
            source_mode = "video"
            locators = timestamps
        elif book_sources:
            source_mode = "book"
            locators = book_locators
        elif github_sources:
            source_mode = "github"
            locators = github_locators
        else:
            source_mode = "web"
            locators = web_locators
        sources = len(video_sources | book_sources | github_sources)
        textbook_eligible = explicit_textbook or (
            legacy_textbook_candidate and chinese >= 2500 and locators >= 3
        )
        textbook_level = yaml_value(frontmatter, "textbook_level")
        textbook_series = yaml_value(frontmatter, "textbook_series")
        rows.append({
            "path": str(path),
            "chinese_chars": chinese,
            "raw_chinese_chars": raw_chinese,
            "timestamps": timestamps,
            "source_ids": sources,
            "source_mode": source_mode,
            "locators": locators,
            "page_type": page_type,
            "graph_scope": graph_scope,
            "textbook_eligible": textbook_eligible,
            "explicit_textbook": explicit_textbook,
            "textbook_level": textbook_level,
            "textbook_series": textbook_series,
            "deep": (
                textbook_eligible
                and chinese >= 15000
                and locators >= 8
                and sources >= 2
                and bool(textbook_level)
                and bool(textbook_series)
            ),
        })
    return rows


def load_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def coverage_matrix_gaps(project_roots: list[Path]) -> list[dict[str, str]]:
    gaps: list[dict[str, str]] = []
    for project in project_roots:
        matrix_root = project / "04_覆盖矩阵"
        if not matrix_root.exists():
            continue
        for path in matrix_root.glob("*.csv"):
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    status = (row.get("状态") or "").strip()
                    missing = (row.get("缺口") or "").strip()
                    subtitles = (row.get("字幕可用数") or "").strip()
                    if status != "来源初筛达标" or missing or subtitles in {"", "0"}:
                        gaps.append({
                            "matrix": path.stem,
                            "category": (row.get("类别") or "未命名").strip(),
                            "status": status or "未记录",
                            "subtitle_count": subtitles or "未记录",
                            "gap": missing or ("尚未核验字幕" if subtitles == "0" else "待复核"),
                        })
    return gaps


def render_markdown(report: dict[str, object]) -> str:
    counts = report["counts"]
    gaps = report["gaps"]
    consistency = report["consistency"]
    return f"""---
type: 来源覆盖审计
domain: {report['topic']}
graph_scope: evidence
status: 当前快照
---

# {report['topic']}主题来源与教材化覆盖审计

## 结论

当前来源与知识处理尚未收集、整理完毕。本报告区分候选发现、正式归档、证据可用、知识引用和深度教材化，任何前一层状态都不能替代后一层。

## 分层计数

| 层级 | 数量 |
|---|---:|
| 项目候选来源 | {counts['project_candidates']} |
| 待学习来源 | {counts['waiting_sources']} |
| 已学习台账 | {counts['learned_ledger']} |
| 正式资源来源 | {counts['resource_sources']} |
| 具有字幕证据的来源 | {counts['subtitle_sources']} |
| 被知识库引用的来源 | {counts['knowledge_cited_sources']} |
| 被领域入口直接引用的来源 | {counts['domain_cited_sources']} |
| 被输出文档直接引用的来源 | {counts['output_cited_sources']} |
| 领域Markdown入口 | {counts['domain_markdown']} |
| 输出Markdown | {counts['output_markdown']} |
| 知识库Markdown | {counts['knowledge_markdown']} |
| 教材候选知识页 | {counts['textbook_eligible_pages']} |
| 深度教材页 | {counts['deep_knowledge_pages']} |
| 合法书籍入口 | {counts['book_entries']} |
| 已合法纳入全文的书籍 | {counts['book_full_text_ingested']} |
| GitHub固定版本来源 | {counts['github_entries']} |

## 主要缺口

- 已发现未归档：{gaps['discovered_not_archived']}。
- 已归档但没有字幕证据：{gaps['archived_without_subtitles']}。
- 已有正式资源但未被知识库引用：{gaps['archived_not_cited_in_knowledge']}。
- 已有字幕证据但未进入知识库引用：{gaps['evidence_not_cited_in_knowledge']}。
- 待学习来源：{counts['waiting_sources']}。
- 尚未形成深度教材页的知识文档：{gaps['knowledge_pages_not_deep']}。
- 只登记入口但未纳入全文的书籍：{gaps['books_without_full_text']}。

候选数量表示仍需筛选的发现池，不表示4100条都应当归档。应先完成质量分级和主题缺口排序。

## 搜索与覆盖矩阵

- 已完成查询：{counts['completed_queries']}。
- 待处理查询：{counts['pending_queries']}。
- 失败查询记录：{counts['failed_queries']}。

{chr(10).join(f"- {row['matrix']} / {row['category']}：{row['status']}，字幕{row['subtitle_count']}，{row['gap']}" for row in report['coverage_gaps']) or '- 覆盖矩阵未记录显式缺口'}

## 项目状态一致性

| 指标 | 实际台账 | 机器状态 | 是否一致 |
|---|---:|---:|---|
| 待处理查询 | {consistency['pending_query_lines']} | {consistency['worker_pending_query_count']} | {consistency['pending_queries_match']} |

机器状态与实际台账不一致时，以冲突状态呈现并要求重建检查点，不静默覆盖。

## 深度知识页

{chr(10).join(f"- `{row['path']}`：汉字{row['chinese_chars']}，来源类型{row['source_mode']}，定位{row['locators']}" for row in report['deep_pages']) or '- 暂无'}

## 下一步

1. 先处理已有字幕但未教材化的高价值来源，不以继续搜索代替知识转化。
2. 对待学习来源按主题缺口、证据完整度和来源质量排序。
3. 对无字幕来源保留缺口状态，仅在合法授权下转写。
4. 每完成一份教材页，更新证据矩阵、知识引用和本覆盖审计。
5. 修复项目检查点与实际队列的状态漂移。
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="审计主题从项目候选到教材化知识页的覆盖状态。")
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--project-root", action="append", default=[])
    parser.add_argument("--source-id-regex", default=r"BV[0-9A-Za-z]{10}")
    parser.add_argument("--output-json")
    parser.add_argument("--output-md")
    args = parser.parse_args()

    vault = Path(args.vault_root).resolve()
    topic = args.topic
    pattern = re.compile(args.source_id_regex)
    project_roots = [Path(value).resolve() for value in args.project_root]

    candidates: set[str] = set()
    waiting: set[str] = set()
    learned: set[str] = set()
    pending_query_lines = 0
    completed_query_lines = 0
    failed_query_lines = 0
    worker_pending: int | None = None
    for project in project_roots:
        candidate_file = project / "03_候选来源" / "候选视频.jsonl"
        candidates.update(ids_in_small_files(candidate_file if candidate_file.exists() else project / "03_候选来源", pattern))
        waiting.update(ids_in_small_files(project / "07_学习队列" / "待学习来源.jsonl", pattern))
        learned.update(ids_in_small_files(project / "07_学习队列" / "已学习来源.jsonl", pattern))
        pending_path = project / "02_搜索队列" / "待处理查询.jsonl"
        pending_query_lines += nonblank_lines(pending_path) or 0
        completed_query_lines += nonblank_lines(project / "02_搜索队列" / "已完成查询.jsonl") or 0
        failed_query_lines += nonblank_lines(project / "02_搜索队列" / "失败查询.jsonl") or 0
        state = load_json(project / "05_运行记录" / "自动续跑状态.json")
        value = state.get("pending_query_count")
        if isinstance(value, int):
            worker_pending = value if worker_pending is None else worker_pending + value

    resource_root = vault / "30_资源" / topic
    knowledge_root = vault / "40_知识库" / topic
    domain_candidates = [vault / "20_领域" / "学习主题" / topic, vault / "20_领域" / topic]
    domain_root = first_existing(domain_candidates) or domain_candidates[0]
    output_root = vault / "60_输出" / topic

    resources = ids_in_small_files(resource_root / "来源清单", pattern)
    resources.update(ids_in_paths(resource_root, pattern))
    subtitles = ids_in_paths(resource_root, pattern, ".srt")
    knowledge = ids_in_small_files(knowledge_root, pattern)
    domain = ids_in_small_files(domain_root, pattern)
    output = ids_in_small_files(output_root, pattern)
    depth_rows = markdown_depth(knowledge_root, pattern)
    textbook_rows = [row for row in depth_rows if row["textbook_eligible"]]
    deep_pages = [row for row in depth_rows if row["deep"]]
    domain_markdown = len(list(domain_root.rglob("*.md"))) if domain_root.exists() else 0
    output_markdown = len(list(output_root.rglob("*.md"))) if output_root.exists() else 0
    book_items = jsonl_items(resource_root / "书籍来源" / "合法书籍来源清单.jsonl")
    github_items = jsonl_items(resource_root / "GitHub来源" / "GitHub来源注册表.jsonl")
    book_full_text = sum(1 for item in book_items if item.get("full_text_ingested") is True)
    matrix_gaps = coverage_matrix_gaps(project_roots)

    discovered = candidates | waiting
    evidence_not_knowledge = subtitles - knowledge
    gaps = {
        "discovered_not_archived": len(discovered - resources),
        "archived_without_subtitles": len(resources - subtitles),
        "archived_not_cited_in_knowledge": len(resources - knowledge),
        "evidence_not_cited_in_knowledge": len(evidence_not_knowledge),
        "knowledge_without_resource": len(knowledge - resources),
        "knowledge_pages_not_deep": len(textbook_rows) - len(deep_pages),
        "books_without_full_text": len(book_items) - book_full_text,
    }
    report: dict[str, object] = {
        "schema_version": 1,
        "topic": topic,
        "vault_root": str(vault),
        "counts": {
            "project_candidates": len(candidates),
            "waiting_sources": len(waiting),
            "learned_ledger": len(learned),
            "resource_sources": len(resources),
            "subtitle_sources": len(subtitles),
            "knowledge_cited_sources": len(knowledge),
            "domain_cited_sources": len(domain),
            "output_cited_sources": len(output),
            "domain_markdown": domain_markdown,
            "output_markdown": output_markdown,
            "knowledge_markdown": len(depth_rows),
            "textbook_eligible_pages": len(textbook_rows),
            "deep_knowledge_pages": len(deep_pages),
            "book_entries": len(book_items),
            "book_full_text_ingested": book_full_text,
            "github_entries": len(github_items),
            "completed_queries": completed_query_lines,
            "pending_queries": pending_query_lines,
            "failed_queries": failed_query_lines,
        },
        "gaps": gaps,
        "consistency": {
            "pending_query_lines": pending_query_lines,
            "worker_pending_query_count": worker_pending,
            "pending_queries_match": worker_pending == pending_query_lines,
        },
        "samples": {
            "discovered_not_archived": sorted(discovered - resources)[:100],
            "archived_without_subtitles": sorted(resources - subtitles)[:100],
            "evidence_not_cited_in_knowledge": sorted(evidence_not_knowledge)[:100],
        },
        "coverage_gaps": matrix_gaps,
        "deep_pages": deep_pages,
    }

    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output_json:
        output_json = Path(args.output_json).resolve()
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(payload + "\n", encoding="utf-8")
    if args.output_md:
        output_md = Path(args.output_md).resolve()
        output_md.parent.mkdir(parents=True, exist_ok=True)
        output_md.write_text(render_markdown(report), encoding="utf-8")
    print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
