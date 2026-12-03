from collections.abc import Iterable
from itertools import chain
from pathlib import Path

import lsprotocol.types as L

from joule.analysis.documents import DocumentStore
from joule.analysis.imports import ImportGraph
from joule.maybe import maybe, optional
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
            for location in self._find_definition(node)
        ]

    def _find_definition(self, node: T.Tree) -> Iterable[L.Location]:
        match node:
            case T.FieldRef():
                return self._find_field_definition(node)
            case T.Import() if node.kind == T.ImportKind.Default:
                return self._find_import_definition(node)
            case T.Importee():
                return (
                    location
                    for parent in maybe(node.parent)
                    for location in self._find_definition(parent)
                )
            case T.VarRef():
                return self._find_var_definition(node)
            case _:
                return ()

    def _find_var_definition(self, node: T.VarRef) -> Iterable[L.Location]:
        return (
            var.span.to_location(uri)
            for var in maybe(node.var)
            for document in maybe(var.ancestor(T.Document))
            for uri in maybe(document.uri)
        )

    def _find_import_definition(self, node: T.Import) -> Iterable[L.Location]:
        return (
            importee_doc.span.to_location(importee_uri)
            for importee_doc in maybe(self._find_importee_document(node))
            for importee_uri in maybe(importee_doc.uri)
        )

    def _find_importee_document(self, node: T.Import) -> T.Document | None:
        return optional(
            importee_doc
            for importer_doc in maybe(node.ancestor(T.Document))
            for importer_uri in maybe(importer_doc.uri)
            for importee_path in maybe(
                self.graph.resolver().resolve(
                    importer=Path.from_uri(importer_uri),
                    importee=node.importee.value,
                )
            )
            for importee_doc in maybe(self.store.document(importee_path.as_uri()))
        )

    def _find_field_definition(self, node: T.FieldRef) -> Iterable[L.Location]:
        return (
            binding.id.span.to_location(uri)
            for parent in maybe(node.parent)
            for scope in self._find_field_scopes(parent.to(T.FieldAccess).target)
            for binding in maybe(scope.get(node.name))
            for document in maybe(binding.id.ancestor(T.Document))
            for uri in maybe(document.uri)
        )

    def _find_field_scopes(self, node: T.Tree) -> Iterable[T.FieldScope]:
        match node:
            case T.AssertedExpr() | T.Document() | T.Fn() | T.Paren() | T.Local():
                return self._find_field_scopes(node.body)

            case T.Call():
                return self._find_field_scopes(node.fn)

            case T.FieldAccess():
                return (
                    scope
                    for parent_scope in self._find_field_scopes(node.target)
                    for binding in maybe(parent_scope.get(node.field.name))
                    for scope in self._find_field_scopes(binding.target)
                )

            case T.FieldRef():
                return (
                    scope
                    for field_access in maybe(node.ancestor(T.FieldAccess))
                    for parent_scope in self._find_field_scopes(field_access.target)
                    for binding in maybe(parent_scope.get(node.name))
                    for scope in self._find_field_scopes(binding.target)
                )

            case T.If():
                return (
                    scope
                    for expr in chain([node.consequence], maybe(node.alternative))
                    for scope in self._find_field_scopes(expr)
                )

            case T.Import() if node.kind == T.ImportKind.Default:
                return (
                    scope
                    for importee_doc in maybe(self._find_importee_document(node))
                    for scope in self._find_field_scopes(importee_doc)
                )

            case T.Object():
                return maybe(node.field_scope)

            case T.Self():
                return (
                    scope
                    for obj in maybe(node.ancestor(T.Object))
                    for scope in maybe(obj.field_scope)
                )

            case T.VarRef():
                return (
                    scope
                    for var in maybe(node.var)
                    for binding in maybe(var.binding)
                    for scope in self._find_field_scopes(binding.target)
                )

            case _:
                return ()
