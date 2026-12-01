from pathlib import Path

from joule.analysis.scopes import analyze_source
from joule.syntax import trees as T


def analyze_document(uri: str, source: str | None = None) -> T.Document | None:
    try:
        text = Path.from_uri(uri).read_text() if source is None else source
    except OSError, UnicodeDecodeError:
        return None
    else:
        return analyze_source(uri, text)
