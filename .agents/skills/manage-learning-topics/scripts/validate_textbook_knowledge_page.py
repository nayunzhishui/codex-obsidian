#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def frontmatter(text: str) -> str:
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.S)
    return match.group(1) if match else ""


def has_key(yaml_text: str, key: str) -> bool:
    return re.search(rf"(?m)^{re.escape(key)}\s*:", yaml_text) is not None


def yaml_value(yaml_text: str, key: str) -> str:
    match = re.search(rf"(?m)^{re.escape(key)}\s*:\s*([^#\n]+)", yaml_text)
    return match.group(1).strip().strip("\"'") if match else ""


def net_body(text: str) -> str:
    """Return strict textbook prose, excluding metadata and reference-only material."""
    text = re.sub(r"^---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.S)
    text = re.sub(r"(?ms)^```.*?^```\s*$", "", text)
    text = re.sub(r"(?ms)^~~~.*?^~~~\s*$", "", text)
    text = re.sub(
        r"(?ms)^#{1,6}\s*(?:目录|参考文献|证据索引|来源与覆盖|来源、覆盖与局限|下一步校勘)\s*$.*?(?=^#{1,6}\s|\Z)",
        "",
        text,
    )
    text = re.sub(r"(?m)^#{1,6}\s+.*$", "", text)
    text = re.sub(r"`[^`\n]*`", "", text)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)
    text = re.sub(r"(?m)^\[[^\]]+\]:\s+\S+.*$", "", text)
    text = re.sub(r"https?://\S+|www\.\S+", "", text)
    return text


def substantial_paragraphs(text: str) -> list[str]:
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", net_body(text)):
        normalized = re.sub(r"\s+", "", block)
        normalized = re.sub(r"^[>\-*+\d.、（）()]+", "", normalized)
        if len(re.findall(r"[\u3400-\u9fff]", normalized)) >= 80:
            paragraphs.append(normalized)
    return paragraphs


def duplicate_ratio(current: str, previous: str) -> tuple[float, int]:
    current_paragraphs = substantial_paragraphs(current)
    previous_set = set(substantial_paragraphs(previous))
    duplicated = sum(len(item) for item in current_paragraphs if item in previous_set)
    total = sum(len(item) for item in current_paragraphs)
    return (duplicated / total if total else 0.0), duplicated


def validate_jsonl(path: Path) -> tuple[int, list[str], set[str], dict[str, int]]:
    errors: list[str] = []
    count = 0
    source_ids: set[str] = set()
    locators = {"video": 0, "book": 0, "github": 0, "web": 0}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        count += 1
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"证据矩阵第{line_number}行不是有效JSON: {exc}")
            continue
        for key in ("evidence_id", "source_id", "claim", "evidence_status", "review_status"):
            if not item.get(key):
                errors.append(f"证据矩阵第{line_number}行缺少{key}")
        source_id = str(item.get("source_id") or "")
        if source_id:
            source_ids.add(source_id)
        if item.get("start") and item.get("end"):
            locators["video"] += 1
        if item.get("revision_id") and (item.get("page_title") or item.get("permanent_url")):
            locators["book"] += 1
        if item.get("commit_sha") and (item.get("path") or item.get("permanent_url")):
            locators["github"] += 1
        if item.get("url") and (item.get("retrieved_at") or item.get("published_at")):
            locators["web"] += 1
    return count, errors, source_ids, locators


def main() -> int:
    parser = argparse.ArgumentParser(description="验证来源驱动的教材型中文知识页。")
    parser.add_argument("--input", required=True)
    parser.add_argument("--evidence-file")
    parser.add_argument("--output")
    parser.add_argument("--min-chinese-chars", type=int, default=15000)
    parser.add_argument("--min-sources", type=int, default=5)
    parser.add_argument("--min-timestamps", type=int, default=3)
    parser.add_argument("--min-locators", type=int, default=8)
    parser.add_argument("--min-examples", type=int, default=3)
    parser.add_argument("--min-counterexamples", type=int, default=2)
    parser.add_argument("--previous-level-file")
    parser.add_argument("--max-duplicate-ratio", type=float, default=0.10)
    parser.add_argument(
        "--required-source-type",
        action="append",
        choices=("video", "book", "github", "web"),
        default=[],
    )
    parser.add_argument("--source-mode", choices=("auto", "video", "book", "github", "web"), default="auto")
    args = parser.parse_args()

    path = Path(args.input).resolve()
    text = path.read_text(encoding="utf-8")
    yaml_text = frontmatter(text)
    prose = net_body(text)
    chinese_chars = len(re.findall(r"[\u3400-\u9fff]", prose))
    raw_chinese_chars = len(re.findall(r"[\u3400-\u9fff]", text))
    h1_count = len(re.findall(r"(?m)^# [^#]", text))
    timestamps = len(re.findall(r"\b\d{2}:\d{2}:\d{2}\b", text))
    video_source_ids = set(re.findall(r"\bBV[0-9A-Za-z]{10}\b", text))
    book_source_ids = set(re.findall(r"book:[A-Za-z0-9_\-\u3400-\u9fff]+", text))
    github_source_ids = set(re.findall(r"github:[A-Za-z0-9_.\-/]+", text, re.I))
    examples = len(re.findall(r"(?m)^#{2,4} .*?(?:案例|示例)", text))
    counterexamples = len(re.findall(r"(?m)^#{2,5} .*?(?:反例|失败分析)", text))
    wiki_links = len(re.findall(r"\[\[[^\]]+\]\]", text))

    errors: list[str] = []
    warnings: list[str] = []
    required_keys = (
        "type",
        "domain",
        "knowledge_id",
        "graph_scope",
        "review_status",
        "source",
        "textbook_level",
        "textbook_series",
    )
    for key in required_keys:
        if not has_key(yaml_text, key):
            errors.append(f"YAML缺少字段: {key}")
    if h1_count != 1:
        errors.append(f"H1数量应为1，实际为{h1_count}")
    if chinese_chars < args.min_chinese_chars:
        errors.append(f"汉字数{chinese_chars}低于下限{args.min_chinese_chars}")
    if examples < args.min_examples:
        errors.append(f"案例或示例小节数量{examples}低于下限{args.min_examples}")
    if counterexamples < args.min_counterexamples:
        errors.append(f"反例或失败分析小节数量{counterexamples}低于下限{args.min_counterexamples}")

    textbook_level = yaml_value(yaml_text, "textbook_level")
    allowed_levels = {"入门", "基础", "进阶", "高级", "案例", "专家"}
    if textbook_level and textbook_level not in allowed_levels:
        errors.append(f"textbook_level无效: {textbook_level}")

    required_patterns = {
        "学习目标": r"学完本页|学习目标",
        "使用边界": r"使用说明与边界|适用边界|事实与伦理边界",
        "来源分歧": r"来源分歧|来源之间|争议与反例",
        "学习练习": r"前测|补全练习|无提示复述",
        "迁移任务": r"迁移|新情境",
        "证据索引": r"证据索引|来源证据",
        "校勘清单": r"校勘清单|下一步校勘",
        "关系段": r"(?m)^## 关系\s*$",
    }
    for label, pattern in required_patterns.items():
        if not re.search(pattern, text):
            errors.append(f"缺少教材结构: {label}")
    if wiki_links < 3:
        warnings.append(f"双链数量仅{wiki_links}，建议至少3条受控知识关系")

    evidence_rows = 0
    evidence_source_ids: set[str] = set()
    evidence_locators = {"video": 0, "book": 0, "github": 0, "web": 0}
    if args.evidence_file:
        evidence_path = Path(args.evidence_file).resolve()
        if not evidence_path.exists():
            errors.append(f"证据矩阵不存在: {evidence_path}")
        else:
            evidence_rows, evidence_errors, evidence_source_ids, evidence_locators = validate_jsonl(evidence_path)
            errors.extend(evidence_errors)
            if evidence_rows < args.min_sources:
                errors.append(f"证据矩阵记录数{evidence_rows}不足")
            for required_type in args.required_source_type:
                if evidence_locators[required_type] == 0:
                    errors.append(f"缺少要求的{required_type}来源定位")

    mode = args.source_mode
    if mode == "auto":
        if video_source_ids or evidence_locators["video"]:
            mode = "video"
        elif book_source_ids or evidence_locators["book"]:
            mode = "book"
        elif github_source_ids or evidence_locators["github"]:
            mode = "github"
        else:
            mode = "web"
    all_source_ids = video_source_ids | book_source_ids | github_source_ids | evidence_source_ids
    if len(all_source_ids) < args.min_sources:
        errors.append(f"可识别稳定来源ID为{len(all_source_ids)}，低于下限{args.min_sources}")
    locator_count = timestamps if mode == "video" else evidence_locators[mode]
    locator_minimum = args.min_timestamps if mode == "video" else args.min_locators
    if locator_count < locator_minimum:
        label = "时间戳" if mode == "video" else f"{mode}定位记录"
        errors.append(f"{label}数量{locator_count}低于下限{locator_minimum}")

    repeated_ratio = 0.0
    repeated_chars = 0
    if args.previous_level_file:
        previous_path = Path(args.previous_level_file).resolve()
        if not previous_path.exists():
            errors.append(f"前置层级教材不存在: {previous_path}")
        else:
            previous_text = previous_path.read_text(encoding="utf-8")
            repeated_ratio, repeated_chars = duplicate_ratio(text, previous_text)
            if repeated_ratio > args.max_duplicate_ratio:
                errors.append(
                    f"与前置教材整段重复比例{repeated_ratio:.1%}高于上限{args.max_duplicate_ratio:.1%}"
                )

    report = {
        "schema_version": 2,
        "path": str(path),
        "passed": not errors,
        "metrics": {
            "chinese_chars": chinese_chars,
            "raw_chinese_chars": raw_chinese_chars,
            "textbook_level": textbook_level,
            "h1_count": h1_count,
            "source_mode": mode,
            "source_ids": len(all_source_ids),
            "timestamps": timestamps,
            "locators": evidence_locators,
            "example_sections": examples,
            "counterexample_sections": counterexamples,
            "wiki_links": wiki_links,
            "evidence_rows": evidence_rows,
            "duplicate_paragraph_chars": repeated_chars,
            "duplicate_paragraph_ratio": repeated_ratio,
        },
        "errors": errors,
        "warnings": warnings,
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).resolve().write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
