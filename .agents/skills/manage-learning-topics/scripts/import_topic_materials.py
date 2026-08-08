#!/usr/bin/env python3
"""Plan or apply a non-destructive, hash-verified topic material import."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path


APPROVAL_TOKEN = "已批准导入"
EXCLUDED_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache"}


def validate_topic(value: str) -> str:
    topic = value.strip()
    if not topic or topic in {".", ".."} or re.search(r'[<>:"/\\|?*\x00-\x1f]', topic):
        raise argparse.ArgumentTypeError("主题名不能为空或包含路径非法字符")
    return topic


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def write_manifest(path: Path, manifest: dict) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--vault-root", required=True)
    parser.add_argument("--topic", required=True, type=validate_topic)
    parser.add_argument("--output")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-token", default="")
    args = parser.parse_args()

    source = Path(args.source_root).expanduser().resolve()
    vault = Path(args.vault_root).expanduser().resolve()
    if not source.is_dir():
        raise SystemExit(f"来源目录不存在：{source}")
    if not (vault / "AGENTS.md").is_file():
        raise SystemExit(f"不是受支持的 Vault：{vault}")
    target_root = (vault / "30_资源" / args.topic / source.name).resolve()
    if within(source, target_root) or within(target_root, source):
        raise SystemExit("来源和目标目录不能互相包含")

    records = []
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        if any(part in EXCLUDED_NAMES for part in path.parts) or path.suffix == ".pyc":
            continue
        relative = path.relative_to(source)
        target = (target_root / relative).resolve()
        if not within(target, target_root):
            raise SystemExit(f"目标越界：{target}")
        if path.is_symlink():
            records.append(
                {
                    "source": str(path),
                    "relative_path": relative.as_posix(),
                    "target": str(target),
                    "size": 0,
                    "source_hash": None,
                    "target_hash": None,
                    "status": "符号链接跳过",
                }
            )
            continue
        source_hash = file_hash(path)
        if not target.exists():
            status = "待导入"
            target_hash = None
        elif not target.is_file():
            status = "路径冲突"
            target_hash = None
        else:
            target_hash = file_hash(target)
            status = "已存在相同文件" if target_hash == source_hash else "内容冲突"
        records.append(
            {
                "source": str(path),
                "relative_path": relative.as_posix(),
                "target": str(target),
                "size": path.stat().st_size,
                "source_hash": source_hash,
                "target_hash": target_hash,
                "status": status,
            }
        )

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = (
        Path(args.output).expanduser().resolve()
        if args.output
        else vault / "70_索引" / args.topic / "运行记录" / f"{timestamp}_导入清单.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 1,
        "source_root": str(source),
        "target_root": str(target_root),
        "topic": args.topic,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": "apply" if args.apply else "plan",
        "records": records,
    }
    write_manifest(output, manifest)

    if args.apply:
        if args.approval_token != APPROVAL_TOKEN:
            raise SystemExit("应用导入需要 --approval-token 已批准导入")
        for record in records:
            if record["status"] != "待导入":
                continue
            source_path = Path(record["source"])
            target_path = Path(record["target"])
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, target_path)
            if file_hash(target_path) != record["source_hash"]:
                raise SystemExit(f"复制后校验失败：{target_path}")
            record["status"] = "已导入"
            write_manifest(output, manifest)
        manifest["applied_at"] = datetime.now().astimezone().isoformat(timespec="seconds")

    manifest["summary"] = {
        status: sum(record["status"] == status for record in records)
        for status in sorted({record["status"] for record in records})
    }
    write_manifest(output, manifest)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
