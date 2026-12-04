from itests import NeovimTestCase
from joule.maybe import maybe


class TestDefinition(NeovimTestCase):
    def test_cross_document_field_def(self):
        self.provision(
            f1 := self.fake_document(
                "f1.libsonnet",
                """\
                :   { f: 1 }
                >     ^1
                """,
            ),
            f2 := self.fake_document(
                "f2.jsonnet",
                """\
                :   local o = import "f1.libsonnet"; o.f
                >                                      ^1
                """,
            ),
            self.file(".git/HEAD"),
        )

        bufnr = self.edit(f2)

        self.assertCountEqual(
            self.definition(bufnr, f2, f2.at(1).end.to_position()),
            [location for location in maybe(f1.field_id_at(1).location)],
        )
