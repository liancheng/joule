import asyncio as A
from concurrent.futures import Future
from pathlib import Path
from typing import Any
from unittest import mock

import lsprotocol.types as L

from joule.analysis.imports import ImportIndex, OnProgress
from joule.config import Config, SourcesConfig
from joule.server import FolderService
from joule.server._progress import NoopProgressReporter, ProgressReporter
from tests import FakeWorkspaceTestCase


class TestFolderService(FakeWorkspaceTestCase):
    def folder_service(self, folder: str | Path) -> FolderService:
        uri = self.root.joinpath(folder).as_uri()
        workspace_folder = L.WorkspaceFolder(uri, "workspace")
        return FolderService(
            workspace_folder,
            Config(sources=self.sources_config),
            NoopProgressReporter(),
        )

    def send(self, service: FolderService, type: L.FileChangeType, path: str):
        service.on_file_event(L.FileEvent(self.root.joinpath(path).as_uri(), type))

    def test_queued_events(self):
        self.provision(
            f1 := self.file("f1.jsonnet", 'import "f2.libsonnet"'),
            self.file("f2.libsonnet", "{}"),
        )

        service = self.folder_service(".")

        self.provision(f3 := self.file("f3.libsonnet", 'import "f1.jsonnet"'))
        self.send(service, L.FileChangeType.Created, "f3.libsonnet")
        self.delete("f2.libsonnet")
        self.send(service, L.FileChangeType.Deleted, "f2.libsonnet")

        # The build also sees the changes. Then the service applies the queued events
        # again.
        self.assertFalse(service.ready)
        A.run(service.start(parallel=False))

        index = self.assertIsDefined(service.index)
        self.assertImports(index, importer=f3, importees=[f1])
        self.assertImports(index, importer=f1, importees=[])
        self.assertImportIndexInSync(index)

    def test_symlinked_root_event_through_symlink(self):
        self.provision(
            f1 := self.file("real/f1.jsonnet", "{}"),
            f2 := self.file("real/f2.libsonnet"),
            self.symlink("link", "real"),
        )

        service = self.folder_service("link")
        A.run(service.start(parallel=False))

        self.provision(self.file("real/f1.jsonnet", 'import "f2.libsonnet"'))
        self.send(service, L.FileChangeType.Changed, "link/f1.jsonnet")

        index = self.assertIsDefined(service.index)
        self.assertImports(index, importer=f1, importees=[f2])

        with self.workspace_root("real"):
            self.assertImportIndexInSync(index)

    def test_symlinked_root_event_through_real_path(self):
        self.provision(
            f1 := self.file("real/f1.jsonnet", "{}"),
            f2 := self.file("real/f2.libsonnet"),
            self.symlink("link", "real"),
        )

        service = self.folder_service("link")
        A.run(service.start(parallel=False))

        self.provision(self.file("real/f1.jsonnet", 'import "f2.libsonnet"'))
        self.send(service, L.FileChangeType.Changed, "real/f1.jsonnet")

        index = self.assertIsDefined(service.index)
        self.assertImports(index, importer=f1, importees=[f2])

        with self.workspace_root("real"):
            self.assertImportIndexInSync(index)


class FakeProgressReporter(ProgressReporter):
    # Each call is (method, token, value). The value of `create_async` is `None`.
    calls: list[tuple[str, str, object]]

    def __init__(self):
        self.calls = []

    async def create_async(self, token: str) -> Future:
        self.calls.append(("create", token, None))
        return Future()

    def begin(self, token: str, value: L.WorkDoneProgressBegin) -> None:
        self.calls.append(("begin", token, value))

    def report(self, token: str, value: L.WorkDoneProgressReport) -> None:
        self.calls.append(("report", token, value))

    def end(self, token: str, value: L.WorkDoneProgressEnd) -> None:
        self.calls.append(("end", token, value))

    def kinds(self, token: str) -> list[str]:
        return [kind for kind, t, _ in self.calls if t == token]

    def values(self, token: str, kind: str) -> list[Any]:
        return [value for k, t, value in self.calls if t == token and k == kind]


def fail_after_discovery(
    root: Path,
    config: SourcesConfig,
    *,
    on_progress: OnProgress,
) -> ImportIndex:
    del root, config
    on_progress(0, 1)
    raise RuntimeError("The build failed.")


def fail_before_discovery(
    root: Path,
    config: SourcesConfig,
    *,
    on_progress: OnProgress,
) -> ImportIndex:
    del root, config, on_progress
    raise RuntimeError("The build failed.")


class TestFolderServiceProgress(FakeWorkspaceTestCase):
    def progress_service(self, reporter: FakeProgressReporter) -> FolderService:
        folder = L.WorkspaceFolder(self.root.as_uri(), "workspace")
        return FolderService(folder, Config(sources=self.sources_config), reporter)

    @property
    def token(self) -> str:
        return f"joule/import-index/{self.root.as_uri()}"

    def test_reports_each_percentage_once(self):
        self.provision(*(self.file(f"f{i}.jsonnet") for i in range(1, 5)))

        reporter = FakeProgressReporter()
        A.run(self.progress_service(reporter).start())

        self.assertEqual(
            reporter.kinds(self.token),
            ["create", "begin", *["report"] * 5, "end"],
        )

        [begin] = reporter.values(self.token, "begin")
        self.assertEqual(begin.title, "Indexing workspace")
        self.assertEqual(begin.message, "Discovering sources")
        self.assertEqual(begin.percentage, 0)

        self.assertEqual(
            [(r.percentage, r.message) for r in reporter.values(self.token, "report")],
            [
                (0, "0/4 files"),
                (25, "1/4 files"),
                (50, "2/4 files"),
                (75, "3/4 files"),
                (100, "4/4 files"),
            ],
        )

    def test_sends_at_most_101_reports(self):
        self.provision(*(self.file(f"f{i}.jsonnet") for i in range(200)))

        reporter = FakeProgressReporter()
        A.run(self.progress_service(reporter).start())

        percentages = [r.percentage for r in reporter.values(self.token, "report")]
        self.assertEqual(percentages, list(range(101)))
        self.assertEqual(reporter.kinds(self.token)[-1], "end")

    def test_no_sources(self):
        reporter = FakeProgressReporter()
        A.run(self.progress_service(reporter).start())

        self.assertEqual(
            reporter.kinds(self.token),
            ["create", "begin", "report", "end"],
        )

        [report] = reporter.values(self.token, "report")
        self.assertEqual(report.percentage, 100)
        self.assertEqual(report.message, "0/0 files")

    def test_build_raises_after_discovery(self):
        reporter = FakeProgressReporter()
        service = self.progress_service(reporter)

        with (
            mock.patch.object(
                ImportIndex,
                "build_in_parallel",
                new=fail_after_discovery,
            ),
            self.assertRaises(RuntimeError),
        ):
            A.run(service.start())

        self.assertEqual(
            reporter.kinds(self.token),
            ["create", "begin", "report", "end"],
        )

    def test_build_raises_before_discovery(self):
        reporter = FakeProgressReporter()
        service = self.progress_service(reporter)

        with (
            mock.patch.object(
                ImportIndex,
                "build_in_parallel",
                new=fail_before_discovery,
            ),
            self.assertRaises(RuntimeError),
        ):
            A.run(service.start())

        self.assertEqual(reporter.kinds(self.token), ["create", "begin", "end"])
