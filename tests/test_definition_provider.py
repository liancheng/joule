import lsprotocol.types as L

from joule.maybe import maybe
from joule.syntax import trees as T
from tests import FakeWorkspaceTestCase


def locations(*nodes: T.Tree) -> list[L.Location]:
    return [location for node in nodes for location in maybe(node.location)]


class TestDefinitionProvider(FakeWorkspaceTestCase):
    def test_local(self):
        w = self.fake_workspace(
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

        self.assertCountEqual(locations(x), w.definitions(x_ref1))
        self.assertCountEqual(locations(x), w.definitions(x_ref2))

        y = t.var_id_at(2)
        y_ref = t.end_of(5)

        self.assertCountEqual(locations(y), w.definitions(y_ref))

    def test_field(self):
        t = self.fake_document(
            "f.jsonnet",
            """\
            :   local obj = { f: 1 }; obj.f
            >                 ^1          ^2
            """,
        )

        f = t.field_id_at(1)
        f_ref = t.end_of(2)

        self.assertCountEqual(self.fake_workspace(t).definitions(f_ref), locations(f))

    def test_nested_field(self):
        t = self.fake_document(
            "f.jsonnet",
            """\
            :   local obj = { f1: { f2: 1 } }; obj.f1.f2
            >                       ^^1               ^^2
            """,
        )

        f2 = t.field_id_at(1)
        f2_ref = t.end_of(2)

        self.assertCountEqual(self.fake_workspace(t).definitions(f2_ref), locations(f2))

    def test_field_in_nested_local(self):
        t = self.fake_document(
            "f.jsonnet",
            """\
            :   local obj1 = local obj2 = { f: 1 }; obj2; obj1.f
            >                               ^1                 ^2
            """,
        )

        f = t.field_id_at(1)
        f_ref = t.end_of(2)

        self.assertCountEqual(
            self.fake_workspace(t).definitions(f_ref),
            locations(f),
        )

    def test_returned_field(self):
        t = self.fake_document(
            "f.jsonnet",
            """\
            :   local fn(p) = { f: p }; fn(1).f
            >                   ^1            ^2
            """,
        )

        f = t.field_id_at(1)
        f_ref = t.end_of(2)

        self.assertCountEqual(self.fake_workspace(t).definitions(f_ref), locations(f))

    def test_field_multi_defs(self):
        t = self.fake_document(
            "f.jsonnet",
            """\
            :   local obj = if true then { f: 1 } else { f: 2 }; obj.f
            >                              ^1            ^2          ^3
            """,
        )

        f1 = t.field_id_at(1)
        f2 = t.field_id_at(2)
        f_ref = t.end_of(3)

        self.assertCountEqual(
            self.fake_workspace(t).definitions(f_ref), locations(f1, f2)
        )

    def test_import(self):
        w = self.fake_workspace(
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

        self.assertListEqual(locations(f2), w.definitions(f2_import))
        self.assertCountEqual(locations(f2), w.definitions(f2_importee))

    def test_self(self):
        t = self.fake_document(
            "f.jsonnet",
            """\
            :   { f1: 1, f2: self.f1 }
            >     ^^1             ^2
            """,
        )

        f1 = t.field_id_at(1)
        f1_ref = t.end_of(2)

        self.assertCountEqual(self.fake_workspace(t).definitions(f1_ref), locations(f1))

    def test_imported_fields(self):
        t1 = self.fake_document(
            "f1.jsonnet",
            """\
            :   local f2 = import "f2.jsonnet"; f2.f
            >                                      ^1
            """,
        )

        t2 = self.fake_document(
            "f2.jsonnet",
            """\
            :   { f: 1 }
            >     ^1
            """,
        )

        f = t2.field_id_at(1)
        f_ref = t1.end_of(1)

        self.assertCountEqual(
            self.fake_workspace(t1, t2).definitions(f_ref), locations(f)
        )

    def test_field_returned_by_imported_fn(self):
        t1 = self.fake_document(
            "f1.jsonnet",
            """\
            :   local fn = import "f2.jsonnet"; fn(1).f
            >                                         ^1
            """,
        )

        t2 = self.fake_document(
            "f2.jsonnet",
            """\
            :   function(p) { f: p }
            >                 ^1
            """,
        )

        f = t2.field_id_at(1)
        f_ref = t1.end_of(1)

        self.assertCountEqual(
            self.fake_workspace(t1, t2).definitions(f_ref), locations(f)
        )
