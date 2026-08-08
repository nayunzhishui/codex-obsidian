#!/usr/bin/env python3
"""Validate a knowledge-only graph and write a topic audit report."""

from __future__ import annotations

import argparse
import json
from collections import Counter, deque
from pathlib import Path


ALLOWED_TYPES = {
    "topic", "concept", "claim", "rule", "method", "process", "case", "counterexample",
    "controversy", "question", "exercise", "capability",
    "主题", "概念", "命题", "规则", "方法", "流程", "案例", "反例", "争议", "问题", "练习", "能力",
}
ALLOWED_RELATIONS = {"属于", "组成", "前置", "支持", "反驳", "导致", "对比", "应用", "例证", "限制", "回答", "评估"}
STRONG_RELATIONS = {"支持", "反驳", "导致"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--graph")
    parser.add_argument("--output")
    args = parser.parse_args()
    vault = Path(args.vault_root).expanduser().resolve()
    topic = args.topic.strip()
    graph_path = Path(args.graph).expanduser().resolve() if args.graph else vault / "70_索引" / topic / "知识内部关系图谱.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8-sig"))
    errors = list(graph.get("errors") or [])
    warnings: list[str] = []
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    ids = [str(node.get("id") or "") for node in nodes]
    counts = Counter(ids)
    errors.extend(f"duplicate knowledge_id: {key}" for key, count in counts.items() if key and count > 1)
    id_set = {value for value in ids if value}
    for node in nodes:
        if node.get("type") not in ALLOWED_TYPES:
            errors.append(f"unsupported node type: {node.get('type')}")
        if str(node.get("path") or "").startswith(("30_资源/", "10_项目/", "50_日志/", "80_模板/")):
            errors.append(f"excluded directory node: {node.get('path')}")
    degrees = Counter()
    belongs = Counter()
    semantic = Counter()
    adjacency = {node_id: set() for node_id in id_set}
    for edge in edges:
        source, target, relation = edge.get("source"), edge.get("target"), edge.get("relation")
        if source not in id_set or target not in id_set:
            errors.append("edge references unknown node")
        if relation not in ALLOWED_RELATIONS:
            errors.append(f"unsupported relation: {relation}")
        if relation in STRONG_RELATIONS and not edge.get("evidence"):
            errors.append(f"strong relation without evidence: {source}->{target}")
        degrees[source] += 1
        degrees[target] += 1
        if source in adjacency and target in adjacency:
            adjacency[source].add(target)
            adjacency[target].add(source)
        if relation == "属于":
            belongs[source] += 1
        else:
            semantic[source] += 1
            semantic[target] += 1
    topic_ids = {
        node["id"] for node in nodes if node.get("type") in {"topic", "主题"}
    }
    reachable = set(topic_ids)
    queue = deque(topic_ids)
    while queue:
        current = queue.popleft()
        for neighbor in adjacency.get(current, ()):
            if neighbor not in reachable:
                reachable.add(neighbor)
                queue.append(neighbor)
    non_topic = [node for node in nodes if node.get("type") not in {"topic", "主题"}]
    for node in non_topic:
        if node["id"] not in reachable:
            warnings.append(f"无法从主题节点到达: {node['id']}")
        if not semantic[node["id"]] and degrees[node["id"]] < 2:
            warnings.append(f"缺少语义关系: {node['id']}")
    isolated = [node["id"] for node in nodes if degrees[node["id"]] == 0]
    isolated_ratio = len(isolated) / len(nodes) if nodes else 1.0
    if nodes and isolated_ratio > 0.05:
        errors.append(f"isolated ratio too high: {isolated_ratio:.3f}")
    average_degree = sum(degrees.values()) / len(nodes) if nodes else 0.0
    if nodes and not 2 <= average_degree <= 6:
        warnings.append(f"平均度不在建议区间2-6: {average_degree:.2f}")
    result = {
        "schema_version": 1,
        "topic": topic,
        "valid": bool(nodes) and not errors,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "isolated_nodes": isolated,
        "isolated_ratio": isolated_ratio,
        "average_degree": average_degree,
        "errors": errors,
        "warnings": warnings,
    }
    output = Path(args.output).expanduser().resolve() if args.output else vault / "70_索引" / topic / "运行记录" / "知识内部关系图谱验收报告.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
