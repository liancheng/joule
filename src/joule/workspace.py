from pathlib import Path

from joule.analysis.imports import ImportGraph
from joule.analysis.scopes import analyze_source
from joule.syntax import trees as T


def analyze_document(uri: str, source: str | None = None) -> T.Document | None:
    try:
        text = Path.from_uri(uri).read_text() if source is None else source
    except OSError, UnicodeDecodeError:
        return None
    else:
        return analyze_source(uri, text)


class FolderIndex:
    import_graph: ImportGraph

    def __init__(self, import_graph: ImportGraph):
        self.import_graph = import_graph

    def on_file_created(self, path: Path):
        self.import_graph.on_file_created(path)

    def on_file_changed(self, path: Path):
        self.import_graph.on_file_changed(path)

    def on_file_deleted(self, path: Path):
        self.import_graph.on_file_deleted(path)
