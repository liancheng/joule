from abc import ABC, abstractmethod

import joule.syntax.trees as T
from joule.analysis.scopes import analyze_source
from joule.maybe import maybe, optional

__all__ = ["DocumentStore"]


class DocumentStore(ABC):
    @abstractmethod
    def source(self, uri: str) -> str | None: ...

    def document(self, uri: str) -> T.Document | None:
        return optional(
            doc
            for src in maybe(self.source(uri))
            for doc in maybe(analyze_source(uri, src))
        )
