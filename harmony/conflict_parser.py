"""Parse files with conflict markers: extract ours, base, theirs for each conflict block."""

import os
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ConflictBlock:
    """A single merge conflict block within a file."""
    start_line: int
    end_line: int = 0
    ours: list[str] = field(default_factory=list)
    base: Optional[list[str]] = None  # Only present in 3-way conflicts
    theirs: list[str] = field(default_factory=list)
    ours_label: str = ""
    theirs_label: str = ""
    base_label: str = ""
    is_three_way: bool = False

    @property
    def ours_text(self) -> str:
        return "\n".join(self.ours)

    @property
    def theirs_text(self) -> str:
        return "\n".join(self.theirs)

    @property
    def base_text(self) -> Optional[str]:
        if self.base is not None:
            return "\n".join(self.base)
        return None

    def line_count(self) -> int:
        return self.end_line - self.start_line + 1


@dataclass
class ConflictFile:
    """A file containing merge conflicts."""
    path: str
    conflicts: list[ConflictBlock] = field(default_factory=list)
    clean_lines: list[str] = field(default_factory=list)  # Lines without conflict content
    original_content: str = ""
    total_lines: int = 0

    @property
    def conflict_count(self) -> int:
        return len(self.conflicts)

    @property
    def has_conflicts(self) -> bool:
        return len(self.conflicts) > 0

    def resolve(self, resolutions: dict[int, list[str]]) -> str:
        """Apply resolutions to produce clean file content.

        Args:
            resolutions: Dict mapping conflict index (0-based) to
                         resolved lines for that conflict.

        Returns:
            The resolved file content as a string.
        """
        lines = self.original_content.split("\n")
        result = []
        skip_until = -1
        conflict_idx = 0

        for i, line in enumerate(lines, 1):
            if i <= skip_until:
                continue

            if conflict_idx < len(self.conflicts):
                conflict = self.conflicts[conflict_idx]
                if i == conflict.start_line:
                    # Insert resolution
                    if conflict_idx in resolutions:
                        result.extend(resolutions[conflict_idx])
                    else:
                        # Default: take ours
                        result.extend(conflict.ours)
                    skip_until = conflict.end_line
                    conflict_idx += 1
                    continue

            result.append(line)

        return "\n".join(result)


# Conflict marker patterns
MARKER_OURS = re.compile(r'^<{7}\s*(.*)')
MARKER_BASE = re.compile(r'^\|{7}\s*(.*)')
MARKER_SEPARATOR = re.compile(r'^={7}\s*$')
MARKER_THEIRS = re.compile(r'^>{7}\s*(.*)')


def parse_conflict_file(path: str) -> ConflictFile:
    """Parse a file for merge conflict markers.

    Supports both 2-way and 3-way merge conflicts:

    2-way:
        <<<<<<< ours
        our changes
        =======
        their changes
        >>>>>>> theirs

    3-way:
        <<<<<<< ours
        our changes
        ||||||| base
        original content
        =======
        their changes
        >>>>>>> theirs

    Args:
        path: Path to the file to parse.

    Returns:
        ConflictFile with parsed conflict blocks.
    """
    with open(path, "r", errors="replace") as f:
        content = f.read()

    lines = content.split("\n")
    result = ConflictFile(
        path=path,
        original_content=content,
        total_lines=len(lines),
    )

    i = 0
    while i < len(lines):
        line = lines[i]

        match_ours = MARKER_OURS.match(line)
        if match_ours:
            conflict = ConflictBlock(start_line=i + 1)
            conflict.ours_label = match_ours.group(1).strip()

            section = "ours"
            i += 1

            while i < len(lines):
                line = lines[i]

                # Check for base marker (3-way)
                match_base = MARKER_BASE.match(line)
                if match_base:
                    conflict.is_three_way = True
                    conflict.base = []
                    conflict.base_label = match_base.group(1).strip()
                    section = "base"
                    i += 1
                    continue

                # Check for separator
                if MARKER_SEPARATOR.match(line):
                    section = "theirs"
                    i += 1
                    continue

                # Check for end marker
                match_theirs = MARKER_THEIRS.match(line)
                if match_theirs:
                    conflict.theirs_label = match_theirs.group(1).strip()
                    conflict.end_line = i + 1
                    result.conflicts.append(conflict)
                    break

                # Accumulate lines
                if section == "ours":
                    conflict.ours.append(line)
                elif section == "base":
                    conflict.base.append(line)
                elif section == "theirs":
                    conflict.theirs.append(line)

                i += 1
        i += 1

    return result


def parse_conflict_string(content: str, path: str = "<string>") -> ConflictFile:
    """Parse a string containing conflict markers.

    Convenience method for testing or inline usage.
    """
    import tempfile

    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        f.write(content)
        f.flush()
        tmp_path = f.name

    try:
        result = parse_conflict_file(tmp_path)
        result.path = path
        return result
    finally:
        os.unlink(tmp_path)


def find_conflict_files(directory: str = ".") -> list[str]:
    """Find all files with merge conflict markers in a directory.

    Returns list of file paths.
    """
    conflict_files = []

    for root, dirs, files in os.walk(directory):
        # Skip common non-source dirs
        dirs[:] = [
            d for d in dirs
            if d not in (".git", "node_modules", "__pycache__", ".venv", "venv")
        ]

        for filename in files:
            filepath = os.path.join(root, filename)
            try:
                with open(filepath, "r", errors="replace") as f:
                    # Read first 1MB only
                    sample = f.read(1024 * 1024)
                    if "<<<<<<< " in sample and "=======" in sample and ">>>>>>> " in sample:
                        conflict_files.append(filepath)
            except (IOError, OSError):
                continue

    return conflict_files
