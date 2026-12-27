"""Privacy commands — keep the owner's private data out of commits and pushes."""

import subprocess

import typer
from rich.console import Console

from .. import config
from ..privacy import added_lines, scan

app = typer.Typer(help="Keep private budget data out of the repository.", no_args_is_help=True)
console = Console()

DIFF_FLAGS = ["-U0", "--no-color", "--no-ext-diff", "--no-textconv"]


def _git(*args: str) -> str:
    """Run git and return its stdout; raises CalledProcessError on failure."""
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


@app.command("check")
def check(
    from_ref: str | None = typer.Option(
        None, "--from-ref", envvar="PRE_COMMIT_FROM_REF", help="Check commits after this ref (pre-push)"
    ),
    to_ref: str | None = typer.Option(
        None, "--to-ref", envvar="PRE_COMMIT_TO_REF", help="Check commits up to this ref (pre-push)"
    ),
    all_history: bool = typer.Option(False, "--all-history", help="Check every commit on every branch"),
):
    """Block private names, card digits, real amounts and the API token.

    Checks only added lines: the staged change by default, the commits being
    pushed when both refs are given (pre-commit passes them at the pre-push
    stage), or all history. Reports file, line and kind of match — never the
    matched text. Exits 1 on any finding.
    """
    data, warnings = config.load_private_data()
    for w in warnings:
        console.print(f"[yellow]warning:[/yellow] {w}")

    try:
        if all_history:
            diff = _git("log", "--all", "-p", "--format=commit %h", *DIFF_FLAGS)
        elif from_ref and to_ref:
            diff = _git("diff", *DIFF_FLAGS, from_ref, to_ref)
        else:
            diff = _git("diff", "--cached", *DIFF_FLAGS)
    except subprocess.CalledProcessError as e:
        console.print(f"[red]git failed: {e.stderr.strip()}[/red]")
        raise typer.Exit(1)

    findings = scan(added_lines(diff), data)
    if not findings:
        console.print("[green]✓[/green] No private data found.")
        return
    for f in findings:
        console.print(f"[red]{f}[/red]")
    console.print(
        f"\n[red]{len(findings)} finding(s).[/red] Replace real names and amounts with made-up ones"
        " (round amounts, generic payees) and stage again."
    )
    raise typer.Exit(1)
