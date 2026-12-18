from collections.abc import Sequence

import lsprotocol.types as L
from lsprotocol.types import SymbolKind as K

from joule.features import DocumentSymbolProvider
from tests import FakeDocumentTestCase
from tests.dsl import FakeDocument


def symbols(doc: FakeDocument) -> Sequence[L.DocumentSymbol]:
    return DocumentSymbolProvider().serve(doc.document)


class TestDocumentSymbolProvider(FakeDocumentTestCase):
    def test_local(self):
        t = self.fake_document(
            """\
            :   local x = 0, y = 1; x + y
            >         ^1  ^2 ^3  ^4
            """
        )

        x = L.DocumentSymbol(
            "x",
            K.Variable,
            range=t.at(1, 2).to_range(),
            selection_range=t.at(1).to_range(),
        )

        y = L.DocumentSymbol(
            "y",
            K.Variable,
            range=t.at(3, 4).to_range(),
            selection_range=t.at(3).to_range(),
        )

        self.assertEqual(symbols(t), [x, y])

    def test_nested_local(self):
        t = self.fake_document(
            """\
            :   local x = 0; local y = 1; x + y
            >         ^1  ^2       ^3  ^4
            """
        )

        x = L.DocumentSymbol(
            "x",
            K.Variable,
            range=t.at(1, 2).to_range(),
            selection_range=t.at(1).to_range(),
        )

        y = L.DocumentSymbol(
            "y",
            K.Variable,
            range=t.at(3, 4).to_range(),
            selection_range=t.at(3).to_range(),
        )

        self.assertEqual(symbols(t), [x, y])

    def test_local_fn(self):
        t = self.fake_document(
            """\
            :   local func(p, q = 1) = p * 2; func(1)
            >         ^^^^1^2 ^3  ^4       ^5
            """
        )

        p = L.DocumentSymbol(
            "p",
            K.Variable,
            range=t.at(2).to_range(),
            selection_range=t.at(2).to_range(),
        )

        q = L.DocumentSymbol(
            "q",
            K.Variable,
            range=t.at(3, 4).to_range(),
            selection_range=t.at(3).to_range(),
        )

        func = L.DocumentSymbol(
            "func",
            K.Function,
            range=t.at(1, 5).to_range(),
            selection_range=t.at(1).to_range(),
            children=[p, q],
        )

        self.assertEqual(symbols(t), [func])

    def test_object_fields(self):
        t = self.fake_document(
            """\
            :   { a: { b: 1, c: 2 } }
            >     ^1   ^2 ^3 ^4 ^5^6
            """
        )

        b = L.DocumentSymbol(
            "b",
            K.Field,
            range=t.at(2, 3).to_range(),
            selection_range=t.at(2).to_range(),
        )

        c = L.DocumentSymbol(
            "c",
            K.Field,
            range=t.at(4, 5).to_range(),
            selection_range=t.at(4).to_range(),
        )

        a = L.DocumentSymbol(
            "a",
            K.Field,
            range=t.at(1, 6).to_range(),
            selection_range=t.at(1).to_range(),
            children=[b, c],
        )

        self.assertEqual(symbols(t), [a])
