from typing import Protocol

import lsprotocol.types as L


class ProgressReporter(Protocol):
    """Sends the work done progress messages to the LSP client.

    The `work_done_progress` attribute of a `pygls` server implements this protocol.
    Call the methods only on the event loop.
    """

    async def create_async(self, token: str) -> object: ...

    def begin(self, token: str, value: L.WorkDoneProgressBegin) -> None: ...

    def report(self, token: str, value: L.WorkDoneProgressReport) -> None: ...

    def end(self, token: str, value: L.WorkDoneProgressEnd) -> None: ...


class NoopReporter(ProgressReporter):
    async def create_async(self, token: str) -> object:
        pass

    def begin(self, token: str, value: L.WorkDoneProgressBegin) -> None:
        pass

    def report(self, token: str, value: L.WorkDoneProgressReport) -> None:
        pass

    def end(self, token: str, value: L.WorkDoneProgressEnd) -> None:
        pass
