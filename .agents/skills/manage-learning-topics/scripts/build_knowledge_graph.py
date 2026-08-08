#!/usr/bin/env python3
"""Build a knowledge-only graph from Obsidian object metadata and explicit relations."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path


ALLOWED_TYPES = {
    "topic", "concept", "claim", "rule", "method", "process", "case", "counterexample",
    "controversy", "question", "exercise", "capability",
    "主题", "概念", "命题", "规则", "方法", "流程", "案例", "反例", "争议", "问题", "练习", "能力",
}
ALLOWED_RELATIONS = {"属于", "组成", "前置", "支持", "反驳", "导致", "对比", "应用", "例证", "限制", "回答", "评估"}
STRONG_RELATIONS = {"支持", "反驳", "导致"}
RELATION_LINE = re.compile(
    r"^\s*-\s*(属于|组成|前置|支持|反驳|导致|对比|应用|例证|限制|回答|评估)(?:（[^）]*）|\([^)]*\))?\s*[:：]\s*\[\[([^\]]+)\]\](.*)$"
)


def parse_frontmatter(text: str) -> dict[str, object]:
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    if len(lines) < 3:
        return {}
    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}
    result: dict[str, object] = {}
    for line in lines[1:end]:
        if ":" not in line or line.startswith((" ", "\t", "-")):
            continue
        key, value = line.split(":", 1)
        raw = value.strip()
        if raw.startswith("[") and raw.endswith("]"):
            result[key.strip()] = [item.strip().strip("'\"") for item in raw[1:-1].split(",") if item.strip()]
        else:
            result[key.strip()] = raw.strip("'\"")
    return result


def heading_title(text: str, fallback: str) -> str:
    match = re.search(r"^#\s+(.+)$", text, re.M)
    return match.group(1).strip() if match else fallback


def relations_section(text: str) -> list[str]:
    match = re.search(r"^##\s+关系\s*$", text, re.M)
    if not match:
        return []
    remainder = text[match.end():]
    next_heading = re.search(r"^##\s+", remainder, re.M)
    return remainder[:next_heading.start() if next_heading else len(remainder)].splitlines()


def link_stem(value: str) -> str:
    target = value.split("|", 1)[0].split("#", 1)[0].replace("\\", "/")
    return Path(target).stem.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()
    vault = Path(args.vault_root).expanduser().resolve()
    topic = args.topic.strip()
    knowledge_root = vault / "40_知识库" / topic
    if not knowledge_root.is_dir():
        raise SystemExit(f"missing topic knowledge root: {knowledge_root}")

    nodes: list[dict] = []
    files_by_stem: dict[str, str] = {}
    text_by_id: dict[str, str] = {}
    errors: list[str] = []
    for path in knowledge_root.rglob("*.md"):
        text = path.read_text(encoding="utf-8-sig")
        meta = parse_frontmatter(text)
        object_type = str(meta.get("type") or "").strip()
        if str(meta.get("graph_scope") or "").strip() != "knowledge" or object_type not in ALLOWED_TYPES:
            continue
        knowledge_id = str(meta.get("knowledge_id") or "").strip()
        if not knowledge_id:
            errors.append(f"{path.relative_to(vault)}: missing knowledge_id")
            continue
        if any(node["id"] == knowledge_id for node in nodes):
            errors.append(f"duplicate knowledge_id: {knowledge_id}")
            continue
        relative = path.relative_to(vault).as_posix()
        nodes.append({
            "id": knowledge_id,
            "label": heading_title(text, path.stem),
            "type": object_type,
            "domain": str(meta.get("domain") or topic),
            "review_status": str(meta.get("review_status") or meta.get("status") or ""),
            "path": relative,
            "source": meta.get("source") or [],
        })
        files_by_stem[path.stem] = knowledge_id
        text_by_id[knowledge_id] = text

    edges: list[dict] = []
    edge_keys: set[tuple[str, str, str]] = set()
    for node in nodes:
        source = node["id"]
        for line in relations_section(text_by_id[source]):
            match = RELATION_LINE.match(line)
            if not match:
                if "[[" in line:
                    errors.append(f"{node['path']}: unsupported relation line: {line.strip()}")
                continue
            relation, raw_target, tail = match.groups()
            target_stem = link_stem(raw_target)
            target = files_by_stem.get(target_stem)
            if not target:
                errors.append(f"{node['path']}: unresolved knowledge relation target {raw_target}")
                continue
            evidence_match = re.search(r"证据\s*[:：]\s*`?([^`;；]+)", tail)
            evidence = evidence_match.group(1).strip() if evidence_match else ""
            if relation in STRONG_RELATIONS and not evidence:
                errors.append(f"{node['path']}: {relation} relation requires evidence")
            key = (source, relation, target)
            if key in edge_keys:
                continue
            edge_keys.add(key)
            edges.append({
                "source": source,
                "relation": relation,
                "target": target,
                "evidence": evidence,
                "generated_by": "explicit_wikilink",
                "review_status": node["review_status"],
            })

    graph = {
        "schema_version": 1,
        "graph_kind": "knowledge-internal",
        "topic": topic,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "nodes": nodes,
        "edges": edges,
        "errors": errors,
    }
    output = Path(args.output).expanduser().resolve() if args.output else vault / "70_索引" / topic / "知识内部关系图谱.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"nodes": len(nodes), "edges": len(edges), "errors": len(errors), "output": str(output)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
