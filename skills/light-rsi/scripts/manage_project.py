#!/usr/bin/env python3
"""初始化并安全更新目标项目中的 Light RSI 文件。"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shlex
import stat
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


REPOSITORY_URL = "https://github.com/ztxtech/light-rsi"
MANIFEST_NAME = ".light-rsi-manifest.json"
MANIFEST_VERSION = 1
LOCK_PREFIX = "light-rsi-project-"
LOCK_ROOT = Path("/tmp")
BEGIN_MARKER = b"<!-- light-rsi:begin -->"
END_MARKER = b"<!-- light-rsi:end -->"
AGENT_BLOCK = (
    BEGIN_MARKER
    + b"\n## Light RSI\n\n"
    + b"For each RSI round, follow `.light-rsi/AGENTS.md` and use "
    + b"`.light-rsi/goal.md` as the active goal.\n"
    + END_MARKER
)

# 项目副本只包含循环协议、专家提示词和模板。
# Skill 自身的说明与管理脚本不复制到宿主项目。
RESOURCE_FILES: Dict[str, str] = {
    "LICENSE": "LICENSE",
    "AGENTS.md": "AGENTS.md",
    "agents/document-reviewer.md": "agents/document-reviewer.md",
    "agents/evaluator.md": "agents/evaluator.md",
    "agents/web-research.md": "agents/web-research.md",
    "goal.template.md": "goal.template.md",
    "memory/positive.template.md": "memory/positive.template.md",
    "memory/negative.template.md": "memory/negative.template.md",
    ".gitignore": "assets/project.gitignore",
}
RUNTIME_FILES: Dict[str, str] = {
    "goal.md": "goal.template.md",
    "memory/positive.md": "memory/positive.template.md",
    "memory/negative.md": "memory/negative.template.md",
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """展示主要业务顺序：解析目标、加锁、检查状态，再初始化或更新。

    Args:
        argv: 可选命令行参数；省略时使用进程收到的参数。

    Returns:
        0 表示完成或无需变更；2 表示冲突、输入错误或 I/O 失败。

    Examples:
        ```python
        main(["init", "--project", ".", "--dry-run"])
        ```
    """
    arguments = _parse_arguments(argv)
    skill_root = Path(__file__).resolve().parents[1]

    try:
        project_root = _resolve_project_root(arguments.project)
        with _ProjectLock(project_root):
            if arguments.command == "init":
                return _initialize_project(
                    project_root=project_root,
                    skill_root=skill_root,
                    dry_run=arguments.dry_run,
                )
            return _update_project(
                project_root=project_root,
                skill_root=skill_root,
                accept_current=arguments.accept_current,
                dry_run=arguments.dry_run,
            )
    except (OSError, ValueError) as error:
        print(f"Light RSI 操作失败：{error}", file=sys.stderr)
        return 2


def _parse_arguments(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    """解析明确的项目路径和操作。

    未提供项目路径时只使用当前工作目录，不猜测其他项目路径。

    Args:
        argv: 命令行参数，None 表示读取当前进程的参数。

    Returns:
        包含操作、目标路径和预览选项的参数。

    Examples:
        ```python
        _parse_arguments(["init", "--dry-run"])
        ```
    """
    parser = argparse.ArgumentParser(
        description="在指定项目中初始化或更新 Light RSI 文件。"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    init_parser = commands.add_parser("init", help="初始化项目内的 .light-rsi/")
    init_parser.add_argument(
        "--project",
        default=".",
        help="宿主项目目录；省略时使用当前目录。",
    )
    init_parser.add_argument(
        "--dry-run", action="store_true", help="只显示计划，不写入文件。"
    )

    update_parser = commands.add_parser("update", help="更新项目内的受管文件")
    update_parser.add_argument(
        "--project",
        default=".",
        help="宿主项目目录；省略时使用当前目录。",
    )
    update_parser.add_argument(
        "--accept-current",
        action="store_true",
        help="确认已人工复核本地冲突，并将当前内容记为新基线。",
    )
    update_parser.add_argument(
        "--dry-run", action="store_true", help="只显示计划，不写入文件。"
    )
    return parser.parse_args(argv)


def _resolve_project_root(project_argument: str) -> Path:
    """解析目标目录，避免把写入目标猜成调用方意图。

    Args:
        project_argument: 用户或 Skill 明确选择的项目目录。

    Returns:
        解析后的绝对项目路径。

    Raises:
        ValueError: 路径不存在或不是目录时抛出。

    Examples:
        ```python
        _resolve_project_root(".")
        ```
    """
    project_root = Path(project_argument).expanduser().resolve()
    if not project_root.exists() or not project_root.is_dir():
        raise ValueError(f"项目目录不存在或不是目录：{project_root}")
    return project_root


def _initialize_project(project_root: Path, skill_root: Path, dry_run: bool) -> int:
    """初始化新项目，或为已有受管项目补齐缺失的运行文件。

    Args:
        project_root: 已解析的宿主项目根目录。
        skill_root: 当前已安装 Skill 的根目录，项目副本从这里读取。
        dry_run: True 只预览，False 执行文件写入。

    Returns:
        0 表示已初始化或已经初始化；2 表示未受管目录或输入冲突。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _initialize_project(project, skill, dry_run=True)
        ```
    """
    light_rsi_dir = project_root / ".light-rsi"
    if light_rsi_dir.is_symlink():
        raise ValueError(f".light-rsi 是符号链接，拒绝跟随写入：{light_rsi_dir}")
    if light_rsi_dir.exists():
        manifest_path = light_rsi_dir / MANIFEST_NAME
        if _is_legacy_clone(light_rsi_dir) or not manifest_path.is_file():
            return _explain_unmanaged_install(light_rsi_dir)
        _decode_manifest(_read_optional_regular_file(manifest_path) or b"")
        host = _read_optional_regular_file(project_root / "AGENTS.md")
        if _find_agent_block(host or b"") is None:
            raise ValueError("请先修复宿主 AGENTS.md 中的 Light RSI 标记。")
        # 新克隆不会带入被 Git 忽略的运行文件。使用项目自己的模板，避免隐式升级。
        missing = []
        for name, template in RUNTIME_FILES.items():
            target = _safe_destination(light_rsi_dir, name)
            if _read_optional_regular_file(target) is None:
                source = _safe_destination(light_rsi_dir, template)
                content = _read_optional_regular_file(source)
                if content is None:
                    raise ValueError(f"缺少项目模板：{source}")
                missing.append((target, content))
        if not dry_run:
            _apply_writes(missing, {path: None for path, _ in missing})
        print(
            f"已有受管项目：{light_rsi_dir}，{'待补齐' if dry_run else '已补齐'} {len(missing)} 个运行文件。"
        )
        return 0

    resource_bytes = _load_resources(skill_root)
    host_agents_path = project_root / "AGENTS.md"
    host_agents_before = _read_optional_regular_file(host_agents_path)
    if host_agents_before is None:
        host_agents_after = AGENT_BLOCK + b"\n"
    else:
        has_markers = _contains_markers(host_agents_before)
        has_legacy_pointer = b".light-rsi/" in host_agents_before
        if has_markers or has_legacy_pointer:
            raise ValueError(
                "宿主 AGENTS.md 已有 Light RSI 内容或标记；请人工合并后再初始化："
                f"{host_agents_path}"
            )
        host_agents_after = _append_agent_block(host_agents_before)

    manifest = _new_manifest(resource_bytes)
    manifest["host_agents"] = _new_file_record(AGENT_BLOCK, AGENT_BLOCK)
    manifest_bytes = _encode_manifest(manifest)

    if dry_run:
        print(f"将创建：{light_rsi_dir}")
        print("将复制：" + ", ".join(sorted(resource_bytes)))
        print("将创建运行时文件：" + ", ".join(sorted(RUNTIME_FILES)))
        print(f"将更新宿主指令：{host_agents_path}")
        return 0

    # 整个目录准备完毕才让宿主看见。宿主写入失败时只回收本次创建的文件。
    staging_root = _staging_root(project_root)
    with tempfile.TemporaryDirectory(
        dir=str(staging_root), prefix="light-rsi-"
    ) as temp:
        staged = Path(temp) / ".light-rsi"
        files = dict(resource_bytes)
        for name, template in RUNTIME_FILES.items():
            files[name] = resource_bytes[template]
        files[MANIFEST_NAME] = manifest_bytes
        for name, content in files.items():
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            if name in RUNTIME_FILES:
                target.chmod(0o600)
        if light_rsi_dir.exists() or light_rsi_dir.is_symlink():
            raise ValueError(f"初始化期间目标已出现：{light_rsi_dir}")
        staged.rename(light_rsi_dir)
        try:
            _apply_writes(
                [(host_agents_path, host_agents_after)],
                {host_agents_path: _optional_hash(host_agents_before)},
            )
        except (OSError, ValueError):
            # 仅移除字节仍一致的已知文件，保留并行写入的内容及非空目录。
            for name, content in files.items():
                target = _safe_destination(light_rsi_dir, name)
                if _read_optional_regular_file(target) == content:
                    target.unlink()
            for folder in (
                light_rsi_dir / "agents",
                light_rsi_dir / "memory",
                light_rsi_dir,
            ):
                if folder.is_dir() and not any(folder.iterdir()):
                    folder.rmdir()
            raise
    print(f"已初始化：{light_rsi_dir}")
    print(f"已更新：{host_agents_path}")
    return 0


def _update_project(
    project_root: Path,
    skill_root: Path,
    accept_current: bool,
    dry_run: bool,
) -> int:
    """按清单基线规划更新；未确认本地差异会阻止整轮写入。

    Args:
        project_root: 已解析的宿主项目根目录。
        skill_root: 当前已安装 Skill 的根目录，项目副本从这里读取。
        accept_current: True 登记人工复核的差异，False 遇到差异就停止。
        dry_run: True 只预览，False 执行文件写入。

    Returns:
        0 表示完成或无需变更；2 表示冲突或项目尚未受管。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _update_project(project, skill, accept_current=False, dry_run=True)
        ```
    """
    light_rsi_dir = project_root / ".light-rsi"
    if light_rsi_dir.is_symlink():
        raise ValueError(f".light-rsi 是符号链接，拒绝跟随写入：{light_rsi_dir}")
    if not light_rsi_dir.is_dir():
        raise ValueError(f"项目尚未初始化：{light_rsi_dir}；先调用 init。")

    manifest_path = light_rsi_dir / MANIFEST_NAME
    if (
        _is_legacy_clone(light_rsi_dir)
        or manifest_path.is_symlink()
        or not manifest_path.is_file()
    ):
        return _explain_unmanaged_install(light_rsi_dir)
    manifest_bytes = manifest_path.read_bytes()
    manifest = _decode_manifest(manifest_bytes)
    resources = _load_resources(skill_root)
    writes: List[Tuple[Path, bytes]] = []
    expected_hashes: Dict[Path, Optional[str]] = {}
    conflicts: List[str] = []
    next_manifest = copy.deepcopy(manifest)
    managed_files: Dict[str, Any] = next_manifest["managed_files"]

    for relative_path, incoming in resources.items():
        destination = _safe_destination(light_rsi_dir, relative_path)
        current = _read_optional_regular_file(destination)
        current_hash = _optional_hash(current)
        expected_hashes[destination] = current_hash
        incoming_hash = _sha256(incoming)
        previous = managed_files.get(relative_path)

        if previous is None:
            if current is None:
                writes.append((destination, incoming))
                expected_hashes[destination] = None
                managed_files[relative_path] = _new_file_record(incoming, incoming)
            elif current_hash == incoming_hash:
                managed_files[relative_path] = _new_file_record(incoming, current)
            else:
                conflicts.append(relative_path)
            continue

        previous_content_hash = previous.get("content_sha256")
        previous_source_hash = previous.get("source_sha256")
        if current_hash == incoming_hash:
            # 上次可能在清单落盘前中断；内容已等于本轮资源时可补齐基线。
            managed_files[relative_path] = _new_file_record(incoming, current or b"")
        elif current is None and previous_content_hash is None:
            # 用户已明确接受删除；上游更新不能悄悄恢复该文件。
            managed_files[relative_path] = _new_file_record(incoming, None)
        elif current_hash == previous_content_hash:
            if incoming_hash == previous_source_hash:
                # Skill 源未变时，保留此前已复核的本地合并内容。
                continue
            if previous_content_hash != previous_source_hash:
                # 已复核的本地内容曾偏离旧源；新源出现时必须再次合并审查。
                if accept_current:
                    managed_files[relative_path] = _new_file_record(incoming, current)
                else:
                    conflicts.append(relative_path)
                continue
            if current is not None:
                writes.append((destination, incoming))
                expected_hashes[destination] = current_hash
            managed_files[relative_path] = _new_file_record(incoming, incoming)
        elif accept_current:
            # 只在用户或 Agent 复核后，把本地内容登记为当前 Skill 基线。
            managed_files[relative_path] = _new_file_record(incoming, current)
        else:
            conflicts.append(relative_path)

    removed_upstream = sorted(set(managed_files) - set(resources))
    for relative_path in removed_upstream:
        print(f"上游已移除，项目文件保留：{relative_path}")

    host_agents_path = project_root / "AGENTS.md"
    host_agents_before = _read_optional_regular_file(host_agents_path)
    expected_hashes[host_agents_path] = _optional_hash(host_agents_before)
    previous_host_record = next_manifest.get("host_agents")
    if previous_host_record is None:
        conflicts.append("AGENTS.md（缺少受管区基线）")
    elif host_agents_before is None:
        conflicts.append("AGENTS.md（文件不存在）")
    else:
        block_span = _find_agent_block(host_agents_before)
        if block_span is None:
            conflicts.append("AGENTS.md（Light RSI 标记缺失或格式错误）")
        else:
            start, end = block_span
            current_block = host_agents_before[start:end]
            current_block_hash = _sha256(current_block)
            incoming_block_hash = _sha256(AGENT_BLOCK)
            baseline_hash = previous_host_record.get("content_sha256")
            source_hash = previous_host_record.get("source_sha256")
            if current_block_hash == incoming_block_hash:
                next_manifest["host_agents"] = _new_file_record(
                    AGENT_BLOCK, current_block
                )
            elif current_block_hash == baseline_hash:
                if incoming_block_hash == source_hash:
                    # Skill 指令未变时保留已复核的宿主自定义内容。
                    pass
                elif baseline_hash != source_hash:
                    if accept_current:
                        next_manifest["host_agents"] = _new_file_record(
                            AGENT_BLOCK, current_block
                        )
                    else:
                        conflicts.append("AGENTS.md（受管区需与新 Skill 版本重新合并）")
                else:
                    host_agents_after = (
                        host_agents_before[:start]
                        + AGENT_BLOCK
                        + host_agents_before[end:]
                    )
                    writes.append((host_agents_path, host_agents_after))
                    expected_hashes[host_agents_path] = _sha256(host_agents_before)
                    next_manifest["host_agents"] = _new_file_record(
                        AGENT_BLOCK, AGENT_BLOCK
                    )
            elif accept_current:
                next_manifest["host_agents"] = _new_file_record(
                    AGENT_BLOCK, current_block
                )
            else:
                conflicts.append("AGENTS.md（受管区已被修改）")

    if conflicts:
        print("发现本地冲突；本轮没有写入任何文件：")
        for conflict in conflicts:
            print(f"- {conflict}")
        if not accept_current:
            print(
                "请先检查并合并冲突；确认当前内容已复核后，"
                "再显式运行 update --accept-current。"
            )
        return 2

    next_manifest["source_repo"] = REPOSITORY_URL
    next_manifest["format_version"] = MANIFEST_VERSION
    next_manifest_path = light_rsi_dir / MANIFEST_NAME
    expected_hashes[next_manifest_path] = _sha256(manifest_bytes)
    next_manifest_bytes = _encode_manifest(next_manifest)
    if next_manifest_bytes != manifest_bytes:
        writes.append((next_manifest_path, next_manifest_bytes))

    if dry_run:
        if writes:
            print("将写入：")
            for destination, _ in writes:
                print(f"- {destination}")
        else:
            print("当前项目文件已与已安装 Skill 一致；无需写入。")
        return 0

    _apply_writes(writes, expected_hashes)
    print(f"更新完成：{light_rsi_dir}")
    print(f"文件写入数：{len(writes)}")
    return 0


def _load_resources(skill_root: Path) -> Dict[str, bytes]:
    """从当前已安装 Skill 读取项目副本。

    Args:
        skill_root: 当前已安装 Skill 的根目录。

    Returns:
        目标项目相对路径到规范文件字节内容的映射。

    Raises:
        ValueError: 白名单资源缺失、不是普通文件或是符号链接时抛出。

    Examples:
        ```python
        _load_resources(Path("skills/light-rsi"))
        ```
    """
    resources: Dict[str, bytes] = {}
    for project_relative, skill_relative in RESOURCE_FILES.items():
        source = _safe_destination(skill_root, skill_relative)
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"Skill 资源缺失或为符号链接：{source}")
        resources[project_relative] = source.read_bytes()
    return resources


def _new_manifest(resources: Dict[str, bytes]) -> Dict[str, Any]:
    """建立由主 Agent 的 Skill 内容驱动的项目基线清单。

    Args:
        resources: 项目相对路径及对应的资源字节。

    Returns:
        待补充宿主指令摘要的初始清单。

    Examples:
        ```python
        _new_manifest({"AGENTS.md": b"rules"})
        ```
    """
    return {
        "format_version": MANIFEST_VERSION,
        "source_repo": REPOSITORY_URL,
        "managed_files": {
            relative_path: _new_file_record(content, content)
            for relative_path, content in sorted(resources.items())
        },
        "host_agents": None,
    }


def _new_file_record(
    source_content: bytes, project_content: Optional[bytes]
) -> Dict[str, Optional[str]]:
    """分别记录 Skill 源版本与项目副本基线，支持审阅后保留本地合并。

    Args:
        source_content: 技能发布的原始内容。
        project_content: 人工确认的内容，None 表示确认删除。

    Returns:
        来源和实际内容的摘要对。

    Examples:
        ```python
        _new_file_record(b"rules", None)
        ```
    """
    return {
        "source_sha256": _sha256(source_content),
        "content_sha256": _optional_hash(project_content),
    }


def _decode_manifest(raw: bytes) -> Dict[str, Any]:
    """校验受管清单结构；损坏或未知版本时停止，防止猜测文件归属。

    Args:
        raw: UTF-8 编码的清单。

    Returns:
        已验证版本、路径和摘要的清单。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _decode_manifest(_encode_manifest(_new_manifest({})))
        ```
    """
    manifest = json.loads(raw.decode("utf-8"))
    if (
        not isinstance(manifest, dict)
        or manifest.get("format_version") != MANIFEST_VERSION
    ):
        raise ValueError("受管清单版本不受支持；未修改项目文件。")
    managed_files = manifest.get("managed_files")
    host_agents = manifest.get("host_agents")
    if not isinstance(managed_files, dict):
        raise ValueError("受管清单缺少 managed_files；未修改项目文件。")
    if host_agents is not None and not isinstance(host_agents, dict):
        raise ValueError("受管清单中的 host_agents 格式错误；未修改项目文件。")
    for relative_path, record in managed_files.items():
        if not _is_safe_relative_path(relative_path) or not isinstance(record, dict):
            raise ValueError("受管清单包含无效路径或记录；未修改项目文件。")
        _validate_file_record(record)
    if host_agents is not None:
        _validate_file_record(host_agents)
    return manifest


def _validate_file_record(record: Dict[str, Any]) -> None:
    """拒绝不完整哈希，避免把无效基线当成可覆盖许可。

    Args:
        record: 包含来源和项目内容摘要的记录。

    Returns:
        None: 校验成功。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _validate_file_record(_new_file_record(b"v1", b"local"))
        ```
    """
    digest_pattern = re.compile(r"^[0-9a-f]{64}$")
    source_hash = record.get("source_sha256")
    content_hash = record.get("content_sha256")
    if "content_sha256" not in record:
        raise ValueError("受管清单缺少 content_sha256。")
    if not isinstance(source_hash, str) or not digest_pattern.fullmatch(source_hash):
        raise ValueError("受管清单包含无效的 source_sha256。")
    if content_hash is not None and (
        not isinstance(content_hash, str) or not digest_pattern.fullmatch(content_hash)
    ):
        raise ValueError("受管清单包含无效的 content_sha256。")


def _encode_manifest(manifest: Dict[str, Any]) -> bytes:
    """生成稳定排序的清单字节，减少无意义差异并便于人工审查。

    Args:
        manifest: 通过结构检查的项目清单。

    Returns:
        带末尾换行的 UTF-8 JSON 字节。

    Examples:
        ```python
        _encode_manifest(_new_manifest({}))
        ```
    """
    serialized_manifest = json.dumps(
        manifest, ensure_ascii=False, indent=2, sort_keys=True
    )
    return (serialized_manifest + "\n").encode("utf-8")


def _is_safe_relative_path(value: Any) -> bool:
    """仅接受项目内 POSIX 相对路径，拒绝清单路径逃逸。

    Args:
        value: 待检查的路径值。

    Returns:
        可作为项目相对路径时返回 True。

    Examples:
        ```python
        _is_safe_relative_path("../other")
        ```
    """
    if not isinstance(value, str) or not value or value == ".":
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts and "\\" not in value


def _safe_destination(light_rsi_dir: Path, relative_path: str) -> Path:
    """检查每级目录都不是符号链接，阻断项目内路径跳转到外部。

    Args:
        light_rsi_dir: 项目的协议目录或资源根目录。
        relative_path: 相对根目录的 POSIX 路径。

    Returns:
        位于指定目录内的文件路径。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _safe_destination(Path(".light-rsi"), "goal.md")
        ```
    """
    if not _is_safe_relative_path(relative_path):
        raise ValueError(f"无效的项目相对路径：{relative_path}")
    if light_rsi_dir.is_symlink():
        raise ValueError(f"拒绝写入符号链接：{light_rsi_dir}")
    destination = light_rsi_dir.joinpath(*PurePosixPath(relative_path).parts)
    current = light_rsi_dir
    for part in PurePosixPath(relative_path).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"受管路径含符号链接，拒绝写入：{current}")
        if current != destination and current.exists() and not current.is_dir():
            raise ValueError(f"受管路径的父级不是目录：{current}")
    return destination


def _read_optional_regular_file(path: Path) -> Optional[bytes]:
    """读取普通文件；符号链接、目录和特殊文件都作为边界错误处理。

    Args:
        path: 待检查的文件路径。

    Returns:
        文件字节，缺失时为 None。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _read_optional_regular_file(Path("AGENTS.md"))
        ```
    """
    if path.is_symlink():
        raise ValueError(f"拒绝读取符号链接：{path}")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"预期为普通文件：{path}")
    return path.read_bytes()


def _optional_hash(content: Optional[bytes]) -> Optional[str]:
    """缺失文件用 None 表示；存在文件始终使用内容摘要比较。

    Args:
        content: 文件字节，允许缺失的接口用 None 表示缺失。

    Returns:
        十六进制摘要，文件缺失时为 None。

    Examples:
        ```python
        _optional_hash(None)
        ```
    """
    return _sha256(content) if content is not None else None


def _sha256(content: bytes) -> str:
    """为字节内容生成稳定摘要，供更新前的本地修改检测使用。

    Args:
        content: 文件字节，允许缺失的接口用 None 表示缺失。

    Returns:
        64 位十六进制字符串。

    Examples:
        ```python
        _sha256(b"rules")
        ```
    """
    return hashlib.sha256(content).hexdigest()


def _append_agent_block(host_agents: bytes) -> bytes:
    """在原有宿主指令末尾添加唯一标记区，只补必要的分隔换行。

    Args:
        host_agents: 原有宿主指令的字节内容。

    Returns:
        附带新标记区的完整宿主指令。

    Examples:
        ```python
        _append_agent_block(b"# Project")
        ```
    """
    if not host_agents or host_agents.endswith(b"\n\n"):
        separator = b""
    elif host_agents.endswith(b"\n"):
        separator = b"\n"
    else:
        separator = b"\n\n"
    return host_agents + separator + AGENT_BLOCK + b"\n"


def _contains_markers(content: bytes) -> bool:
    """判断是否已有任一标记；不完整标记不能安全地自动修复。

    Args:
        content: 文件字节，允许缺失的接口用 None 表示缺失。

    Returns:
        发现任一标记时返回 True。

    Examples:
        ```python
        _contains_markers(AGENT_BLOCK)
        ```
    """
    return BEGIN_MARKER in content or END_MARKER in content


def _find_agent_block(content: bytes) -> Optional[Tuple[int, int]]:
    """返回完整受管区的字节范围；重复、缺失或反序标记都会拒绝更新。

    Args:
        content: 文件字节，允许缺失的接口用 None 表示缺失。

    Returns:
        起点和开区间终点，无法唯一定位时为 None。

    Examples:
        ```python
        _find_agent_block(AGENT_BLOCK)
        ```
    """
    if content.count(BEGIN_MARKER) != 1 or content.count(END_MARKER) != 1:
        return None
    start = content.find(BEGIN_MARKER)
    end_marker_start = content.find(END_MARKER)
    if start < 0 or end_marker_start < start:
        return None
    end = end_marker_start + len(END_MARKER)
    return start, end


def _apply_writes(
    writes: Iterable[Tuple[Path, bytes]], expected_hashes: Dict[Path, Optional[str]]
) -> None:
    """先核对全部决策输入，再逐个替换目标；清单由调用方最后写入。

    Args:
        writes: 已通过冲突判断的目标路径与新字节内容，清单应排在最后。
        expected_hashes: 规划时每个读取路径的内容摘要；None 表示当时不存在。

    Returns:
        None: 所有计划写入均已完成。

    Raises:
        ValueError: 目标在规划后发生变化，或写入目标缺少预期摘要时抛出。
        OSError: 文件系统无法完成写入时由底层传播。

    Examples:
        ```python
        _apply_writes([], {})
        ```
    """
    planned_writes = list(writes)
    for destination, expected_hash in expected_hashes.items():
        current = _read_optional_regular_file(destination)
        if _optional_hash(current) != expected_hash:
            raise ValueError(f"文件在规划后发生变化；本轮停止：{destination}")
    for destination, _ in planned_writes:
        if destination not in expected_hashes:
            raise ValueError(f"写入计划缺少冲突基线：{destination}")

    for destination, content in planned_writes:
        destination.parent.mkdir(parents=True, exist_ok=True)
        _write_managed_file(destination, content, expected_hashes[destination])


def _staging_root(parent: Path) -> Path:
    """优先使用 /tmp。跨卷时在目标卷暂存，保证原子替换。

    Args:
        parent: 待写入文件所在的目录。

    Returns:
        与目标同卷的暂存目录。

    Examples:
        ```python
        _staging_root(Path.cwd())
        ```
    """
    return LOCK_ROOT if LOCK_ROOT.stat().st_dev == parent.stat().st_dev else parent


def _write_managed_file(
    destination: Path, content: bytes, expected: Optional[str]
) -> None:
    """写入完整内容并重新核对目标，再在同一文件系统中原子替换。

    Args:
        destination: 目标文件的绝对路径。
        content: 文件字节，允许缺失的接口用 None 表示缺失。
        expected: 规划时的 SHA-256，None 表示只允许新建。

    Returns:
        None: 文件已落盘。

    Raises:
        ValueError: 输入或文件状态不符合上述约束时抛出。

    Examples:
        ```python
        _write_managed_file(project / "AGENTS.md", AGENT_BLOCK, None)
        ```
    """
    with tempfile.NamedTemporaryFile(
        dir=str(_staging_root(destination.parent)), prefix="light-rsi-", delete=False
    ) as staged:
        temporary = Path(staged.name)
        try:
            staged.write(content)
            staged.flush()
            os.fsync(staged.fileno())
            staged.close()
            if destination.resolve() != destination:
                raise ValueError(f"路径包含符号链接：{destination}")
            if _optional_hash(_read_optional_regular_file(destination)) != expected:
                raise ValueError(f"目标已变化：{destination}")
            if expected is None:
                # 原子创建，若其他进程抢先创建则保留其文件。
                os.link(temporary, destination)
            else:
                temporary.chmod(stat.S_IMODE(destination.stat().st_mode))
                os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)


class _ProjectLock:
    """以项目路径哈希命名；进程被强制终止时锁留在 /tmp 供人工清理。"""

    def __init__(self, project_root: Path) -> None:
        """根据项目路径建立独立的锁标识。

        Args:
            project_root: 宿主项目的绝对路径。

        Returns:
            None: 创建锁对象，进入上下文才占用锁。

        Examples:
            ```python
            lock = _ProjectLock(Path.cwd())
            ```
        """
        self.project_root = project_root
        self.lock_path = LOCK_ROOT / (
            LOCK_PREFIX
            + hashlib.sha256(str(project_root).encode("utf-8")).hexdigest()[:24]
        )
        self.created = False

    def __enter__(self) -> "_ProjectLock":
        """创建排他锁；已有锁时拒绝运行，避免并发写入。

        Returns:
            已持有排他锁的当前对象。

        Raises:
            ValueError: 输入或文件状态不符合上述约束时抛出。

        Examples:
            ```python
            with _ProjectLock(Path.cwd()) as lock:
                print(lock.lock_path)
            ```
        """
        try:
            descriptor = os.open(
                self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
        except FileExistsError as error:
            raise ValueError(
                f"检测到正在运行或异常退出的项目锁：{self.lock_path}；确认没有更新进程后再手动删除。"
            ) from error
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as lock_file:
                lock_file.write(f"pid={os.getpid()}\nproject={self.project_root}\n")
                lock_file.flush()
                os.fsync(lock_file.fileno())
        except OSError:
            self.lock_path.unlink(missing_ok=True)
            raise
        self.created = True
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """仅删除本次进程成功创建的锁文件。

        Args:
            exc_type: 异常类型，正常退出为 None。
            exc_value: 异常实例，正常退出为 None。
            traceback: 异常栈，正常退出为 None。

        Returns:
            None: 保留上下文中的异常。

        Examples:
            ```python
            with _ProjectLock(Path.cwd()):
                print("locked")
            ```
        """
        if self.created:
            self.lock_path.unlink(missing_ok=True)


def _is_legacy_clone(light_rsi_dir: Path) -> bool:
    """识别独立 Git 仓库和工作树，避免把手工安装当成受管副本。

    Args:
        light_rsi_dir: 项目的协议目录或资源根目录。

    Returns:
        发现 Git 元数据标记时返回 True。

    Examples:
        ```python
        _is_legacy_clone(Path(".light-rsi"))
        ```
    """
    marker = light_rsi_dir / ".git"
    return marker.is_symlink() or marker.exists()


def _explain_unmanaged_install(light_rsi_dir: Path) -> int:
    """提示手动迁移。远端地址可能携带凭据，诊断只显示本地路径。

    Args:
        light_rsi_dir: 项目的协议目录或资源根目录。

    Returns:
        退出码 2，表示需要人工处理。

    Examples:
        ```python
        _explain_unmanaged_install(Path(".light-rsi"))
        ```
    """
    if _is_legacy_clone(light_rsi_dir):
        print(f"检测到旧版 Git 安装：{light_rsi_dir}")
        print(
            f"备份本地修改并核对远端后，可运行 git -C {shlex.quote(str(light_rsi_dir))} pull --ff-only"
        )
    else:
        print(f"检测到未受管目录，请备份并核实内容：{light_rsi_dir}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
