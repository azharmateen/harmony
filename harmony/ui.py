"""Rich UI: side-by-side view, resolution preview, keyboard navigation."""

import os
from typing import Optional

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.columns import Columns
from rich.text import Text
from rich import box

from .conflict_parser import ConflictBlock, ConflictFile
from .classifier import classify_conflict, ConflictClassification


def print_conflict_summary(
    conflict_file: ConflictFile,
    classifications: list[ConflictClassification],
    console: Optional[Console] = None,
) -> None:
    """Print a summary of all conflicts in a file."""
    c = console or Console()

    c.print(
        Panel(
            f"File: {conflict_file.path}\n"
            f"Conflicts: {conflict_file.conflict_count}\n"
            f"Total lines: {conflict_file.total_lines}",
            title="Conflict Summary",
            border_style="yellow",
        )
    )

    table = Table(box=box.SIMPLE)
    table.add_column("#", width=3)
    table.add_column("Lines", width=12)
    table.add_column("Type", width=20)
    table.add_column("Auto?", width=5)
    table.add_column("Strategy", width=10)
    table.add_column("Confidence", width=10)

    for i, (block, cls) in enumerate(zip(conflict_file.conflicts, classifications)):
        auto = "[green]Yes[/green]" if cls.auto_resolvable else "[red]No[/red]"
        conf = f"{cls.confidence:.0%}"

        type_color = "green" if cls.auto_resolvable else "yellow"
        type_str = f"[{type_color}]{cls.conflict_type.value}[/{type_color}]"

        table.add_row(
            str(i + 1),
            f"{block.start_line}-{block.end_line}",
            type_str,
            auto,
            cls.suggested_strategy,
            conf,
        )

    c.print(table)


def print_conflict_detail(
    block: ConflictBlock,
    index: int,
    classification: ConflictClassification,
    console: Optional[Console] = None,
) -> None:
    """Print detailed view of a single conflict with side-by-side comparison."""
    c = console or Console()

    c.print(
        f"\n[bold]Conflict {index + 1}[/bold] "
        f"(lines {block.start_line}-{block.end_line}) - "
        f"[yellow]{classification.conflict_type.value}[/yellow]"
    )
    c.print(f"[dim]{classification.description}[/dim]")
    c.print(f"[dim]Suggested: {classification.suggested_strategy} "
            f"(confidence: {classification.confidence:.0%})[/dim]\n")

    # Side-by-side view
    ours_lines = block.ours if block.ours else ["(empty)"]
    theirs_lines = block.theirs if block.theirs else ["(empty)"]

    max_lines = max(len(ours_lines), len(theirs_lines))

    # Build side-by-side table
    table = Table(box=box.SIMPLE, show_header=True, padding=(0, 1))
    label_ours = block.ours_label or "OURS"
    label_theirs = block.theirs_label or "THEIRS"
    table.add_column(f"[cyan]{label_ours}[/cyan]", ratio=1)
    table.add_column(f"[magenta]{label_theirs}[/magenta]", ratio=1)

    for i in range(max_lines):
        ours_line = ours_lines[i] if i < len(ours_lines) else ""
        theirs_line = theirs_lines[i] if i < len(theirs_lines) else ""
        table.add_row(
            Text(ours_line, style="cyan"),
            Text(theirs_line, style="magenta"),
        )

    c.print(table)

    # Base if available
    if block.is_three_way and block.base:
        c.print(f"\n[dim]BASE ({block.base_label or 'common ancestor'}):[/dim]")
        for line in block.base:
            c.print(f"  [dim]{line}[/dim]")


def print_resolution_preview(
    resolved_lines: list[str],
    label: str = "Resolution",
    console: Optional[Console] = None,
) -> None:
    """Print a preview of the resolution."""
    c = console or Console()

    content = "\n".join(resolved_lines) if resolved_lines else "(empty)"
    c.print(
        Panel(
            content,
            title=f"[green]{label}[/green]",
            border_style="green",
        )
    )


def print_controls(console: Optional[Console] = None) -> None:
    """Print keyboard controls."""
    c = console or Console()
    c.print(
        "\n[bold]Controls:[/bold] "
        "[cyan](o)[/cyan]urs  "
        "[magenta](t)[/magenta]heirs  "
        "[yellow](b)[/yellow]oth  "
        "[green](a)[/green]i  "
        "(e)dit  "
        "(n)ext  "
        "(s)kip  "
        "(q)uit"
    )


def interactive_resolve_prompt(
    block: ConflictBlock,
    index: int,
    classification: ConflictClassification,
    console: Optional[Console] = None,
) -> str:
    """Show conflict and get user choice.

    Returns one of: 'ours', 'theirs', 'both', 'ai', 'edit', 'next', 'skip', 'quit'
    """
    c = console or Console()

    print_conflict_detail(block, index, classification, c)
    print_controls(c)

    while True:
        choice = c.input("\n[bold]Choice: [/bold]").strip().lower()

        choice_map = {
            "o": "ours",
            "t": "theirs",
            "b": "both",
            "a": "ai",
            "e": "edit",
            "n": "next",
            "s": "skip",
            "q": "quit",
            "ours": "ours",
            "theirs": "theirs",
            "both": "both",
            "ai": "ai",
            "edit": "edit",
            "next": "next",
            "skip": "skip",
            "quit": "quit",
        }

        if choice in choice_map:
            return choice_map[choice]

        c.print("[red]Invalid choice. Use o/t/b/a/e/n/s/q[/red]")


def print_stats(
    total: int,
    auto_resolved: int,
    manual_resolved: int,
    skipped: int,
    console: Optional[Console] = None,
) -> None:
    """Print resolution statistics."""
    c = console or Console()

    c.print(
        Panel(
            f"Total conflicts: {total}\n"
            f"Auto-resolved: [green]{auto_resolved}[/green]\n"
            f"Manual/AI resolved: [cyan]{manual_resolved}[/cyan]\n"
            f"Skipped: [yellow]{skipped}[/yellow]\n"
            f"Remaining: [red]{total - auto_resolved - manual_resolved - skipped}[/red]",
            title="Resolution Stats",
            border_style="blue",
        )
    )
