"""Auto-resolve safe conflicts: whitespace, imports, config, package deps."""

import json
import os
import re
from typing import Optional

from .conflict_parser import ConflictBlock, ConflictFile
from .classifier import classify_conflict, ConflictType


def resolve_whitespace(block: ConflictBlock) -> list[str]:
    """Resolve whitespace-only conflict by taking ours."""
    return block.ours


def resolve_formatting(block: ConflictBlock) -> list[str]:
    """Resolve formatting-only conflict by taking ours."""
    return block.ours


def resolve_comments(block: ConflictBlock) -> list[str]:
    """Resolve comment-only conflict by keeping both sets of comments."""
    # Combine unique comment lines
    seen = set()
    result = []
    for line in block.ours + block.theirs:
        stripped = line.strip()
        if stripped not in seen:
            seen.add(stripped)
            result.append(line)
    return result


def resolve_imports(block: ConflictBlock, file_ext: str = "") -> list[str]:
    """Resolve import ordering conflict by merging and sorting imports."""
    all_imports = set()
    non_imports = []

    # Collect all unique import lines
    for line in block.ours + block.theirs:
        stripped = line.strip()
        if not stripped:
            continue
        all_imports.add(stripped)

    # Sort imports
    sorted_imports = sorted(all_imports)

    # For Python: group stdlib, third-party, local
    if file_ext == ".py":
        return _sort_python_imports(sorted_imports)

    return sorted_imports


def _sort_python_imports(imports: list[str]) -> list[str]:
    """Sort Python imports into groups: stdlib, third-party, local."""
    stdlib = []
    third_party = []
    local = []

    for imp in imports:
        if imp.startswith("from .") or imp.startswith("from .."):
            local.append(imp)
        elif imp.startswith("import ") or imp.startswith("from "):
            # Simple heuristic: common stdlib modules
            module = imp.split()[1].split(".")[0]
            stdlib_modules = {
                "os", "sys", "re", "json", "typing", "collections",
                "datetime", "pathlib", "functools", "itertools",
                "abc", "io", "math", "hashlib", "time", "threading",
                "subprocess", "tempfile", "shutil", "logging",
                "dataclasses", "enum", "copy", "uuid", "textwrap",
            }
            if module in stdlib_modules:
                stdlib.append(imp)
            else:
                third_party.append(imp)
        else:
            third_party.append(imp)

    result = []
    if stdlib:
        result.extend(sorted(stdlib))
    if third_party:
        if result:
            result.append("")
        result.extend(sorted(third_party))
    if local:
        if result:
            result.append("")
        result.extend(sorted(local))

    return result


def resolve_package_json_deps(block: ConflictBlock) -> list[str]:
    """Resolve package.json dependency conflict by merging alphabetically."""
    all_deps = {}

    for line in block.ours + block.theirs:
        stripped = line.strip().rstrip(",")
        # Match "package-name": "version"
        match = re.match(r'^"([^"]+)"\s*:\s*"([^"]+)"', stripped)
        if match:
            name, version = match.group(1), match.group(2)
            # If same dep with different versions, take the newer (higher) version
            if name in all_deps:
                existing = all_deps[name]
                # Simple: take theirs (assume newer)
                all_deps[name] = version
            else:
                all_deps[name] = version

    # Reconstruct sorted
    result = []
    sorted_deps = sorted(all_deps.items())
    for i, (name, version) in enumerate(sorted_deps):
        comma = "," if i < len(sorted_deps) - 1 else ""
        result.append(f'    "{name}": "{version}"{comma}')

    return result


def resolve_config_keys(block: ConflictBlock) -> list[str]:
    """Resolve config file conflict by merging unique keys."""
    seen_keys = set()
    result = []

    for line in block.ours + block.theirs:
        stripped = line.strip()
        if not stripped:
            continue

        # Try to extract key (works for YAML, TOML, INI-like)
        key_match = re.match(r'^[\s"\']*([a-zA-Z_][\w.-]*)[\s"\']*[=:]', stripped)
        key = key_match.group(1) if key_match else stripped

        if key not in seen_keys:
            seen_keys.add(key)
            result.append(line)

    return result


def auto_resolve_block(
    block: ConflictBlock,
    file_path: str,
) -> Optional[list[str]]:
    """Attempt to auto-resolve a conflict block.

    Args:
        block: The conflict block.
        file_path: Path to the file (for type heuristics).

    Returns:
        List of resolved lines, or None if not auto-resolvable.
    """
    classification = classify_conflict(block, file_path)

    if not classification.auto_resolvable:
        return None

    file_ext = os.path.splitext(file_path)[1].lower()
    filename = os.path.basename(file_path)

    if classification.conflict_type == ConflictType.WHITESPACE_ONLY:
        return resolve_whitespace(block)

    if classification.conflict_type == ConflictType.FORMATTING:
        return resolve_formatting(block)

    if classification.conflict_type == ConflictType.COMMENT_ONLY:
        return resolve_comments(block)

    if classification.conflict_type == ConflictType.IMPORT_ORDER:
        return resolve_imports(block, file_ext)

    if classification.conflict_type == ConflictType.PACKAGE_DEPS:
        if filename == "package.json":
            return resolve_package_json_deps(block)
        return resolve_config_keys(block)

    if classification.conflict_type == ConflictType.CONFIG_MERGE:
        return resolve_config_keys(block)

    return None


def auto_resolve_file(conflict_file: ConflictFile) -> dict:
    """Auto-resolve all safe conflicts in a file.

    Returns:
        {
            'resolved_count': int,
            'unresolved_count': int,
            'resolutions': {conflict_idx: [resolved_lines]},
            'unresolved': [list of conflict indices],
            'resolved_content': str or None (None if some unresolved),
        }
    """
    resolutions = {}
    unresolved = []

    for i, block in enumerate(conflict_file.conflicts):
        resolution = auto_resolve_block(block, conflict_file.path)
        if resolution is not None:
            resolutions[i] = resolution
        else:
            unresolved.append(i)

    resolved_content = None
    if not unresolved:
        # All resolved - generate clean file
        resolved_content = conflict_file.resolve(resolutions)

    return {
        "resolved_count": len(resolutions),
        "unresolved_count": len(unresolved),
        "resolutions": resolutions,
        "unresolved": unresolved,
        "resolved_content": resolved_content,
    }
