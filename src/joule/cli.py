import time
from pathlib import Path
from textwrap import dedent
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from typer import Typer

from joule.analysis.imports import ImportIndex
from joule.config import SourcesConfig
from joule.server import server

app = Typer(
    no_args_is_help=True,
    rich_markup_mode="markdown",
)

DEFAULT_EXTENSIONS = ["jsonnet", "libsonnet", "jsonnet.TEMPLATE"]


def benchmark_progress() -> Progress:
    return Progress(
        SpinnerColumn(finished_text="[green]✓[/]"),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        # Keeps stdout for the results.
        console=Console(stderr=True),
        transient=True,
    )


@app.command()
def serve():
    server.start_io()


@app.command()
def benchmark(
    root: Annotated[
        Path,
        typer.Argument(
            help="The workspace root path.",
            exists=True,
            readable=True,
            dir_okay=True,
            file_okay=False,
        ),
    ],
    extension: Annotated[
        list[str],
        typer.Option(
            "--extension",
            "-e",
            help="File extension to include. Repeat to include several.",
        ),
    ] = DEFAULT_EXTENSIONS,
    exclude: Annotated[
        list[str] | None,
        typer.Option(
            "--exclude",
            "-x",
            help="Glob of files or folders to ignore. Repeat to ignore several.",
        ),
    ] = None,
):
    """Benchmark discovering Jsonnet files and building the import index."""
    root = root.resolve()

    config = SourcesConfig(
        jpaths=[root],
        extensions=extension,
        exclude=[] if exclude is None else exclude,
    )

    sources = 0
    start = discovered = time.perf_counter()

    with benchmark_progress() as progress:
        task = progress.add_task("Discovering sources", total=None)

        def on_progress(done: int, total: int) -> None:
            nonlocal sources, discovered

            if done == 0:
                sources = total
                discovered = time.perf_counter()
                progress.update(task, description="Collecting imports")

            progress.update(task, completed=done, total=total)

        index = ImportIndex.build_in_parallel(root, config, on_progress=on_progress)
        built = time.perf_counter()

    typer.echo(
        dedent(
            f"""\
            Discovered {sources} source(s) in {discovered - start:.3f}s
            Collected {len(index)} import edge(s) in {built - discovered:.3f}s
            Built the import index in {built - start:.3f}s
            """
        )
    )


if __name__ == "__main__":
    app()
