"""CLI for harmony: git merge conflict resolver."""

import os
import sys

import click
from rich.console import Console

from . import __version__
from .conflict_parser import find_conflict_files, parse_conflict_file
from .classifier import classify_conflict
from .auto_resolver import auto_resolve_file, auto_resolve_block
from .ai_resolver import resolve_with_ai_sync
from .config import load_config, get_file_override
from .ui import (
    print_conflict_summary,
    print_conflict_detail,
    print_resolution_preview,
    interactive_resolve_prompt,
    print_stats,
)

console = Console()


@click.group()
@click.version_option(version=__version__)
def cli():
    """Harmony - AI-assisted git merge conflict resolver."""
    pass


@cli.command()
@click.option("--dir", "directory", default=".", help="Directory to search for conflicts.")
def resolve(directory):
    """Interactive conflict resolution."""
    conflict_files = find_conflict_files(directory)

    if not conflict_files:
        console.print("[green]No merge conflicts found.[/green]")
        return

    console.print(f"[bold]Found {len(conflict_files)} file(s) with conflicts[/bold]\n")

    total_conflicts = 0
    total_auto = 0
    total_manual = 0
    total_skipped = 0

    for file_path in conflict_files:
        conflict_file = parse_conflict_file(file_path)
        if not conflict_file.has_conflicts:
            continue

        classifications = [
            classify_conflict(block, file_path)
            for block in conflict_file.conflicts
        ]

        print_conflict_summary(conflict_file, classifications, console)

        resolutions = {}

        for i, (block, cls) in enumerate(zip(conflict_file.conflicts, classifications)):
            total_conflicts += 1

            # Check file overrides
            override = get_file_override(file_path)
            if override:
                strategy = override["strategy"]
                console.print(
                    f"  [dim]File override: {strategy} ({override.get('reason', '')})[/dim]"
                )
                if strategy == "ours":
                    resolutions[i] = block.ours
                elif strategy == "theirs":
                    resolutions[i] = block.theirs
                total_auto += 1
                continue

            # Try auto-resolve first
            auto_result = auto_resolve_block(block, file_path)
            if auto_result is not None:
                resolutions[i] = auto_result
                console.print(
                    f"  [green]Auto-resolved conflict {i+1}: "
                    f"{cls.conflict_type.value}[/green]"
                )
                total_auto += 1
                continue

            # Interactive resolution
            choice = interactive_resolve_prompt(block, i, cls, console)

            if choice == "quit":
                console.print("\n[yellow]Aborted.[/yellow]")
                return
            elif choice == "ours":
                resolutions[i] = block.ours
                total_manual += 1
            elif choice == "theirs":
                resolutions[i] = block.theirs
                total_manual += 1
            elif choice == "both":
                resolutions[i] = block.ours + [""] + block.theirs
                total_manual += 1
            elif choice == "ai":
                console.print("[dim]Consulting AI...[/dim]")
                ai_result = resolve_with_ai_sync(block, file_path)
                if ai_result.error:
                    console.print(f"[red]AI error: {ai_result.error}[/red]")
                    console.print("[yellow]Falling back to manual. Choose o/t/b/e:[/yellow]")
                    total_skipped += 1
                    continue
                else:
                    print_resolution_preview(ai_result.resolved_lines, f"AI ({ai_result.model})", console)
                    if click.confirm("Accept AI resolution?"):
                        resolutions[i] = ai_result.resolved_lines
                        total_manual += 1
                    else:
                        total_skipped += 1
            elif choice == "edit":
                console.print("[dim]Enter resolved lines (empty line to finish):[/dim]")
                lines = []
                while True:
                    line = console.input("")
                    if line == "":
                        break
                    lines.append(line)
                if lines:
                    resolutions[i] = lines
                    total_manual += 1
                else:
                    total_skipped += 1
            elif choice in ("next", "skip"):
                total_skipped += 1
                continue

        # Apply resolutions
        if resolutions:
            resolved_content = conflict_file.resolve(resolutions)
            with open(file_path, "w") as f:
                f.write(resolved_content)
            console.print(
                f"\n[green]Wrote resolved content to {file_path}[/green]"
            )

    print_stats(total_conflicts, total_auto, total_manual, total_skipped, console)


@cli.command()
@click.option("--dir", "directory", default=".", help="Directory to search.")
def auto(directory):
    """Auto-resolve all safe/trivial conflicts."""
    conflict_files = find_conflict_files(directory)

    if not conflict_files:
        console.print("[green]No merge conflicts found.[/green]")
        return

    total_resolved = 0
    total_unresolved = 0
    files_fully_resolved = 0

    for file_path in conflict_files:
        conflict_file = parse_conflict_file(file_path)
        if not conflict_file.has_conflicts:
            continue

        result = auto_resolve_file(conflict_file)

        console.print(
            f"  {os.path.basename(file_path)}: "
            f"[green]{result['resolved_count']} resolved[/green], "
            f"[yellow]{result['unresolved_count']} remaining[/yellow]"
        )

        total_resolved += result["resolved_count"]
        total_unresolved += result["unresolved_count"]

        if result["resolved_content"] is not None:
            with open(file_path, "w") as f:
                f.write(result["resolved_content"])
            files_fully_resolved += 1
        elif result["resolutions"]:
            # Partial resolution: apply what we can
            resolved_content = conflict_file.resolve(result["resolutions"])
            with open(file_path, "w") as f:
                f.write(resolved_content)

    console.print(
        f"\n[bold]Auto-resolved {total_resolved} conflict(s) "
        f"across {files_fully_resolved} file(s).[/bold]"
    )
    if total_unresolved:
        console.print(
            f"[yellow]{total_unresolved} conflict(s) require manual resolution.[/yellow]"
        )


@cli.command()
@click.argument("file_path", type=click.Path(exists=True))
def preview(file_path):
    """Preview conflicts in a file."""
    conflict_file = parse_conflict_file(file_path)

    if not conflict_file.has_conflicts:
        console.print(f"[green]No conflicts in {file_path}[/green]")
        return

    classifications = [
        classify_conflict(block, file_path)
        for block in conflict_file.conflicts
    ]

    print_conflict_summary(conflict_file, classifications, console)

    for i, (block, cls) in enumerate(zip(conflict_file.conflicts, classifications)):
        print_conflict_detail(block, i, cls, console)
        console.print()


@cli.command()
@click.option("--dir", "directory", default=".", help="Directory to search.")
def stats(directory):
    """Show conflict statistics."""
    conflict_files = find_conflict_files(directory)

    if not conflict_files:
        console.print("[green]No merge conflicts found.[/green]")
        return

    from collections import Counter
    type_counts = Counter()
    auto_count = 0
    manual_count = 0

    for file_path in conflict_files:
        conflict_file = parse_conflict_file(file_path)
        for block in conflict_file.conflicts:
            cls = classify_conflict(block, file_path)
            type_counts[cls.conflict_type.value] += 1
            if cls.auto_resolvable:
                auto_count += 1
            else:
                manual_count += 1

    total = sum(type_counts.values())

    console.print(f"\n[bold]Conflict Statistics[/bold]")
    console.print(f"  Files: {len(conflict_files)}")
    console.print(f"  Total conflicts: {total}")
    console.print(f"  Auto-resolvable: [green]{auto_count}[/green]")
    console.print(f"  Manual required: [yellow]{manual_count}[/yellow]")
    console.print()

    from rich.table import Table
    from rich import box
    table = Table(title="By Type", box=box.SIMPLE)
    table.add_column("Type")
    table.add_column("Count", justify="right")
    table.add_column("Percentage", justify="right")

    for conflict_type, count in type_counts.most_common():
        pct = f"{count / total * 100:.0f}%"
        table.add_row(conflict_type, str(count), pct)

    console.print(table)


def main():
    """Entry point."""
    cli()


if __name__ == "__main__":
    main()
