import errno
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import cast, override
from urllib.parse import urlparse

import lsprotocol.types as L
import ocdiff

from joule.analysis.documents import DocumentStore
from joule.analysis.imports import ImportIndex
from joule.config import SourcesConfig
from joule.features import DefinitionProvider
from joule.syntax.trees import Tree
from tests.dsl import (
    Caret,
    Dir,
    FakeDocument,
    File,
    Provisionable,
    Symlink,
)


class TreeTestCase(unittest.TestCase):
    @override
    def setUp(self):
        self.maxDiff = None

    @override
    def assertEqual(self, first, second, msg=None):
        if isinstance(first, Tree) and isinstance(second, Tree):
            if first != second:
                diff = ocdiff.console_diff(first.pretty, second.pretty)
                message = diff if msg is None else f"{msg}\n{diff}"
                raise self.failureException(message)
        else:
            super().assertEqual(first, second, msg)

    def assertIsDefined[U](self, value: U | None) -> U:
        __tracebackhide__ = True
        self.assertIsNotNone(value)
        return cast(U, value)


class FakeDocumentTestCase(TreeTestCase):
    # The URI Neovim picks for documents in unsaved buffer.
    fake_uri = "file://"

    def fake_document(self, source: str) -> FakeDocument:
        return FakeDocument(source, uri=self.fake_uri)


class FakeDocumentStore(DocumentStore):
    sandbox_root: Path

    def __init__(self, root: Path):
        self.sandbox_root = root

    def source(self, uri: str) -> str | None:
        if urlparse(uri).scheme != "file":
            return None

        path = Path.from_uri(uri)

        if not path.is_relative_to(self.sandbox_root):
            return None

        try:
            return path.read_text()
        except OSError:
            return None


class FakeWorkspace:
    store: DocumentStore
    index: ImportIndex

    def __init__(self, store: DocumentStore, index: ImportIndex):
        self.store = store
        self.index = index

    def definitions(self, caret: Caret) -> list[L.Location]:
        provider = DefinitionProvider(self.store, self.index)
        return provider.serve(caret.document, caret.point.to_position())


class FakeWorkspaceTestCase(TreeTestCase):
    sandbox_root: Path
    root: Path
    sources_config: SourcesConfig
    store: DocumentStore

    @override
    def setUp(self):
        super().setUp()

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sandbox_root = Path(tmp.name).resolve()
        self.root = self.sandbox_root
        self.sources_config = SourcesConfig()
        self.store = FakeDocumentStore(self.sandbox_root)
        self.addTypeEqualityFunc(ImportIndex, self.assertImportIndexEqual)

    def assertImportIndexEqual(
        self,
        first: ImportIndex,
        second: ImportIndex,
        msg: str | None = None,
    ):
        __tracebackhide__ = True

        if first != second:
            diff = ocdiff.console_diff(first.pretty, second.pretty)
            raise self.failureException(diff if msg is None else f"{msg}\n{diff}")

    def assertImportIndexInSync(self, index: ImportIndex):
        __tracebackhide__ = True
        self.assertEqual(index, self._build_import_index())

    def assertImports(
        self,
        index: ImportIndex,
        *,
        importer: File,
        importees: list[File],
    ):
        __tracebackhide__ = True

        self.assertSetEqual(
            index.importees_of(importer.path),
            {importee.path for importee in importees},
        )

        for importee in importees:
            self.assertIn(importer.path, index.importers_of(importee.path))
            self.assertIn(importee.path, index.importees_of(importer.path))

    def _build_import_index(self) -> ImportIndex:
        return ImportIndex.build(self.root, self.sources_config)

    def delete(self, *paths: str | Path):
        for path in paths:
            self.root.joinpath(path).unlink()

    def file(self, path: str | Path, text: str = "") -> File:
        return File(self.root.joinpath(path), text)

    def dir(self, path: str | Path) -> Dir:
        return Dir(self.root.joinpath(path))

    def symlink(self, link: str | Path, target: str | Path) -> Symlink:
        return Symlink(
            self.root.joinpath(link),
            self.root.joinpath(target),
        )

    def provision(self, *entries: Provisionable):
        for entry in entries:
            if not entry.path.is_relative_to(self.sandbox_root):
                raise ValueError(
                    f"{entry.path} is outside the test sandbox {self.sandbox_root}"
                )

            match entry:
                case Symlink() if not entry.target.exists():
                    raise FileNotFoundError(
                        errno.ENOENT,
                        "Symlink target not found",
                        entry.target.as_posix(),
                    )

                case _:
                    entry.provision()

    @contextmanager
    def update_source_config(self, **kwargs):
        before = self.sources_config
        self.sources_config = self.sources_config.model_copy(update=kwargs)

        try:
            yield
        finally:
            self.sources_config = before

    @contextmanager
    def exclude(self, *patterns: str):
        with self.update_source_config(exclude=list(patterns)):
            yield

    @contextmanager
    def jpaths(self, *entries: str):
        with self.update_source_config(jpaths=list(entries)):
            yield

    @contextmanager
    def workspace_root(self, root: Path | str):
        before = self.root
        self.root = self.root.joinpath(root)

        try:
            yield
        finally:
            self.root = before

    def fake_document(self, path: str, source: str) -> FakeDocument:
        return FakeDocument(source, self.root.joinpath(path).as_uri())

    def index_workspace(self, *entries: Provisionable) -> ImportIndex:
        self.provision(*entries)
        return self._build_import_index()

    def fake_workspace(self, *entries: Provisionable) -> FakeWorkspace:
        return FakeWorkspace(self.store, self.index_workspace(*entries))
