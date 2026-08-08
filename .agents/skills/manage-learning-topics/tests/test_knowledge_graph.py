import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def write_object(path: Path, knowledge_id: str, kind: str, title: str, relations: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ntype: {kind}\ndomain: 测试\nknowledge_id: {knowledge_id}\ngraph_scope: knowledge\nreview_status: 已复核\n---\n\n# {title}\n\n## 关系\n\n{relations}\n",
        encoding="utf-8",
    )


def test_builds_only_explicit_knowledge_graph(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# rules", encoding="utf-8")
    root = tmp_path / "40_知识库" / "测试"
    write_object(root / "主题地图" / "测试主题.md", "test.topic", "主题", "测试主题", "")
    write_object(root / "概念" / "概念甲.md", "test.a", "概念", "概念甲", "- 属于：[[测试主题]]\n- 前置：[[方法乙]]")
    write_object(root / "方法" / "方法乙.md", "test.b", "方法", "方法乙", "- 属于：[[测试主题]]\n- 应用：[[概念甲]]")
    (root / "来源").mkdir()
    (root / "来源" / "README.md").write_text("# README", encoding="utf-8")
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts" / "build_knowledge_graph.py"),
        "--vault-root", str(tmp_path), "--topic", "测试",
    ])
    assert result.returncode == 0
    graph = json.loads((tmp_path / "70_索引" / "测试" / "知识内部关系图谱.json").read_text(encoding="utf-8"))
    assert len(graph["nodes"]) == 3
    assert all("README" not in node["label"] for node in graph["nodes"])
    assert len(graph["edges"]) == 4


def test_graph_view_configuration_hides_orphans(tmp_path):
    path = tmp_path / ".obsidian" / "graph.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"showOrphans": True}), encoding="utf-8")
    subprocess.run([
        sys.executable, str(ROOT / "scripts" / "configure_knowledge_graph_view.py"),
        "--vault-root", str(tmp_path), "--apply",
    ], check=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["search"] == "[graph_scope:knowledge]"
    assert data["showOrphans"] is False
    assert data["showArrow"] is True
    assert data["colorGroups"]
    assert "groups" not in data


def test_validator_accepts_indirect_topic_reachability(tmp_path):
    root = tmp_path / "40_知识库" / "测试"
    write_object(root / "主题地图" / "测试主题.md", "test.topic", "主题", "测试主题", "")
    write_object(
        root / "概念" / "概念甲.md",
        "test.a",
        "概念",
        "概念甲",
        "- 属于：[[测试主题]]\n- 前置：[[方法乙]]",
    )
    write_object(
        root / "方法" / "方法乙.md",
        "test.b",
        "方法",
        "方法乙",
        "- 应用：[[概念甲]]",
    )
    subprocess.run([
        sys.executable, str(ROOT / "scripts" / "build_knowledge_graph.py"),
        "--vault-root", str(tmp_path), "--topic", "测试",
    ], check=True)
    subprocess.run([
        sys.executable, str(ROOT / "scripts" / "validate_knowledge_graph.py"),
        "--vault-root", str(tmp_path), "--topic", "测试",
    ], check=True)
    report = json.loads(
        (tmp_path / "70_索引" / "测试" / "运行记录" / "知识内部关系图谱验收报告.json")
        .read_text(encoding="utf-8")
    )
    assert report["valid"] is True
    assert not any("无法从主题节点到达" in warning for warning in report["warnings"])
