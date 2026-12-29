import lsprotocol.types as L

from itests import NeovimTestCase
from joule.maybe import maybe
from tests.dsl import Caret, FakeDocument


class TestNeovim(NeovimTestCase):
    def definition(self, caret: Caret) -> list[L.Location]:
        return self.request(
            L.TEXT_DOCUMENT_DEFINITION,
            L.TextDocumentPositionParams(
                L.TextDocumentIdentifier(self.assertIsDefined(caret.document.uri)),
                caret.point.to_position(),
            ),
            result_type=list[L.Location],
            default=[],
        )

    def document_symbol(self, doc: FakeDocument) -> list[L.DocumentSymbol]:
        return self.request(
            L.TEXT_DOCUMENT_DOCUMENT_SYMBOL,
            L.DocumentSymbolParams(L.TextDocumentIdentifier(doc.uri)),
            result_type=list[L.DocumentSymbol],
            default=[],
        )

    def folding_range(self, doc: FakeDocument) -> list[L.FoldingRange]:
        return self.request(
            L.TEXT_DOCUMENT_FOLDING_RANGE,
            L.FoldingRangeParams(L.TextDocumentIdentifier(doc.uri)),
            result_type=list[L.FoldingRange],
            default=[],
        )

    def test_progress_report(self):
        self.index_workspace(
            self.fake_document("f1.libsonnet", "null"),
            self.fake_document("f2.libsonnet", "null"),
            self.fake_document("f3.libsonnet", "null"),
            self.fake_document("f4.libsonnet", "null"),
        )

        self.assertCountEqual(
            self.assertIsDefined(self.itest.reported_percentages()),
            [0, 25, 50, 75, 100],
        )

    def test_definition(self):
        self.index_workspace(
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
        )

        self.assertCountEqual(
            self.definition(f2.end_of(1)),
            maybe(f1.field_id_at(1).location),
        )

    def test_document_symbol(self):
        self.index_workspace(
            t := self.fake_document(
                "f.jsonnet",
                """\
                :   local v = 1; { f: { g: v } }
                >         ^1  ^2   ^3   ^4 ^5^6
                """,
            ),
        )

        sym_v = L.DocumentSymbol(
            "v",
            L.SymbolKind.Variable,
            range=t.at(1, 2).to_range(),
            selection_range=t.at(1).to_range(),
        )

        sym_g = L.DocumentSymbol(
            "g",
            L.SymbolKind.Field,
            range=t.at(4, 5).to_range(),
            selection_range=t.at(4).to_range(),
        )

        sym_f = L.DocumentSymbol(
            "f",
            L.SymbolKind.Field,
            range=t.at(3, 6).to_range(),
            selection_range=t.at(3).to_range(),
            children=(sym_g,),
        )

        self.assertCountEqual(
            self.document_symbol(t),
            [sym_v, sym_f],
        )

    def test_folding_range(self):
        self.index_workspace(
            t := self.fake_document(
                "t.jsonnet",
                """\
                :   {
                >   ^1
                :       a: [
                >          ^2
                :           true,
                :       ],
                >       ^3
                :   }
                >   ^4
                """,
            ),
        )

        self.assertCountEqual(
            self.folding_range(t),
            [
                t.at(1, 4).to_folding_range(),
                t.at(2, 3).to_folding_range(),
            ],
        )
