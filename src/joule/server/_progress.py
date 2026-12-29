import asyncio as A
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Protocol

import lsprotocol.types as L

from joule.analysis.imports import OnProgress


class ProgressReporter(Protocol):
    """Sends the work done progress messages to the LSP client.

    The `work_done_progress` attribute of a `pygls` server implements this protocol.
    Call the methods only on the event loop.
    """

    async def create_async(self, token: str) -> object: ...

    def begin(self, token: str, value: L.WorkDoneProgressBegin) -> None: ...

    def report(self, token: str, value: L.WorkDoneProgressReport) -> None: ...

    def end(self, token: str, value: L.WorkDoneProgressEnd) -> None: ...


class NoopProgressReporter(ProgressReporter):
    async def create_async(self, token: str) -> object:
        pass

    def begin(self, token: str, value: L.WorkDoneProgressBegin) -> None:
        pass

    def report(self, token: str, value: L.WorkDoneProgressReport) -> None:
        pass

    def end(self, token: str, value: L.WorkDoneProgressEnd) -> None:
        pass


@asynccontextmanager
async def folder_progress(
    reporter: ProgressReporter,
    folder: L.WorkspaceFolder,
) -> AsyncGenerator[OnProgress]:
    """Shows the progress of the load of one workspace folder.

    Yields the callback for the build. The build can call it from another thread. If
    `reporter` is `None`, the callback does nothing.
    """
    loop = A.get_running_loop()
    token = f"joule/import-index/{folder.uri}"
    last_percentage: int | None = None

    def on_progress(done: int, total: int) -> None:
        nonlocal last_percentage
        percentage = done * 100 // total if total > 0 else 100

        # The build calls this once for each source. Skip the calls that do not change
        # the percentage, so that a large workspace does not flood the client.
        if percentage != last_percentage:
            last_percentage = percentage
            value = L.WorkDoneProgressReport(
                percentage=percentage,
                message=f"{done}/{total} files",
            )
            loop.call_soon_threadsafe(reporter.report, token, value)

    await reporter.create_async(token)

    reporter.begin(
        token,
        L.WorkDoneProgressBegin(
            title=f"Indexing {folder.name}",
            message="Discovering sources",
            # Clients can ignore the percentages of the reports if this is missing.
            percentage=0,
        ),
    )

    try:
        yield on_progress
    finally:
        # If the build is very fast, its last reports can still be in the queue of the
        # loop. Let them run first, so that the end comes after the last report.
        await A.sleep(0)
        reporter.end(token, L.WorkDoneProgressEnd())
