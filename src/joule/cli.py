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
    TaskID,
    TextColumn,
    TimeElapsedColumn,
)
from typer import Typer

from joule.analysis.imports import BuildObserver, ImportIndex
from joule.config import SourcesConfig
from joule.server import server

app = Typer(
    no_args_is_help=True,
    rich_markup_mode="markdown",
)

DEFAULT_EXTENSIONS = ["jsonnet", "libsonnet", "jsonnet.TEMPLATE"]


class BenchmarkProgress(BuildObserver):
    _progress: Progress
    _discovery: TaskID
    _collection: TaskID

    sources: int
    discovered: float | None

    def __init__(self, progress: Progress):
        self._progress = progress
        self.sources = 0
        self.discovered = None
        self._discovery = progress.add_task("Discovering sources", total=None)
        self._collection = progress.add_task(
            "Collecting imports", total=None, start=False, visible=False
        )

    def on_discovery_done(self, sources: int) -> None:
        self.discovered = time.perf_counter()
        self.sources = sources
        self._progress.update(self._discovery, total=sources, completed=sources)
        self._progress.update(self._collection, total=sources, visible=True)
        self._progress.start_task(self._collection)

    def on_source_collected(self, done: int, total: int) -> None:
        self._progress.update(self._collection, completed=done, total=total)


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

    with benchmark_progress() as progress:
        observer = BenchmarkProgress(progress)
        start = time.perf_counter()
        index = ImportIndex.build_in_parallel(root, config, observer=observer)
        built = time.perf_counter()

    assert observer.discovered is not None

    typer.echo(
        dedent(
            f"""\
            Discovered {observer.sources} source(s) in {observer.discovered - start:.3f}s
            Collected {len(index)} import edge(s) in {built - observer.discovered:.3f}s
            Built the import index in {built - start:.3f}s
            """
        )
    )


if __name__ == "__main__":
    app()
