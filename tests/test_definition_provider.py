import lsprotocol.types as L

from joule.analysis.imports import ImportIndex
from joule.features import DefinitionProvider
from joule.maybe import maybe
from joule.syntax import trees as T
from tests import FakeWorkspaceTestCase
from tests.dsl import Caret


class TestDefinitionProvider(FakeWorkspaceTestCase):
    def definitions(
        self,
        workspace: ImportIndex,
        caret: Caret,
    ) -> list[L.Location]:
        provider = DefinitionProvider(self.store, workspace)
        return provider.serve(caret.document, caret.point.to_position())

    def locations(self, *nodes: T.Tree) -> list[L.Location]:
        return [
            node.span.to_location(uri)
            for node in nodes
            for doc in maybe(node.ancestor(T.Document))
            for uri in maybe(doc.uri)
        ]

    def test_local(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local x = 1, y = x + 1; x + y
                >         ^1     ^2  ^3     ^4  ^5
                """,
            )
        )

        x = t.var_id_at(1)
        x_ref1 = t.end_of(3)
        x_ref2 = t.end_of(4)

        self.assertCountEqual(
            self.locations(x),
            self.definitions(index, x_ref1),
        )

        self.assertCountEqual(
            self.locations(x),
            self.definitions(index, x_ref2),
        )

        y = t.var_id_at(2)
        y_ref = t.end_of(5)

        self.assertCountEqual(
            self.locations(y),
            self.definitions(index, y_ref),
        )

    def test_field(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj = { f: 1 }; obj.f
                >                 ^1          ^2
                """,
            )
        )

        f = t.field_id_at(1)
        f_ref = t.end_of(2)

        self.assertCountEqual(
            self.locations(f),
            self.definitions(index, f_ref),
        )

    def test_nested_field(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj = { f1: { f2: 1 } }; obj.f1.f2
                >                       ^^1               ^^2
                """,
            )
        )

        f2 = t.field_id_at(1)
        f2_ref = t.end_of(2)

        self.assertCountEqual(
            self.locations(f2),
            self.definitions(index, f2_ref),
        )

    def test_field_in_nested_local(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj1 = local obj2 = { f: 1 }; obj2; obj1.f
                >                               ^1                 ^2
                """,
            )
        )

        f = t.field_id_at(1)
        f_ref = t.end_of(2)

        self.assertCountEqual(
            self.locations(f),
            self.definitions(index, f_ref),
        )

    def test_returned_field(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local fn(p) = { f: p }; fn(1).f
                >                   ^1            ^2
                """,
            )
        )

        f = t.field_id_at(1)
        f_ref = t.end_of(2)

        self.assertCountEqual(
            self.locations(f),
            self.definitions(index, f_ref),
        )

    def test_field_multi_defs(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj = if true then { f: 1 } else { f: 2 }; obj.f
                >                              ^1            ^2          ^3
                """,
            )
        )

        f1 = t.field_id_at(1)
        f2 = t.field_id_at(2)
        f_ref = t.end_of(3)

        self.assertCountEqual(
            self.locations(f1, f2),
            self.definitions(index, f_ref),
        )

    def test_import(self):
        index = self.index_workspace(
            t1 := self.fake_document(
                "f1.jsonnet",
                """\
                :   import "f2.jsonnet"
                >   ^1     ^2
                """,
            ),
            t2 := self.fake_document(
                "f2.jsonnet",
                "1",
            ),
        )

        f2 = t2.document
        f2_import = t1.end_of(1)
        f2_importee = t1.end_of(2)

        self.assertListEqual(
            self.locations(f2),
            self.definitions(index, f2_import),
        )

        self.assertCountEqual(
            self.locations(f2),
            self.definitions(index, f2_importee),
        )

    def test_self(self):
        index = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   { f1: 1, f2: self.f1 }
                >     ^^1             ^2
                """,
            )
        )

        f1 = t.field_id_at(1)
        f1_ref = t.end_of(2)

        self.assertCountEqual(
            self.locations(f1),
            self.definitions(index, f1_ref),
        )

    def test_imported_fields(self):
        index = self.index_workspace(
            t1 := self.fake_document(
                "f1.jsonnet",
                """\
                :   local f2 = import "f2.jsonnet"; f2.f
                >                                      ^1
                """,
            ),
            t2 := self.fake_document(
                "f2.jsonnet",
                """\
                :   { f: 1 }
                >     ^1
                """,
            ),
        )

        f = t2.field_id_at(1)
        f_ref = t1.end_of(1)

        self.assertCountEqual(
            self.locations(f),
            self.definitions(index, f_ref),
        )

    def test_field_returned_by_imported_fn(self):
        index = self.index_workspace(
            t1 := self.fake_document(
                "f1.jsonnet",
                """\
                :   local fn = import "f2.jsonnet"; fn(1).f
                >                                         ^1
                """,
            ),
            t2 := self.fake_document(
                "f2.jsonnet",
                """\
                :   function(p) { f: p }
                >                 ^1
                """,
            ),
        )

        f = t2.field_id_at(1)
        f_ref = t1.end_of(1)

        self.assertCountEqual(
            self.locations(f),
            self.definitions(index, f_ref),
        )
