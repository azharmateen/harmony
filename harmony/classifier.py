"""Classify conflict type using heuristics and file type awareness."""

import os
import re
from enum import Enum
from dataclasses import dataclass
from typing import Optional

from .conflict_parser import ConflictBlock


class ConflictType(Enum):
    """Types of merge conflicts."""
    WHITESPACE_ONLY = "whitespace_only"
    IMPORT_ORDER = "import_order"
    BOTH_ADDED_DIFFERENT = "both_added_different"
    BOTH_MODIFIED_SAME = "both_modified_same"
    CONFIG_MERGE = "config_merge"
    PACKAGE_DEPS = "package_deps"
    GENUINE_SEMANTIC = "genuine_semantic"
    COMMENT_ONLY = "comment_only"
    FORMATTING = "formatting"


@dataclass
class ConflictClassification:
    """Classification result for a conflict block."""
    conflict_type: ConflictType
    confidence: float  # 0.0 - 1.0
    auto_resolvable: bool
    description: str
    suggested_strategy: str  # "ours", "theirs", "both", "merge", "ai", "manual"


# File extension categories
CONFIG_FILES = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".xml"}
PACKAGE_FILES = {"package.json", "Cargo.toml", "Gemfile", "go.mod", "pyproject.toml", "requirements.txt"}


def _normalize_whitespace(text: str) -> str:
    """Normalize all whitespace for comparison."""
    return re.sub(r"\s+", " ", text).strip()


def _is_whitespace_only(block: ConflictBlock) -> bool:
    """Check if difference is only whitespace."""
    ours_norm = _normalize_whitespace(block.ours_text)
    theirs_norm = _normalize_whitespace(block.theirs_text)
    return ours_norm == theirs_norm


def _is_import_conflict(block: ConflictBlock, file_ext: str) -> bool:
    """Check if conflict is in import statements."""
    import_patterns = {
        ".py": re.compile(r"^\s*(import |from .+ import )"),
        ".js": re.compile(r"^\s*(import |const .+ = require|require\()"),
        ".ts": re.compile(r"^\s*(import |const .+ = require|require\()"),
        ".jsx": re.compile(r"^\s*(import |const .+ = require)"),
        ".tsx": re.compile(r"^\s*(import |const .+ = require)"),
        ".java": re.compile(r"^\s*import\s+"),
        ".go": re.compile(r'^\s*"[^"]+"\s*$'),
        ".rs": re.compile(r"^\s*use\s+"),
    }

    pattern = import_patterns.get(file_ext)
    if not pattern:
        return False

    all_lines = block.ours + block.theirs
    import_lines = sum(1 for line in all_lines if line.strip() and pattern.match(line))
    total_lines = sum(1 for line in all_lines if line.strip())

    return total_lines > 0 and import_lines / total_lines > 0.7


def _is_comment_only(block: ConflictBlock, file_ext: str) -> bool:
    """Check if conflict is only in comments."""
    comment_patterns = {
        ".py": re.compile(r"^\s*(#|'''|\"\"\")"),
        ".js": re.compile(r"^\s*(//|/\*|\*)"),
        ".ts": re.compile(r"^\s*(//|/\*|\*)"),
        ".java": re.compile(r"^\s*(//|/\*|\*)"),
        ".go": re.compile(r"^\s*(//|/\*)"),
        ".rs": re.compile(r"^\s*(//|/\*|\*)"),
        ".rb": re.compile(r"^\s*#"),
    }

    pattern = comment_patterns.get(file_ext)
    if not pattern:
        return False

    all_lines = block.ours + block.theirs
    non_empty = [line for line in all_lines if line.strip()]
    if not non_empty:
        return True

    comment_lines = sum(1 for line in non_empty if pattern.match(line))
    return comment_lines == len(non_empty)


def _is_both_added(block: ConflictBlock) -> bool:
    """Check if both sides added different content (no base)."""
    if block.is_three_way and block.base is not None:
        return len(block.base) == 0 or all(not line.strip() for line in block.base)
    # In 2-way, we can't distinguish - assume both modified
    return False


def _is_config_merge(block: ConflictBlock, file_ext: str, filename: str) -> bool:
    """Check if this is a config file that can be key-merged."""
    if file_ext in CONFIG_FILES or filename in PACKAGE_FILES:
        return True
    return False


def _is_package_deps(block: ConflictBlock, filename: str) -> bool:
    """Check if conflict is in package dependencies."""
    if filename not in PACKAGE_FILES:
        return False

    # Look for dependency-like patterns
    dep_patterns = [
        re.compile(r'^\s*"[^"]+"\s*:\s*"[\^~>=<\d]'),  # package.json
        re.compile(r"^\s*\w[\w-]+="),  # requirements.txt
        re.compile(r"^\s*\w[\w-]+\s*=\s*"),  # Cargo.toml / pyproject.toml
    ]

    all_lines = block.ours + block.theirs
    for line in all_lines:
        for pattern in dep_patterns:
            if pattern.match(line.strip()):
                return True

    return False


def classify_conflict(
    block: ConflictBlock,
    file_path: str,
) -> ConflictClassification:
    """Classify a conflict block to determine its type and resolution strategy.

    Args:
        block: The conflict block to classify.
        file_path: Path to the file (for extension-based heuristics).

    Returns:
        ConflictClassification with type, confidence, and strategy.
    """
    filename = os.path.basename(file_path)
    file_ext = os.path.splitext(file_path)[1].lower()

    # 1. Whitespace only
    if _is_whitespace_only(block):
        return ConflictClassification(
            conflict_type=ConflictType.WHITESPACE_ONLY,
            confidence=0.95,
            auto_resolvable=True,
            description="Only whitespace differences",
            suggested_strategy="ours",
        )

    # 2. Comment only
    if _is_comment_only(block, file_ext):
        return ConflictClassification(
            conflict_type=ConflictType.COMMENT_ONLY,
            confidence=0.85,
            auto_resolvable=True,
            description="Only comment changes",
            suggested_strategy="both",
        )

    # 3. Import order
    if _is_import_conflict(block, file_ext):
        return ConflictClassification(
            conflict_type=ConflictType.IMPORT_ORDER,
            confidence=0.90,
            auto_resolvable=True,
            description="Import statement ordering conflict",
            suggested_strategy="merge",
        )

    # 4. Package dependencies
    if _is_package_deps(block, filename):
        return ConflictClassification(
            conflict_type=ConflictType.PACKAGE_DEPS,
            confidence=0.85,
            auto_resolvable=True,
            description="Package dependency conflict",
            suggested_strategy="merge",
        )

    # 5. Config merge
    if _is_config_merge(block, file_ext, filename):
        return ConflictClassification(
            conflict_type=ConflictType.CONFIG_MERGE,
            confidence=0.70,
            auto_resolvable=True,
            description="Configuration file merge",
            suggested_strategy="merge",
        )

    # 6. Both added different content
    if _is_both_added(block):
        return ConflictClassification(
            conflict_type=ConflictType.BOTH_ADDED_DIFFERENT,
            confidence=0.75,
            auto_resolvable=False,
            description="Both branches added different content",
            suggested_strategy="both",
        )

    # 7. Formatting differences
    ours_stripped = [l.strip() for l in block.ours if l.strip()]
    theirs_stripped = [l.strip() for l in block.theirs if l.strip()]
    if ours_stripped == theirs_stripped:
        return ConflictClassification(
            conflict_type=ConflictType.FORMATTING,
            confidence=0.90,
            auto_resolvable=True,
            description="Only formatting/indentation differences",
            suggested_strategy="ours",
        )

    # 8. Default: genuine semantic conflict
    return ConflictClassification(
        conflict_type=ConflictType.GENUINE_SEMANTIC,
        confidence=0.60,
        auto_resolvable=False,
        description="Semantic conflict requiring manual review or AI assistance",
        suggested_strategy="ai",
    )
