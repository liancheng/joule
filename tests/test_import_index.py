from textwrap import dedent
from typing import override

from joule.analysis.imports import BuildObserver, ImportIndex
from tests import FakeWorkspaceTestCase


class RecordingObserver(BuildObserver):
    calls: list[tuple[str, int] | tuple[str, int, int]]

    def __init__(self):
        self.calls = []

    @override
    def on_discovery_done(self, sources: int):
        self.calls.append(("on_discovery_done", sources))

    @override
    def on_source_collected(self, done: int, total: int):
        self.calls.append(("on_source_collected", done, total))


class TestImportIndex(FakeWorkspaceTestCase):
    def test_simple_import(self):
        with self.jpaths("."):
            self.assertImports(
                index=self.index_workspace(
                    f1 := self.file(
                        "f1.jsonnet",
                        """\
                        [
                            import "f2.libsonnet",
                            import "f3.libsonnet",
                        ]
                        """,
                    ),
                    f2 := self.file("f2.libsonnet", "1"),
                    f3 := self.file("f3.libsonnet", "2"),
                ),
                importer=f1,
                importees=[f2, f3],
            )

    def test_duplicate_imports(self):
        with self.jpaths("."):
            self.assertImports(
                index=self.index_workspace(
                    f1 := self.file(
                        "f1.jsonnet",
                        """\
                        [
                            import "f2.libsonnet",
                            import "f2.libsonnet",
                        ]
                        """,
                    ),
                    f2 := self.file("f2.libsonnet", "1"),
                ),
                importer=f1,
                importees=[f2],
            )

    def test_importer_dir_over_jpaths(self):
        with self.jpaths("lib"):
            self.assertImports(
                index=self.index_workspace(
                    f1 := self.file("f1.jsonnet", "import 'f2.libsonnet'"),
                    f2 := self.file("f2.libsonnet", "1"),
                    self.file("lib/f2.libsonnet", "2"),
                ),
                importer=f1,
                importees=[f2, f2],
            )

    def test_data_importee(self):
        # Source discovery does not find `.json` files, but they are importees.
        self.assertImports(
            index=self.index_workspace(
                f1 := self.file("f.jsonnet", 'import "data.json"'),
                f2 := self.file("data.json", "{}"),
            ),
            importer=f1,
            importees=[f2],
        )

    def test_unresolved_import(self):
        self.assertImports(
            index=self.index_workspace(
                f := self.file(
                    "f.jsonnet",
                    'import "missing.libsonnet"',
                ),
            ),
            importer=f,
            importees=[],
        )

    def test_importstr_and_importbin(self):
        self.provision(
            self.file("notes.txt", "notes"),
            self.file("blob.bin", "blob"),
        )

        self.assertImports(
            index=self.index_workspace(
                f := self.file(
                    "f1.jsonnet",
                    """\
                    local text = importstr "notes.txt";
                    local blob = importbin "blob.bin";
                    [text, blob]
                    """,
                ),
            ),
            importer=f,
            importees=[],
        )

    def test_no_imports(self):
        self.assertImports(
            index=self.index_workspace(
                f := self.file("app/f1.jsonnet", "{}"),
            ),
            importer=f,
            importees=[],
        )

    def test_source_with_syntax_error(self):
        self.assertImports(
            index=self.index_workspace(
                # The syntax error affects only the 2nd array element. Thus the import
                # still parses, and the import index records it.
                f1 := self.file(
                    "f1.jsonnet",
                    """\
                    [
                        import "f2.libsonnet",
                        { broken }
                    ]
                    """,
                ),
                f2 := self.file("f2.libsonnet", "1"),
            ),
            importer=f1,
            importees=[f2],
        )

    # ---

    def test_file_changed(self):
        w = self.index_workspace(
            f1 := self.file("f1.jsonnet", 'import "f2.libsonnet"'),
            self.file("f2.libsonnet", "1"),
            f3 := self.file("f3.libsonnet", "2"),
        )

        self.provision(self.file("f1.jsonnet", 'import "f3.libsonnet"'))
        w.on_file_changed(f1.path)

        self.assertImports(w, importer=f1, importees=[f3])
        self.assertImportIndexInSync(w)

    def test_file_changed_syntax_error(self):
        w = self.index_workspace(
            f1 := self.file("f1.jsonnet", 'import "f2.libsonnet"'),
            f2 := self.file("f2.libsonnet", "1"),
        )

        self.provision(self.file("f1.jsonnet", '[import "f2.libsonnet", {]'))
        w.on_file_changed(f1.path)

        self.assertImports(w, importer=f1, importees=[f2])
        self.assertImportIndexInSync(w)

        self.provision(self.file("f1.jsonnet", "{}"))
        w.on_file_changed(f1.path)

        self.assertImports(w, importer=f1, importees=[])
        self.assertImportIndexInSync(w)

    def test_file_created_already_indexed(self):
        w = self.index_workspace(
            f1 := self.file("f1.jsonnet", 'import "f2.libsonnet"'),
            self.file("f2.libsonnet", "1"),
            f3 := self.file("f3.libsonnet", "2"),
        )

        # On macOS, editors can report a change as a creation.
        self.provision(self.file("f1.jsonnet", 'import "f3.libsonnet"'))
        w.on_file_created(f1.path)

        self.assertImports(w, importer=f1, importees=[f3])
        self.assertImportIndexInSync(w)

    def test_file_created_resolves_import(self):
        f2 = self.file(
            "f2.libsonnet",
            'import "f1.jsonnet"',
        )

        w = self.index_workspace(
            f1 := self.file(
                "f1.jsonnet",
                'import "f2.libsonnet"',
            ),
        )

        self.provision(self.file("f2.libsonnet", f2.text))
        w.on_file_created(f2.path)

        self.assertImports(w, importer=f1, importees=[f2])
        self.assertImports(w, importer=f2, importees=[f1])
        self.assertImportIndexInSync(w)

    def test_file_created_shadows_jpath(self):
        local = self.file("app/lib.libsonnet", "2")

        with self.jpaths("vendor"):
            w = self.index_workspace(
                f1 := self.file(
                    "app/f1.jsonnet",
                    'import "lib.libsonnet"',
                ),
                self.file(
                    "vendor/lib.libsonnet",
                    "1",
                ),
            )

            self.provision(self.file("app/lib.libsonnet", local.text))
            w.on_file_created(local.path)

            self.assertImports(w, importer=f1, importees=[local])
            self.assertImportIndexInSync(w)

    def test_file_created_with_same_file_name(self):
        lib_util = self.file(
            "lib/util.libsonnet",
            "1",
        )

        w = self.index_workspace(
            f1 := self.file(
                "a/f1.jsonnet",
                'import "util.libsonnet"',
            ),
            f2 := self.file(
                "b/f2.jsonnet",
                'import "../lib/util.libsonnet"',
            ),
            f3 := self.file(
                "c/f3.jsonnet",
                'import "util.jsonnet"',
            ),
        )

        self.provision(self.file("lib/util.libsonnet", lib_util.text))
        w.on_file_created(lib_util.path)

        self.assertImports(w, importer=f1, importees=[])
        self.assertImports(w, importer=f2, importees=[lib_util])
        self.assertImports(w, importer=f3, importees=[])
        self.assertImportIndexInSync(w)

    def test_file_created_not_a_source(self):
        data = self.file(
            "data.json",
            "{}",
        )

        w = self.index_workspace(
            f := self.file(
                "f1.jsonnet",
                """\
                local data = import "data.json";
                local text = importstr "notes.txt";
                [data, text]
                """,
            ),
        )

        self.provision(self.file("data.json", data.text), self.file("notes.txt"))
        w.on_file_created(data.path)
        w.on_file_created(self.root.joinpath("notes.txt"))

        # Only `import` makes edges, also for files that are not sources.
        self.assertImports(w, importer=f, importees=[data])
        self.assertImportIndexInSync(w)

    def test_file_deleted_falls_back_to_jpath(self):
        with self.jpaths("vendor"):
            w = self.index_workspace(
                f1 := self.file(
                    "app/f1.jsonnet",
                    'import "lib.libsonnet"',
                ),
                local := self.file(
                    "app/lib.libsonnet",
                    "1",
                ),
                vendored := self.file(
                    "vendor/lib.libsonnet",
                    "2",
                ),
            )

            self.delete("app/lib.libsonnet")
            w.on_file_deleted(local.path)

            self.assertImports(w, importer=f1, importees=[vendored])
            self.assertImportIndexInSync(w)

    def test_file_deleted_importee(self):
        w = self.index_workspace(
            f1 := self.file(
                "f1.jsonnet",
                'import "./f2.libsonnet"',
            ),
            f2 := self.file(
                "f2.libsonnet",
                "1",
            ),
        )

        self.delete("f2.libsonnet")
        w.on_file_deleted(f2.path)

        self.assertImports(w, importer=f1, importees=[])
        self.assertImportIndexInSync(w)

        # The unresolved import resolves again when the file comes back.
        self.provision(self.file("f2.libsonnet", f2.text))
        w.on_file_created(f2.path)

        self.assertImports(w, importer=f1, importees=[f2])
        self.assertImportIndexInSync(w)

    def test_file_deleted_importer(self):
        w = self.index_workspace(
            f1 := self.file(
                "f1.jsonnet",
                '[import "f2.libsonnet", {]',
            ),
            self.file(
                "f2.libsonnet",
                "1",
            ),
        )

        self.delete("f1.jsonnet")
        w.on_file_deleted(f1.path)

        self.assertImports(w, importer=f1, importees=[])
        self.assertImportIndexInSync(w)

    def test_pretty(self):
        with self.jpaths("."):
            w = self.index_workspace(
                self.file(
                    "lib/f2.libsonnet",
                    "1",
                ),
                self.file(
                    "f1.jsonnet",
                    """\
                    local a = import "lib/f2.libsonnet";
                    local b = import "missing.libsonnet";
                    [a, b, {]
                    """,
                ),
            )

            self.assertEqual(
                w.pretty,
                dedent(
                    """\
                    imports:
                      f1.jsonnet: lib/f2.libsonnet
                    imported by:
                      lib/f2.libsonnet: f1.jsonnet
                    raw importees:
                      f1.jsonnet: 'lib/f2.libsonnet'
                      f1.jsonnet: 'missing.libsonnet'
                    file names:
                      'f2.libsonnet': f1.jsonnet
                      'missing.libsonnet': f1.jsonnet
                    """
                ),
            )

            self.assertEqual(
                repr(w),
                f"ImportIndex(root={str(self.root)!r}, 1 edges)",
            )

    def test_build_observer(self):
        self.provision(
            self.file("f1.jsonnet", 'import "f2.libsonnet"'),
            self.file("f2.libsonnet", "1"),
            self.file("lib/f3.libsonnet", "2"),
            # Source discovery does not find `.json` files.
            self.file("data.json", "{}"),
        )

        observer = RecordingObserver()
        ImportIndex.build(self.root, self.sources_config, observer=observer)

        self.assertEqual(
            observer.calls,
            [
                ("on_discovery_done", 3),
                ("on_source_collected", 1, 3),
                ("on_source_collected", 2, 3),
                ("on_source_collected", 3, 3),
            ],
        )
