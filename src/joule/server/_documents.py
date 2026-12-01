from pygls.workspace import Workspace

from joule.analysis.documents import DocumentStore


class WorkspaceDocumentStore(DocumentStore):
    workspace: Workspace

    def __init__(self, workspace: Workspace):
        self.workspace = workspace

    def source(self, uri: str) -> str | None:
        return self.workspace.get_text_document(uri).source
