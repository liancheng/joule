from typing import Protocol

import lsprotocol.types as L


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
