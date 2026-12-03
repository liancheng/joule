import bisect
import dataclasses as D
import functools
from abc import ABC, abstractmethod
from functools import cached_property
from itertools import accumulate, chain
from pathlib import Path
from textwrap import dedent

from rich.text import Text

from joule.analysis.scopes import analyze
from joule.syntax import trees as T
from joule.syntax.trees import Array
from tests.dsl import span_markers


class Provisionable(ABC):
    path: Path

    @abstractmethod
    def provision(self) -> None: ...


@D.dataclass
class File(Provisionable):
    path: Path
    text: str = ""

    def provision(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.text) if len(self.text) > 0 else self.path.touch()


@D.dataclass
class Dir(Provisionable):
    path: Path

    def provision(self) -> None:
        self.path.mkdir(parents=True, exist_ok=True)


@D.dataclass
class Symlink(Provisionable):
    path: Path
    target: Path

    def provision(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.target.exists():
            self.path.symlink_to(self.target, target_is_directory=self.target.is_dir())
        else:
            raise FileNotFoundError()


@D.dataclass
class Caret:
    document: T.Document
    point: T.Point


class SpanDSL(T.Span):
    def __repr__(self) -> str:
        return super().__repr__()

    @property
    def dollar(self) -> T.Dollar:
        return T.Dollar(self)

    @property
    def null(self) -> T.Null:
        return T.Null(self)

    @property
    def self_(self) -> T.Self:
        return T.Self(self)

    @property
    def super_(self) -> T.Super:
        return T.Super(self)

    @property
    def true(self) -> T.Bool:
        return T.Bool(self, True)

    @property
    def false(self) -> T.Bool:
        return T.Bool(self, False)

    def num(self, value: float) -> T.Num:
        return T.Num(self, float(value))

    def string(self, value: str) -> T.Str:
        return T.Str(self, value)

    def var(self, name: str) -> T.VarId:
        return T.VarId(self, name)

    def var_ref(self, name: str) -> T.VarRef:
        return T.VarRef(self, name)

    def field_ref(self, name: str) -> T.FieldRef:
        return T.FieldRef(self, name)

    def param_ref(self, name: str) -> T.ParamRef:
        return T.ParamRef(self, name)

    def static_key(self, name: str) -> T.StaticKey:
        return T.StaticKey(self, T.FieldId(self, name))

    def computed_key(self, expr: T.Expr) -> T.ComputedKey:
        return T.ComputedKey(self, expr)

    def array(self, *values: T.Expr) -> T.Array:
        return Array(self, list(values))


def arg(value: T.Expr, name: T.ParamRef | None = None) -> T.Arg:
    span = value.span if name is None else name.span.merge(value.span)
    return T.Arg(span, value, name)


def bind(var: T.VarId, value: T.Expr) -> T.Bind:
    return T.Bind(var.span.merge(value.span), var, value)


def field(
    key: T.FieldKey,
    value: T.Expr,
    inherited: bool = False,
    visibility: T.Visibility = T.Visibility.Default,
) -> T.Field:
    return T.Field(
        key.span.merge(value.span),
        key=key,
        value=value,
        inherited=inherited,
        visibility=visibility,
    )


def param(var: T.VarId, default: T.Expr | None = None) -> T.Param:
    span = var.span if default is None else var.span.merge(default.span)
    return T.Param(span, var, default)


class FakeDocument(Provisionable):
    uri: str
    text: str
    spans: dict[int, T.Span]

    def __init__(self, text: str, uri: str) -> None:
        self.uri = uri
        self.text, self.spans = span_markers.parse(dedent(text))

    def provision(self) -> None:
        File(self.path, self.text).provision()

    @cached_property
    def _line_offsets(self) -> list[int]:
        # Computes the character offset of the first character in each line, used for
        # conversions between 2D points and 1D offsets.
        #
        # NOTE: An LSP range is a half-open intervals `[start, end)`. All text lines but
        # the last end with a newline. Adding an EOF "\0" helps simplify computing the
        # line offsets array.
        lines = (self.text + "\0").splitlines(keepends=True)
        return list(accumulate(chain([0], map(len, lines))))

    @cached_property
    def document(self) -> T.Document:
        cst = T.parse(self.text)
        doc = T.Tree.from_cst(cst.root_node).to(T.Document)
        analyze(doc)
        doc.uri = self.uri
        return doc

    @cached_property
    def body(self) -> T.Expr:
        return self.document.body

    @cached_property
    def path(self) -> Path:
        return Path.from_uri(self.uri)

    @cached_property
    def span(self) -> SpanDSL:
        return SpanDSL.from_points(
            self._point_of(0),
            self._point_of(len(self.text)),
        )

    def _point_of(self, offset: int) -> T.Point:
        line = bisect.bisect_right(self._line_offsets, offset) - 1
        column = offset - self._line_offsets[line]
        return T.Point(line=line, column=column)

    def at(self, *marks: int) -> SpanDSL:
        merged_span = functools.reduce(
            T.Span.merge,
            (self.spans[mark] for mark in marks),
        )

        return SpanDSL(merged_span.packed_start, merged_span.packed_end)

    def end_of(self, mark: int) -> Caret:
        return Caret(self.document, self.at(mark).end)

    def start_of(self, mark: int) -> Caret:
        return Caret(self.document, self.at(mark).start)

    def node_at(self, *marks: int) -> T.Tree:
        if node := self.body.node_at(self.at(*marks)):
            return node
        else:
            raise ValueError(f"No node marked by mark(s): {', '.join(map(str, marks))}")

    def num_at(self, *marks: int) -> T.Num:
        return self.node_at(*marks).to(T.Num)

    def field_id_at(self, *marks: int) -> T.FieldId:
        return self.node_at(*marks).to(T.FieldId)

    def field_ref_at(self, *marks: int) -> T.FieldRef:
        return self.node_at(*marks).to(T.FieldRef)

    def var_id_at(self, *marks: int) -> T.VarId:
        return self.node_at(*marks).to(T.VarId)

    def var_ref_at(self, *marks: int) -> T.VarRef:
        return self.node_at(*marks).to(T.VarRef)

    def highlight(self, spans: tuple[T.Span, str] | list[tuple[T.Span, str]]) -> Text:
        """Renders the Jsonnet document with given text ranges highlighted.

        The document is rendered with its URI, a top ruler, an optional bottom ruler
        for long documents, and a line number gutter:

        ```plaintext
        file:///tmp/test.jsonnet    <-- Document URI
           0    5   10   15         <-- Top ruler
          '|''''|''''|''''|'''
        0 |local x = { f: 1 };
        1 |local y = x.f;
        2 |y + 1
        ^^
          Line number gutter
        ```

        NOTE: To be consistent with LSP, both line and column numbers are 0 based.
        """

        def offset_of(pos: T.Point) -> int:
            return self._line_offsets[pos.line] + pos.column

        if isinstance(spans, tuple):
            spans = [spans]

        styled = Text.styled
        rendered = []

        uri_line = styled(self.uri, "grey50")
        rendered.append(uri_line)

        # Renders the ranges.
        rendered_source = styled(self.text, "default")
        for span, style in spans:
            rendered_source.stylize(
                style,
                start=offset_of(span.start),
                end=offset_of(span.end),
            )

        raw_lines = self.text.splitlines()
        width = max(map(len, raw_lines))
        height = len(raw_lines)

        # The width of the line number gutter equals to the max width of the line
        # numbers plus one (for a padding space).
        line_no_width = len(str(height))
        gutter_width = line_no_width + 1

        def render_ruler(width: int, left_padding: int) -> list[Text]:
            # Assuming that the document has 10 lines with a max line width of 18, to
            # render a ruler, produces a sequence with step 5 first:
            #
            #   [0, 5, 10, 15]
            #
            every_5_chars = range(0, (width - 1) // 5 * 5 + 1, 5)

            # Prints each number with a width of 5, right aligned ("." for space):
            #
            #   ["....0", "....5", "...10", "...15"]
            #
            header_segs = [f"{i:>5}" for i in every_5_chars]

            # Joins the segments and chops off the leading spaces, producing:
            #
            #   ".0....5...10...15"
            #
            # The leading space is due to column numbers being 0 based.
            header_line = styled("".join(header_segs)[3:], "grey50")

            # Produces the guide line according to the max line width, e.g.:
            #
            #   "'|''''|''''|''''|''"
            #
            # Again, the leading "'" is due to column numbers being 0 based.
            guide_line = styled(("'|'''" * (width // 5 + 1))[: width + 1], "grey50")

            # Adds left padding for the line number gutter. For a document with 10
            # lines, the gutter width is 3:
            #
            #   "....0....5...10...15"
            #   "...'|''''|''''|''''|'''"
            #
            header_line.pad_left(left_padding)
            guide_line.pad_left(left_padding)

            return [header_line, guide_line]

        # Renders a top horizontal ruler.
        ruler_lines = render_ruler(width, gutter_width)
        rendered.extend(ruler_lines)

        # Renders source lines with line numbers.
        for i, line in enumerate(rendered_source.split()):
            line_no = styled(f"{i:>{line_no_width}} |", "grey50")
            rendered.append(line_no + line)

        # Renders a bottom horizontal ruler for long documents.
        if height > 5:
            rendered.extend(ruler_lines)

        return Text("\n").join(rendered)
