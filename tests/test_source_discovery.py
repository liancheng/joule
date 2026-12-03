from pathlib import Path

from joule.analysis.imports import ImportIndex
from joule.analysis.sources import discover_sources
from tests import FakeWorkspaceTestCase


class TestSourceDiscovery(FakeWorkspaceTestCase):
    def assertSourcesDiscovered(self, index: ImportIndex, *expected: str):
        __tracebackhide__ = True

        files = [
            path
            for path in self.root.rglob("*", recurse_symlinks=True)
            if not path.is_dir()
        ]

        obtained = {
            path.relative_to(self.root) for path in files if index.is_source(path)
        }

        discovered = {
            path.relative_to(self.root)
            for path in discover_sources(self.sources_config, self.root)
        }

        self.assertSetEqual(obtained, set(map(Path, expected)))
        self.assertSetEqual(obtained, discovered)

    def test_case_insensitive(self):
        self.assertSourcesDiscovered(
            self.index_workspace(
                self.file("F1.Jsonnet"),
                self.file("f2.JSONNET"),
                self.file("F3.jsonnet"),
            ),
            "F1.Jsonnet",
            "f2.JSONNET",
            "F3.jsonnet",
        )

    def test_extension_with_dot(self):
        self.assertSourcesDiscovered(
            self.index_workspace(self.file("f.jsonnet.TEMPLATE")),
            "f.jsonnet.TEMPLATE",
        )

    def test_data_files(self):
        self.assertSourcesDiscovered(
            self.index_workspace(
                self.file("f1.jsonnet"),
                self.file("f2.json"),
            ),
            "f1.jsonnet",
        )

    def test_nested_excluded_folders(self):
        with self.exclude("excluded/"):
            self.assertSourcesDiscovered(
                self.index_workspace(
                    self.file("f.jsonnet"),
                    self.file("excluded/f.jsonnet"),
                    self.file("d/f.jsonnet"),
                    self.file("d/excluded/f.jsonnet"),
                ),
                "f.jsonnet",
                "d/f.jsonnet",
            )

    def test_hidden_files(self):
        self.assertSourcesDiscovered(
            self.index_workspace(
                self.file("f.jsonnet"),
                self.file(".f.jsonnet"),
                self.file(".hidden"),
            ),
            "f.jsonnet",
        )

    def test_nested_hidden_folders(self):
        self.assertSourcesDiscovered(
            self.index_workspace(
                self.file("f.jsonnet"),
                self.file(".hidden/f.jsonnet"),
                self.file("d/f.jsonnet"),
                self.file("d/.hidden/f.jsonnet"),
            ),
            "f.jsonnet",
            "d/f.jsonnet",
        )

    def test_no_symlinked_files(self):
        self.assertSourcesDiscovered(
            self.index_workspace(
                self.file("d/f.jsonnet"),
                self.symlink("link.jsonnet", "d/f.jsonnet"),
            ),
            "d/f.jsonnet",
        )

    def test_no_symlinked_dirs(self):
        self.assertSourcesDiscovered(
            self.index_workspace(
                self.file("d1/f.jsonnet"),
                self.symlink("d2/d3", "d1"),
            ),
            "d1/f.jsonnet",
        )
