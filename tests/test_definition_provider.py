import lsprotocol.types as L

from joule.analysis.imports import ImportGraph
from joule.features import DefinitionProvider
from joule.maybe import maybe
from joule.syntax import trees as T
from tests import FakeWorkspaceTestCase
from tests.dsl import FakeDocument


class TestDefinitionProvider(FakeWorkspaceTestCase):
    def assertVarDefined(
        self,
        graph: ImportGraph,
        doc: FakeDocument,
        var: T.VarId,
        *points: T.Point,
    ):
        __tracebackhide__ = True

        provider = DefinitionProvider(self.store, graph)

        for point in points:
            obtained = provider.serve(doc.document, point.to_position())
            expected = [var.span.to_location(doc.uri)]
            self.assertCountEqual(obtained, expected)

    def assertImporteeDefined(
        self,
        graph: ImportGraph,
        doc: FakeDocument,
        importee: FakeDocument,
        *points: T.Point,
    ):
        __tracebackhide__ = True
        provider = DefinitionProvider(self.store, graph)

        for point in points:
            obtained = provider.serve(doc.document, point.to_position())
            expected = [importee.document.span.to_location(importee.uri)]
            self.assertCountEqual(obtained, expected)

    def assertFieldDefined(
        self,
        graph: ImportGraph,
        doc: FakeDocument,
        fields: T.FieldId | list[T.FieldId],
        *points: T.Point,
    ):
        __tracebackhide__ = True

        fields = [fields] if isinstance(fields, T.FieldId) else fields
        provider = DefinitionProvider(self.store, graph)

        for point in points:
            obtained = provider.serve(doc.document, point.to_position())
            expected = [
                L.Location(uri, f.span.to_range())
                for f in fields
                for doc in maybe(f.ancestor(T.Document))
                for uri in maybe(doc.uri)
            ]
            self.assertCountEqual(obtained, expected)

    def test_local(self):
        graph = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local x = 1, y = x + 1; x + y
                >         ^1     ^2  ^3     ^4  ^5
                """,
            )
        )

        x = t.var_id_at(1)
        y = t.var_id_at(2)

        self.assertVarDefined(graph, t, x, t.at(3).end, t.at(4).end)
        self.assertVarDefined(graph, t, y, t.at(5).end)

    def test_field(self):
        graph = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj = { f: 1 }; obj.f
                >                 ^1          ^2
                """,
            )
        )

        f = t.field_id_at(1)
        self.assertFieldDefined(graph, t, f, t.at(2).end)

    def test_nested_field(self):
        graph = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj = { f1: { f2: 1 } }; obj.f1.f2
                >                       ^^1               ^^2
                """,
            )
        )

        f2 = t.field_id_at(1)
        self.assertFieldDefined(graph, t, f2, t.at(2).end)

    def test_field_in_nested_local(self):
        graph = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local obj1 = local obj2 = { f: 1 }; obj2; obj1.f
                >                               ^1                 ^2
                """,
            )
        )

        f = t.field_id_at(1)
        self.assertFieldDefined(graph, t, f, t.at(2).end)

    def test_returned_field(self):
        graph = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local fn(p) = { f: p }; fn(1).f
                >                   ^1            ^2
                """,
            )
        )

        f = t.field_id_at(1)
        self.assertFieldDefined(graph, t, f, t.at(2).end)

    def test_field_multi_defs(self):
        graph = self.index_workspace(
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

        self.assertFieldDefined(graph, t, [f1, f2], t.at(3).end)

    def test_import(self):
        graph = self.index_workspace(
            t1 := self.fake_document(
                "f1.jsonnet",
                """\
                :   import "f2.jsonnet"
                >   ^1     ^2
                """,
            ),
            t2 := self.fake_document("f2.jsonnet", "1"),
        )

        self.assertImporteeDefined(graph, t1, t2, t1.at(1).end)
        self.assertImporteeDefined(graph, t1, t2, t1.at(2).end)

    def test_self(self):
        graph = self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   { f1: 1, f2: self.f1 }
                >     ^^1             ^2
                """,
            )
        )

        f1 = t.field_id_at(1)
        self.assertFieldDefined(graph, t, f1, t.at(2).end)

    def test_imported_fields(self):
        graph = self.index_workspace(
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
        self.assertFieldDefined(graph, t1, f, t1.at(1).end)
