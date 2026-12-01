from collections.abc import Iterable
from itertools import chain

import lsprotocol.types as L

from joule.analysis.documents import DocumentStore
from joule.analysis.imports import ImportGraph
from joule.maybe import maybe
from joule.syntax import trees as T


class DefinitionProvider:
    store: DocumentStore
    graph: ImportGraph

    def __init__(self, store: DocumentStore, graph: ImportGraph):
        self.store = store
        self.graph = graph

    def serve(self, doc: T.Document, pos: L.Position) -> list[L.Location]:
        return [
            location
            for node in maybe(doc.node_at(T.Point.from_lsp(pos)))
            for location in self.find_definition(node)
        ]

    def find_definition(self, node: T.Tree) -> Iterable[L.Location]:
        match node:
            case T.Id.FieldRef():
                return self.find_field_definition(node)
            case T.Id.VarRef():
                return self.find_var_definition(node)
            case _:
                return ()

    def find_var_definition(self, node: T.Id.VarRef) -> Iterable[L.Location]:
        return (
            var.span.to_location(uri)
            for var in maybe(node.var)
            for document in maybe(var.document)
            for uri in maybe(document.uri)
        )

    def find_field_definition(self, node: T.Id.FieldRef) -> Iterable[L.Location]:
        return (
            binding.id.span.to_location(uri)
            for parent in maybe(node.parent)
            for scope in self.find_field_scopes(parent.to(T.FieldAccess).target)
            for binding in maybe(scope.get(node.name))
            for document in maybe(binding.id.document)
            for uri in maybe(document.uri)
        )

    def find_field_scopes(self, node: T.Tree) -> Iterable[T.FieldScope]:
        match node:
            case T.AssertedExpr() | T.Document() | T.Fn() | T.Paren() | T.Local():
                return self.find_field_scopes(node.body)

            case T.Call():
                return self.find_field_scopes(node.fn)

            case T.FieldAccess():
                return (
                    scope
                    for parent_scope in self.find_field_scopes(node.target)
                    for binding in maybe(parent_scope.get(node.field.name))
                    for scope in self.find_field_scopes(binding.target)
                )

            case T.Id.FieldRef():
                return (
                    scope
                    for parent in maybe(node.parent)
                    if (field_access := parent.to(T.FieldAccess)) is not None
                    for parent_scope in self.find_field_scopes(field_access.target)
                    for binding in maybe(parent_scope.get(node.name))
                    for scope in self.find_field_scopes(binding.target)
                )

            case T.Id.VarRef():
                return (
                    scope
                    for var in maybe(node.var)
                    for binding in maybe(var.binding)
                    for scope in self.find_field_scopes(binding.target)
                )

            case T.If():
                return (
                    scope
                    for expr in chain([node.consequence], maybe(node.alternative))
                    for scope in self.find_field_scopes(expr)
                )

            case T.Object():
                return maybe(node.field_scope)

            case _:
                return ()
