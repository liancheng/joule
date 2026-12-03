from collections.abc import Iterable

import lsprotocol.types as L

from joule.maybe import maybe
from joule.syntax import trees as T


class ReferencesProvider:
    def __init__(self):
        pass

    def serve(self, doc: T.Document, pos: L.Position) -> list[L.Location]:
        return [
            location
            for node in maybe(doc.node_at(T.Point.from_lsp(pos)))
            for location in self._find_references(node)
        ]

    def _find_references(self, node: T.Tree) -> Iterable[L.Location]:
        match node:
            case T.VarId():
                return self._find_var_references(node)
            case _:
                return ()

    def _find_var_references(self, node: T.VarId) -> Iterable[L.Location]:
        return (
            ref.span.to_location(uri)
            for refs in maybe(node.references)
            for ref in refs
            for doc in maybe(node.ancestor(T.Document))
            for uri in maybe(doc.uri)
        )
