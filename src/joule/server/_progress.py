import asyncio as A
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Protocol

import lsprotocol.types as L

from joule.analysis.imports import OnProgress


class ProgressReporter(Protocol):
    async def create_async(self, token: str) -> object:
        del token
        return None

    def begin(self, token: str, value: L.WorkDoneProgressBegin) -> None:
        del token, value

    def report(self, token: str, value: L.WorkDoneProgressReport) -> None:
        del token, value

    def end(self, token: str, value: L.WorkDoneProgressEnd) -> None:
        del token, value


class NoopReporter(ProgressReporter): ...


@asynccontextmanager
async def indexing_progress(
    reporter: ProgressReporter,
    token: str,
    title: str,
) -> AsyncGenerator[OnProgress]:
    loop = A.get_running_loop()
    last_percentage: int | None = None

    def on_progress(done: int, total: int) -> None:
        nonlocal last_percentage
        percentage = done * 100 // total if total > 0 else 100

        if percentage != last_percentage:
            last_percentage = percentage
            message = f"{done}/{total} files"
            report = L.WorkDoneProgressReport(message=message, percentage=percentage)
            loop.call_soon_threadsafe(reporter.report, token, report)

    await reporter.create_async(token)

    reporter.begin(
        token,
        L.WorkDoneProgressBegin(
            title=title,
            message="Discovering sources",
            percentage=0,
        ),
    )

    try:
        yield on_progress
    finally:
        # The thread building the index queues progress report callbacks on the event
        # loop through `call_soon_threadsafe`. But `to_thread` can complete without
        # yielding to the event loop. Yielding once with `sleep(0)` allows queued
        # callbacks to run in order.
        await A.sleep(0)
        reporter.end(token, L.WorkDoneProgressEnd())
