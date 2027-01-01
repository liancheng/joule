import asyncio as A
from contextlib import nullcontext
from typing import override

from lsprotocol.types import WorkDoneProgressBegin as Begin
from lsprotocol.types import WorkDoneProgressEnd as End
from lsprotocol.types import WorkDoneProgressReport as Report

from joule.server._progress import ProgressReporter, indexing_progress
from tests import TreeTestCase

type ProgressMessage = Begin | Report | End


class BuildError(Exception): ...


class FakeProgressReporter(ProgressReporter):
    tokens: set[str]
    messages: list[ProgressMessage]

    def __init__(self):
        self.tokens = set()
        self.messages = []

    @override
    async def create_async(self, token: str) -> None:
        self.tokens.add(token)

    @override
    def begin(self, token: str, value: Begin) -> None:
        self._record(token, value)

    @override
    def report(self, token: str, value: Report) -> None:
        self._record(token, value)

    @override
    def end(self, token: str, value: End) -> None:
        self._record(token, value)

    def _record(self, token: str, message: ProgressMessage) -> None:
        assert token in self.tokens, f"Token not created: {token}"
        self.messages.append(message)

    @property
    def percentages(self) -> list[int | None]:
        """The reported percentages.

        Fails unless the messages are one begin, any number of reports, and one end.
        """
        match self.messages:
            case [Begin(), *others, End()]:
                reports = [r for r in others if isinstance(r, Report)]
                assert len(reports) == len(others), f"Malformed: {self.messages}"
                return [report.percentage for report in reports]
            case _:
                raise AssertionError(f"Malformed: {self.messages}")


class TestIndexingProgress(TreeTestCase):
    def percentages(
        self,
        *calls: tuple[int, int],
        fail: bool = False,
    ) -> list[int | None]:
        """Runs a fake build that reports `calls` as `(done, total)` pairs.

        Returns the percentages that the client gets.
        """
        reporter = FakeProgressReporter()

        async def build():
            async with indexing_progress(reporter, "token", "title") as on_progress:
                for done, total in calls:
                    on_progress(done, total)

                if fail:
                    raise BuildError

        with self.assertRaises(BuildError) if fail else nullcontext():
            A.run(build())

        return reporter.percentages

    def test_reports_percentages(self):
        self.assertEqual(self.percentages((0, 2), (1, 2), (2, 2)), [0, 50, 100])

    def test_skips_unchanged_percentages(self):
        calls = [(done, 1000) for done in range(1001)]
        self.assertEqual(self.percentages(*calls), list(range(101)))

    def test_no_sources(self):
        self.assertEqual(self.percentages((0, 0)), [100])

    def test_failure_before_discovery(self):
        self.assertEqual(self.percentages(fail=True), [])

    def test_failure_after_discovery(self):
        self.assertEqual(self.percentages((0, 2), fail=True), [0])
