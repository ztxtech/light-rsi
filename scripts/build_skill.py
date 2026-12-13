#!/usr/bin/env python3
"""把仓库规范文件同步到 Skills CLI 实际安装的目录结构。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, Optional, Sequence


SOURCE_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = SOURCE_ROOT / "skills" / "light-rsi"
PACKAGED_FILES: Dict[str, str] = {
    "LICENSE": "LICENSE",
    "AGENTS.md": "AGENTS.md",
    "agents/document-reviewer.md": "agents/document-reviewer.md",
    "agents/evaluator.md": "agents/evaluator.md",
    "agents/web-research.md": "agents/web-research.md",
    "goal.template.md": "goal.template.md",
    "memory/positive.template.md": "memory/positive.template.md",
    "memory/negative.template.md": "memory/negative.template.md",
    "assets/project.gitignore": "assets/project.gitignore",
    "scripts/manage_project.py": "scripts/manage_project.py",
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """按一个映射表同步或核对 Skill 资源，不删除包目录中的其他文件。

    Args:
        argv: 命令行参数，None 表示读取当前进程的参数。

    Returns:
        完成返回 0，发现过期副本返回 1。

    Examples:
        ```python
        main(["--check"])
        ```
    """
    arguments = _parse_arguments(argv)
    stale_paths = _find_stale_paths()
    if arguments.check:
        return _report_stale_paths(stale_paths)
    return _write_packaged_files(stale_paths)


def _parse_arguments(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    """默认生成安装包副本；`--check` 只读并以退出码标明是否过期。

    Args:
        argv: 命令行参数，None 表示读取当前进程的参数。

    Returns:
        包含选项的解析结果。

    Examples:
        ```python
        _parse_arguments(["--check"])
        ```
    """
    parser = argparse.ArgumentParser(description="同步 Light RSI 的 Agent Skill 资源。")
    parser.add_argument(
        "--check",
        action="store_true",
        help="只检查打包副本是否与仓库规范文件一致。",
    )
    return parser.parse_args(argv)


def _find_stale_paths() -> Dict[Path, bytes]:
    """返回缺失或字节不一致的打包目标；源路径来自静态白名单。

    Returns:
        缺失或过期的打包文件及应写入的内容。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        changes = _find_stale_paths()
        ```
    """
    entry = _safe_packaged_path("SKILL.md")
    if not entry.is_file() or not entry.read_bytes().strip():
        raise ValueError("缺少 Skill 入口 SKILL.md")
    allowed = set(PACKAGED_FILES.values()) | {"SKILL.md"}
    for path in SKILL_ROOT.rglob("*"):
        if path.is_symlink() or (
            not path.is_dir() and path.relative_to(SKILL_ROOT).as_posix() not in allowed
        ):
            raise ValueError(f"打包目录含未声明的资源：{path}")
    stale_paths: Dict[Path, bytes] = {}
    for source_relative, packaged_relative in PACKAGED_FILES.items():
        source_path = SOURCE_ROOT / source_relative
        packaged_path = _safe_packaged_path(packaged_relative)
        if source_path.is_symlink() or not source_path.is_file():
            raise ValueError(f"规范源文件缺失或为符号链接：{source_path}")
        source_content = source_path.read_bytes()
        if not packaged_path.is_file() or packaged_path.read_bytes() != source_content:
            stale_paths[packaged_path] = source_content
    return stale_paths


def _safe_packaged_path(relative_path: str) -> Path:
    """拒绝打包目录中的符号链接，防止生成步骤写到仓库外。

    Args:
        relative_path: 相对根目录的 POSIX 路径。

    Returns:
        通过目录边界检查的打包路径。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _safe_packaged_path("SKILL.md")
        ```
    """
    packaged_relative = SKILL_ROOT.relative_to(SOURCE_ROOT) / relative_path
    if packaged_relative.is_absolute() or ".." in packaged_relative.parts:
        raise ValueError(f"无效的 Skill 打包路径：{relative_path}")
    current = SOURCE_ROOT
    components = packaged_relative.parts
    for index, component in enumerate(components):
        current = current / component
        if current.is_symlink():
            raise ValueError(f"Skill 打包路径含符号链接：{current}")
        is_parent = index < len(components) - 1
        if is_parent and current.exists() and not current.is_dir():
            raise ValueError(f"Skill 打包路径的父级不是目录：{current}")
    return current


def _report_stale_paths(stale_paths: Dict[Path, bytes]) -> int:
    """将不同步的文件逐项列出，便于提交前审查包内容。

    Args:
        stale_paths: 待同步目标路径与规范源文件内容。

    Returns:
        全部一致返回 0，有过期文件返回 1。

    Examples:
        ```python
        _report_stale_paths({})
        ```
    """
    if not stale_paths:
        print("Skill 打包文件与仓库规范源一致。")
        return 0
    print("以下 Skill 打包文件需要重新生成：")
    for path in sorted(stale_paths):
        print(f"- {path.relative_to(SOURCE_ROOT)}")
    return 1


def _write_packaged_files(stale_paths: Dict[Path, bytes]) -> int:
    """只覆写白名单中的生成副本；其他 Skill 文件和旧资源均保留。

    Args:
        stale_paths: 待同步目标路径与规范源文件内容。

    Returns:
        同步成功返回 0。

    Examples:
        ```python
        _write_packaged_files(_find_stale_paths())
        ```
    """
    for destination, content in sorted(stale_paths.items()):
        _safe_packaged_path(destination.relative_to(SKILL_ROOT).as_posix())
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        print(f"已生成：{destination.relative_to(SOURCE_ROOT)}")
    if not stale_paths:
        print("Skill 打包文件已是最新。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        print(f"Skill 资源同步失败：{error}", file=sys.stderr)
        raise SystemExit(2) from error
