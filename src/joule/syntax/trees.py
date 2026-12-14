import dataclasses as D
import functools
import typing
from collections.abc import Callable, Iterable
from enum import Enum, StrEnum
from typing import Any, ClassVar, TypeVar, override

import lsprotocol.types as L
import tree_sitter as ts
import tree_sitter_jsonnet

from joule.maybe import maybe, optional
from joule.syntax.pretty import Pretty

__all__ = [
    "Arg",
    "Array",
    "ArrayComp",
    "Assert",
    "AssertedExpr",
    "Binary",
    "BinaryOp",
    "Bind",
    "Bool",
    "Call",
    "CompSpec",
    "ComputedKey",
    "Document",
    "Dollar",
    "Error",
    "Expr",
    "Field",
    "FieldAccess",
    "FieldBinding",
    "FieldId",
    "FieldRef",
    "FieldScope",
    "Fn",
    "ForSpec",
    "If",
    "IfSpec",
    "Import",
    "ImportKind",
    "Importee",
    "Index",
    "Local",
    "Malformed",
    "MalformedError",
    "Null",
    "Num",
    "ObjComp",
    "Object",
    "Param",
    "ParamRef",
    "Paren",
    "Point",
    "PrettyTree",
    "Self",
    "Slice",
    "Span",
    "StaticKey",
    "Str",
    "Super",
    "Tree",
    "TreeType",
    "Unary",
    "UnaryOp",
    "Unknown",
    "VarBinding",
    "VarId",
    "VarRef",
    "VarScope",
    "Visibility",
    "language",
    "parse",
]


@D.dataclass(frozen=True, slots=True, order=True)
class Point:
    line: int
    column: int

    # When stored in a `Span`, a `Point` is packed into one int, `line << 32 | column`.
    #
    # NOTE:
    # - 32 bits is the width tree-sitter gives a column, so every position it fits.
    # - Packing preserves `Point` ordering as plain int ordering, so `merge` and
    #   `contains` in `Span` can compare the packed ints without building a `Point`.
    COLUMN_BITS: ClassVar[int] = 32
    COLUMN_MASK: ClassVar[int] = (1 << COLUMN_BITS) - 1

    @staticmethod
    def pack(line: int, column: int) -> int:
        return line << Point.COLUMN_BITS | column

    @staticmethod
    def unpack(packed: int) -> tuple[int, int]:
        return packed >> Point.COLUMN_BITS, packed & Point.COLUMN_MASK

    @property
    def packed(self) -> int:
        return Point.pack(self.line, self.column)

    def to_position(self) -> L.Position:
        return L.Position(self.line, self.column)

    @staticmethod
    def from_lsp(pos: L.Position) -> Point:
        return Point(pos.line, pos.character)

    def __repr__(self) -> str:
        return f"{self.line}:{self.column}"


class Span:
    __slots__ = ("packed_end", "packed_start")

    packed_start: int
    packed_end: int

    def __init__(self, packed_start: int, packed_end: int):
        self.packed_start = packed_start
        self.packed_end = packed_end

    @classmethod
    def from_points(cls, start: Point, end: Point) -> typing.Self:
        return cls(start.packed, end.packed)

    def __reduce__(self):
        # The default reduction would restore the slots through `__setattr__`.
        return type(self), (self.packed_start, self.packed_end)

    @property
    def start(self) -> Point:
        line, column = Point.unpack(self.packed_start)
        return Point(line, column)

    @property
    def end(self) -> Point:
        line, column = Point.unpack(self.packed_end)
        return Point(line, column)

    def __eq__(self, other) -> bool:
        return (
            isinstance(other, Span)
            and self.packed_start == other.packed_start
            and self.packed_end == other.packed_end
        )

    def __hash__(self) -> int:
        return hash((self.packed_start, self.packed_end))

    def __repr__(self) -> str:
        return f"{self.start!r}-{self.end!r}"

    def contains(self, other: Point | Span) -> bool:
        if isinstance(other, Point):
            return self.packed_start <= other.packed <= self.packed_end
        else:
            return (
                self.packed_start <= other.packed_start
                and other.packed_end <= self.packed_end
            )

    def merge(self, other: Span) -> Span:
        return Span(
            min(self.packed_start, other.packed_start),
            max(self.packed_end, other.packed_end),
        )

    def to_range(self) -> L.Range:
        start_line, start_column = Point.unpack(self.packed_start)
        end_line, end_column = Point.unpack(self.packed_end)
        return L.Range(
            L.Position(start_line, start_column),
            L.Position(end_line, end_column),
        )

    def to_folding_range(self) -> L.FoldingRange:
        start_line, start_column = Point.unpack(self.packed_start)
        end_line, end_column = Point.unpack(self.packed_end)
        return L.FoldingRange(start_line, end_line, start_column, end_column)

    def to_location(self, uri: str) -> L.Location:
        return L.Location(uri, self.to_range())

    @staticmethod
    def from_lsp(range: L.Range) -> Span:
        return Span(
            Point.pack(range.start.line, range.start.character),
            Point.pack(range.end.line, range.end.character),
        )


def span_of(node: ts.Node) -> Span:
    start, end = node.start_point, node.end_point
    return Span(
        Point.pack(start.row, start.column),
        Point.pack(end.row, end.column),
    )


class MalformedError(Exception):
    pass


def text_of(node: ts.Node) -> str:
    if node.text is None:
        raise MalformedError(f'Node "{node.type}" has no text.')
    else:
        return node.text.decode()


def expect_node_type(node: ts.Node, *node_types: str) -> ts.Node:
    if node.type not in node_types:
        expected = " or ".join(f'"{t}"' for t in node_types)
        raise MalformedError(f'Expected {expected}, but got "{node.type}".')
    else:
        return node


def field_of(node: ts.Node, name: str) -> ts.Node:
    if (child := node.child_by_field_name(name)) is None:
        raise MalformedError(f'Node "{node.type}" has no "{name}" field.')
    else:
        return child


def enum_of[E: StrEnum](enum: type[E], node: ts.Node) -> E:
    text = text_of(node)
    try:
        return enum(text)
    except ValueError:
        raise MalformedError(f"{text!r} is not a valid {enum.__qualname__}.") from None


TreeType = TypeVar("TreeType", bound="Tree")

FromCST = Callable[[ts.Node], "Tree"]


def skip_comments(nodes: Iterable[ts.Node]) -> Iterable[ts.Node]:
    return (node for node in nodes if node.type != "comment")


@D.dataclass(slots=True)
class Tree:
    span: Span

    parent: Tree | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    registry: ClassVar[dict[str, FromCST]] = {}

    @staticmethod
    def register(fn: FromCST, *node_types: str):
        for node_type in node_types:
            if node_type in Tree.registry:
                raise RuntimeError(f'"{node_type}" is already registered.')
            else:
                Tree.registry[node_type] = fn

    @staticmethod
    def from_source(source: str) -> Tree:
        root = parse(source).root_node
        return Tree.from_cst(root)

    @staticmethod
    def from_cst(node: ts.Node) -> Tree:
        try:
            fn = Tree.registry.get(node.type, Unknown.from_cst)
            return fn(node)
        except MalformedError:
            return Malformed.from_cst(node)

    def __post_init__(self):
        for child in self.children:
            child.parent = self

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.__hash__ = Tree.__hash__

    def __hash__(self) -> int:
        init_field_values = (
            tuple(value) if isinstance(value, list) else value
            for f in D.fields(self)
            if f.init
            for value in [getattr(self, f.name)]
        )

        return hash((type(self), *init_field_values))

    @property
    def pretty(self) -> str:
        return str(PrettyTree(self))

    @property
    def children(self) -> Iterable[Tree]:
        return []

    def to(self, expect_type: type[TreeType]) -> TreeType:
        if not isinstance(self, expect_type):
            raise TypeError(
                f"Expected {expect_type.__qualname__}, but got {type(self).__qualname__}"
            )
        else:
            return self

    def node_at(self, target: Point | Span) -> Tree | None:
        candidate = optional(
            node
            for child in self.children
            if child.span.contains(target)
            for node in maybe(child.node_at(target))
        )

        match candidate:
            case None if self.span.contains(target):
                return self
            case None:
                return None
            case node:
                return node

    def ancestor(
        self,
        ancestor_type: type[TreeType],
        *,
        max_levels: int | None = None,
    ) -> TreeType | None:
        node, level = self, 1

        while node is not None and (max_levels is None or level <= max_levels):
            if isinstance(node, ancestor_type):
                return node
            else:
                node, level = node.parent, level + 1

        return None

    @property
    def location(self) -> L.Location | None:
        return optional(
            self.span.to_location(uri)
            for doc in maybe(self.ancestor(Document))
            for uri in maybe(doc.uri)
        )


@D.dataclass(slots=True)
class Expr(Tree):
    @staticmethod
    def from_cst(node: ts.Node) -> Expr:
        e = Tree.from_cst(node)
        if not isinstance(e, Expr):
            raise MalformedError(
                f'Expected an expression, but "{node.type}" built a '
                f"{type(e).__qualname__}."
            )
        else:
            return e


@D.dataclass(slots=True)
class Unknown(Expr):
    @staticmethod
    def from_cst(node: ts.Node) -> Unknown:
        return Unknown(span_of(node))


@D.dataclass(slots=True)
class Malformed(Expr):
    node_type: str

    @staticmethod
    def from_cst(node: ts.Node) -> Malformed:
        return Malformed(span_of(node), node.type)


@D.dataclass(slots=True)
class Paren(Expr):
    body: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.body

    @staticmethod
    def from_cst(node: ts.Node) -> Expr:
        expect_node_type(node, "parenthesized")
        expr, *_ = skip_comments(node.named_children)
        return Paren(span_of(node), Expr.from_cst(expr))

    Tree.register(from_cst, "parenthesized")


@D.dataclass(slots=True)
class Document(Tree):
    body: Expr

    uri: str | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    top_level_scope: VarScope | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.body

    @staticmethod
    def from_cst(node: ts.Node) -> Document:
        expect_node_type(node, "document")
        body, *_ = skip_comments(node.children)
        return Document(span_of(node), Expr.from_cst(body))

    Tree.register(from_cst, "document")


@D.dataclass(slots=True)
class Null(Expr):
    @staticmethod
    def from_cst(node: ts.Node) -> Null:
        expect_node_type(node, "null")
        return Null(span_of(node))

    Tree.register(from_cst, "null")


@D.dataclass(slots=True)
class Dollar(Expr):
    @staticmethod
    def from_cst(node: ts.Node) -> Dollar:
        expect_node_type(node, "dollar")
        return Dollar(span_of(node))

    Tree.register(from_cst, "dollar")


@D.dataclass(slots=True)
class Super(Expr):
    @staticmethod
    def from_cst(node: ts.Node) -> Super:
        expect_node_type(node, "super")
        return Super(span_of(node))

    Tree.register(from_cst, "super")


@D.dataclass(slots=True)
class Self(Expr):
    @staticmethod
    def from_cst(node: ts.Node) -> Self:
        expect_node_type(node, "self")
        return Self(span_of(node))

    Tree.register(from_cst, "self")


@D.dataclass(slots=True)
class Bool(Expr):
    value: bool

    @staticmethod
    def from_cst(node: ts.Node) -> Bool:
        expect_node_type(node, "boolean")
        return Bool(span_of(node), value=text_of(node) == "true")

    Tree.register(from_cst, "boolean")


@D.dataclass(slots=True)
class Num(Expr):
    value: float

    @staticmethod
    def from_cst(node: ts.Node) -> Num:
        expect_node_type(node, "number")

        span = span_of(node)
        text = text_of(node)

        try:
            match text[:2].lower():
                case "0b" | "0o" | "0x":
                    return Num(span, value=float(int(text, base=0)))
                case _:
                    return Num(span, value=float(text))
        except ValueError:
            raise MalformedError(f"{text!r} is not a valid number.") from None

    Tree.register(from_cst, "number")


@D.dataclass(slots=True)
class Str(Expr):
    value: str

    # Escape sequences standing for a single character, keyed by the character
    # following the backslash.
    simple_escapes: ClassVar[dict[str, str]] = {
        '"': '"',
        "'": "'",
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }

    @staticmethod
    def from_cst(node: ts.Node) -> Str:
        expect_node_type(node, "quoted_string", "text_block")
        return (
            Str.from_quoted_string(node)
            if node.type == "quoted_string"
            else Str.from_text_block(node)
        )

    @staticmethod
    def from_quoted_string(node: ts.Node) -> Str:
        expect_node_type(node, "quoted_string")

        start, *body, end = node.children
        expect_node_type(start, "string_start")
        expect_node_type(end, "string_end")

        return (
            Str(span_of(node), value="".join(Str.unescape_verbatim_string(body)))
            if text_of(start).startswith("@")
            else Str(span_of(node), value="".join(Str.unescape_string(body)))
        )

    def unescape_verbatim_string(body: list[ts.Node]) -> Iterable[str]:
        for child in body:
            text = text_of(child)
            yield text[0] if child.type == "escape_sequence" else text

    def unescape_string(body: list[ts.Node]) -> Iterable[str]:
        code_units: list[int] = []

        def flush_code_units() -> Iterable[str]:
            if len(code_units) > 0:
                encoded = b"".join(u.to_bytes(2, "big") for u in code_units)
                code_units.clear()

                try:
                    yield encoded.decode("utf-16-be", "strict")
                except UnicodeDecodeError:
                    # A `\uXXXX` escape can name an unpaired surrogate, which is
                    # what half of a typed-out surrogate pair looks like.
                    raise MalformedError("Unpaired surrogate escape.") from None

        for child in body:
            text = text_of(child)

            if child.type != "escape_sequence":
                yield from flush_code_units()
                yield text
            elif text.startswith("\\u"):
                code_units.append(int(text[-4:], 16))
            elif (unescaped := Str.simple_escapes.get(text[1:2])) is not None:
                yield from flush_code_units()
                yield unescaped
            else:
                raise MalformedError(f"Unknown escape sequence: {text!r}.")

        yield from flush_code_units()

    @staticmethod
    def from_text_block(node: ts.Node) -> Str:
        expect_node_type(node, "text_block")

        start, *body, end = node.children
        expect_node_type(start, "text_block_start")
        expect_node_type(end, "text_block_end")

        content = "".join(
            text_of(child)
            for child in body
            if child.type in ("text_block_line_content", "text_block_blank_line")
        )

        if text_of(start).endswith("-"):
            content = content[:-1]

        return Str(span_of(node), value=content)

    Tree.register(from_cst, "quoted_string", "text_block")


@D.dataclass(slots=True)
class VarId(Tree):
    name: str

    binding: VarBinding | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    references: list[VarRef] | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @staticmethod
    def from_cst(node: ts.Node) -> VarId:
        expect_node_type(node, "var_id")
        return VarId(span_of(node), name=text_of(node))

    def add_ref(self, ref: VarRef):
        if self.references is None:
            self.references = [ref]
        else:
            self.references.append(ref)

    Tree.register(from_cst, "var_id")


@D.dataclass(slots=True)
class VarRef(Expr):
    name: str

    var: VarId | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @staticmethod
    def from_cst(node: ts.Node) -> VarRef:
        expect_node_type(node, "var_ref_id")
        return VarRef(span_of(node), name=text_of(node))

    Tree.register(from_cst, "var_ref_id")


@D.dataclass(slots=True)
class FieldId(Tree):
    name: str

    binding: FieldBinding | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @staticmethod
    def from_cst(node: ts.Node) -> FieldId:
        expect_node_type(node, "field_id")
        return FieldId(span_of(node), name=text_of(node))

    @staticmethod
    def from_string(string: Str) -> FieldId:
        return FieldId(string.span, name=string.value)

    Tree.register(from_cst, "field_id")


@D.dataclass(slots=True)
class FieldRef(Tree):
    name: str

    @staticmethod
    def from_cst(node: ts.Node) -> FieldRef:
        expect_node_type(node, "field_ref_id")
        return FieldRef(span_of(node), name=text_of(node))

    Tree.register(from_cst, "field_ref_id")


@D.dataclass(slots=True)
class ParamRef(Tree):
    name: str

    @staticmethod
    def from_cst(node: ts.Node) -> ParamRef:
        expect_node_type(node, "param_ref_id")
        return ParamRef(span_of(node), name=text_of(node))

    Tree.register(from_cst, "param_ref_id")


@D.dataclass(slots=True)
class Array(Expr):
    values: list[Expr]

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield from self.values

    @staticmethod
    def from_cst(node: ts.Node) -> Array:
        expect_node_type(node, "array")
        values = [Expr.from_cst(child) for child in skip_comments(node.named_children)]
        return Array(span_of(node), values)

    Tree.register(from_cst, "array")


class UnaryOp(StrEnum):
    Plus = "+"
    Negate = "-"
    Not = "!"
    BitNot = "~"

    def __call__(self, span: Span, operand: Expr) -> Unary:
        return Unary(span, self, operand)


class BinaryOp(StrEnum):
    Multiply = "*"
    Divide = "/"
    Modulus = "%"

    Plus = "+"
    Minus = "-"

    ShiftLeft = "<<"
    ShiftRight = ">>"

    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="
    In = "in"

    Eq = "=="
    NotEq = "!="

    BitAnd = "&"
    BitXor = "^"
    BitOr = "|"
    And = "&&"
    Or = "||"

    def __call__(self, lhs: Expr, rhs) -> Binary:
        return Binary(lhs.span.merge(rhs.span), self, lhs, rhs)


@D.dataclass(slots=True)
class Unary(Expr):
    op: UnaryOp
    operand: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.operand

    @staticmethod
    def from_cst(node: ts.Node) -> Unary:
        expect_node_type(node, "unary")
        op, operand, *_ = skip_comments(node.named_children)

        return Unary(
            span_of(node),
            op=enum_of(UnaryOp, op),
            operand=Expr.from_cst(operand),
        )

    Tree.register(from_cst, "unary")


@D.dataclass(slots=True)
class Binary(Expr):
    op: BinaryOp
    lhs: Expr
    rhs: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.lhs
        yield self.rhs

    @staticmethod
    def from_cst(node: ts.Node) -> Binary:
        expect_node_type(node, "binary", "object_apply")

        match node.type:
            case "binary":
                lhs, op, rhs, *_ = skip_comments(node.named_children)
                operator = enum_of(BinaryOp, op)

            case "object_apply":
                lhs, rhs, *_ = skip_comments(node.named_children)
                operator = BinaryOp.Plus

        return Binary(span_of(node), operator, Expr.from_cst(lhs), Expr.from_cst(rhs))

    Tree.register(from_cst, "binary", "object_apply")


class ImportKind(StrEnum):
    Default = "import"
    Str = "importstr"
    Bin = "importbin"


@D.dataclass(slots=True)
class Importee(Str):
    @staticmethod
    def from_string(string: Str) -> Importee:
        return Importee(string.span, string.value)


@D.dataclass(slots=True)
class Import(Expr):
    kind: ImportKind
    importee: Importee

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.importee

    @staticmethod
    def from_cst(node: ts.Node) -> Import:
        expect_node_type(node, "import")
        kind, path, *_ = skip_comments(node.named_children)
        return Import(
            span_of(node),
            kind=enum_of(ImportKind, kind),
            importee=Importee.from_string(Str.from_cst(path)),
        )

    Tree.register(from_cst, "import")


@D.dataclass(slots=True)
class Assert(Tree):
    condition: Expr
    message: Expr | None = None

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.condition
        yield from maybe(self.message)

    @staticmethod
    def from_cst(node: ts.Node) -> Assert:
        expect_node_type(node, "assert")
        condition, *rest = skip_comments(node.named_children)

        match rest:
            case [ts.Node() as m, *_]:
                message = Expr.from_cst(m)
            case _:
                message = None

        return Assert(
            span_of(node),
            condition=Expr.from_cst(condition),
            message=message,
        )

    Tree.register(from_cst, "assert")


@D.dataclass(slots=True)
class AssertedExpr(Expr):
    assertion: Assert
    body: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.assertion
        yield self.body

    @staticmethod
    def from_cst(node: ts.Node) -> AssertedExpr:
        expect_node_type(node, "asserted_expr")
        assertion, body, *_ = skip_comments(node.named_children)
        return AssertedExpr(
            span_of(node),
            assertion=Assert.from_cst(assertion),
            body=Expr.from_cst(body),
        )

    Tree.register(from_cst, "asserted_expr")


@D.dataclass(slots=True)
class Param(Tree):
    id: VarId
    default: Expr | None = None

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.id
        yield from maybe(self.default)

    @staticmethod
    def from_cst(node: ts.Node) -> Param:
        expect_node_type(node, "param")

        var, *_ = skip_comments(node.children)
        maybe_default = maybe(node.child_by_field_name("default"))

        return Param(
            span_of(node),
            id=VarId.from_cst(var),
            default=optional(Expr.from_cst(e) for e in maybe_default),
        )

    Tree.register(from_cst, "param")


class Params:
    @staticmethod
    def from_cst(node: ts.Node) -> list[Param]:
        expect_node_type(node, "params")
        return [Param.from_cst(n) for n in skip_comments(node.named_children)]


@D.dataclass(slots=True)
class Fn(Expr):
    params: list[Param]
    body: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield from self.params
        yield self.body

    @staticmethod
    def from_cst(node: ts.Node) -> Fn:
        expect_node_type(node, "function")
        params, body, *_ = skip_comments(node.named_children)

        return Fn(
            span_of(node),
            params=[Param.from_cst(n) for n in skip_comments(params.named_children)],
            body=Expr.from_cst(body),
        )

    Tree.register(from_cst, "function")


@D.dataclass(slots=True)
class Bind(Tree):
    id: VarId
    value: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.id
        yield self.value

    @staticmethod
    def from_cst(node: ts.Node) -> Bind:
        expect_node_type(node, "binding")
        return (
            Bind.bind_var(node)
            if node.child_by_field_name("function") is None
            else Bind.bind_fn(node)
        )

    @staticmethod
    def bind_fn(node: ts.Node) -> Bind:
        fn_name, params, body, *_ = skip_comments(node.named_children)
        return Bind(
            span_of(node),
            id=VarId.from_cst(fn_name),
            value=Fn(
                span_of(params).merge(span_of(body)),
                params=[
                    Param.from_cst(n) for n in skip_comments(params.named_children)
                ],
                body=Expr.from_cst(body),
            ),
        )

    @staticmethod
    def bind_var(node: ts.Node) -> Bind:
        var, value, *_ = skip_comments(node.named_children)
        return Bind(
            span_of(node),
            id=VarId.from_cst(var),
            value=Expr.from_cst(value),
        )

    Tree.register(from_cst, "binding")


@D.dataclass(slots=True)
class Local(Expr):
    binds: list[Bind]
    body: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield from self.binds
        yield self.body

    @staticmethod
    def from_cst(node: ts.Node) -> Local:
        expect_node_type(node, "local")
        binds, body, *_ = skip_comments(node.named_children)
        return Local(
            span_of(node),
            binds=[Bind.from_cst(n) for n in skip_comments(binds.named_children)],
            body=Expr.from_cst(body),
        )

    Tree.register(from_cst, "local")


@D.dataclass(slots=True)
class If(Expr):
    condition: Expr
    consequence: Expr
    alternative: Expr | None = None

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.condition
        yield self.consequence
        yield from maybe(self.alternative)

    @staticmethod
    def from_cst(node: ts.Node) -> If:
        expect_node_type(node, "conditional")
        condition, consequence, *rest = skip_comments(node.named_children)

        match rest:
            case [ts.Node() as m, *_]:
                alternative = Expr.from_cst(m)
            case _:
                alternative = None

        return If(
            span_of(node),
            condition=Expr.from_cst(condition),
            consequence=Expr.from_cst(consequence),
            alternative=alternative,
        )

    Tree.register(from_cst, "conditional")


@D.dataclass(slots=True)
class Arg(Tree):
    value: Expr
    id: ParamRef | None = None

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.value
        yield from maybe(self.id)

    @staticmethod
    def from_cst(node: ts.Node) -> Arg:
        expect_node_type(node, "argument")

        match node.child_by_field_name("name"):
            case None:
                value, *_ = skip_comments(node.named_children)
                return Arg(
                    span_of(node),
                    value=Expr.from_cst(value),
                )

            case _:
                name, value, *_ = skip_comments(node.named_children)
                return Arg(
                    span_of(node),
                    value=Expr.from_cst(value),
                    id=ParamRef.from_cst(name),
                )

    Tree.register(from_cst, "argument")


@D.dataclass(slots=True)
class Call(Expr):
    fn: Expr
    args: list[Arg]

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.fn
        yield from self.args

    @staticmethod
    def from_cst(node: ts.Node) -> Call:
        expect_node_type(node, "call")
        fn, args, *_ = skip_comments(node.named_children)
        return Call(
            span_of(node),
            fn=Expr.from_cst(fn),
            args=[Arg.from_cst(n) for n in skip_comments(args.named_children)],
        )

    Tree.register(from_cst, "call")


@D.dataclass(slots=True)
class FieldAccess(Expr):
    target: Expr
    field: FieldRef

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.target
        yield self.field

    @staticmethod
    def from_cst(node: ts.Node) -> FieldAccess:
        expect_node_type(node, "field_access")
        obj, field, *_ = skip_comments(node.named_children)
        return FieldAccess(
            span_of(node),
            target=Expr.from_cst(obj),
            field=FieldRef.from_cst(field),
        )

    Tree.register(from_cst, "field_access")


@D.dataclass(slots=True)
class Slice(Tree):
    start: Expr | None = None
    end: Expr | None = None
    step: Expr | None = None

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield from maybe(self.start)
        yield from maybe(self.end)
        yield from maybe(self.step)

    @staticmethod
    def from_cst(node: ts.Node) -> Slice:
        expect_node_type(node, "slice")

        def part(name: str) -> Expr | None:
            return optional(
                Expr.from_cst(n) for n in maybe(node.child_by_field_name(name))
            )

        return Slice(
            span_of(node),
            start=part("start"),
            end=part("end"),
            step=part("step"),
        )

    Tree.register(from_cst, "slice")


@D.dataclass(slots=True)
class Index(Expr):
    target: Expr
    index: Expr | Slice

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.target
        yield self.index

    @staticmethod
    def from_cst(node: ts.Node) -> Index:
        expect_node_type(node, "index")
        obj, index_or_slice, *_ = skip_comments(node.named_children)
        return Index(
            span_of(node),
            target=Expr.from_cst(obj),
            index=(
                Slice.from_cst(index_or_slice)
                if index_or_slice.type == "slice"
                else Expr.from_cst(index_or_slice)
            ),
        )

    Tree.register(from_cst, "index")


@D.dataclass(slots=True)
class ForSpec(Tree):
    id: VarId
    source: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.id
        yield self.source

    @staticmethod
    def from_cst(node: ts.Node) -> ForSpec:
        expect_node_type(node, "for_spec")
        id, source, *_ = skip_comments(node.named_children)
        return ForSpec(
            span_of(node),
            id=VarId.from_cst(id),
            source=Expr.from_cst(source),
        )

    Tree.register(from_cst, "for_spec")


@D.dataclass(slots=True)
class IfSpec(Tree):
    condition: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.condition

    @staticmethod
    def from_cst(node: ts.Node) -> IfSpec:
        expect_node_type(node, "if_spec")
        condition, *_ = skip_comments(node.named_children)
        return IfSpec(span_of(node), condition=Expr.from_cst(condition))

    Tree.register(from_cst, "if_spec")


CompSpec = ForSpec | IfSpec


@D.dataclass(slots=True)
class ArrayComp(Expr):
    expr: Expr
    for_spec: ForSpec
    extra_specs: list[CompSpec]

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.expr
        yield self.for_spec
        yield from self.extra_specs

    @staticmethod
    def from_cst(node: ts.Node) -> ArrayComp:
        expect_node_type(node, "array_comp")
        expr, for_spec, *extra_specs = skip_comments(node.named_children)
        return ArrayComp(
            span_of(node),
            expr=Expr.from_cst(expr),
            for_spec=ForSpec.from_cst(for_spec),
            extra_specs=[
                ForSpec.from_cst(spec)
                if spec.type == "for_spec"
                else IfSpec.from_cst(spec)
                for spec in extra_specs
            ],
        )

    Tree.register(from_cst, "array_comp")


class Visibility(StrEnum):
    Default = ":"
    Hidden = "::"
    Forced = ":::"


@D.dataclass(slots=True)
class StaticKey(Tree):
    id: FieldId

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.id

    @staticmethod
    def from_cst(node: ts.Node) -> StaticKey:
        expect_node_type(node, "static_key")

        span = span_of(node)
        key, *_ = skip_comments(node.named_children)

        return (
            StaticKey(span, FieldId.from_cst(key))
            if key.type == "field_id"
            else StaticKey(span, FieldId.from_string(Str.from_cst(key)))
        )

    Tree.register(from_cst, "static_key")


@D.dataclass(slots=True)
class ComputedKey(Tree):
    expr: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.expr

    @staticmethod
    def from_cst(node: ts.Node) -> ComputedKey:
        expect_node_type(node, "computed_key")
        expr, *_ = skip_comments(node.named_children)
        return ComputedKey(span_of(node), expr=Expr.from_cst(expr))

    Tree.register(from_cst, "computed_key")


FieldKey = StaticKey | ComputedKey


@D.dataclass(slots=True)
class Field(Tree):
    key: FieldKey
    value: Expr
    inherited: bool = False
    visibility: Visibility = Visibility.Default

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.key
        yield self.value

    @staticmethod
    def from_cst(node: ts.Node) -> Field:
        expect_node_type(node, "field")

        key = Field.field_key_from_cst(field_of(node, "key"))
        inherited = node.child_by_field_name("inherited") is not None
        visibility = enum_of(Visibility, field_of(node, "visibility"))

        if (params := node.child_by_field_name("parameters")) is not None:
            body = field_of(node, "body")
            value = Fn(
                span_of(params).merge(span_of(body)),
                params=Params.from_cst(params),
                body=Expr.from_cst(body),
            )
        else:
            value = Expr.from_cst(field_of(node, "value"))

        return Field(
            span_of(node),
            key=key,
            inherited=inherited,
            visibility=visibility,
            value=value,
        )

    @staticmethod
    def field_key_from_cst(node: ts.Node) -> FieldKey:
        expect_node_type(node, "static_key", "computed_key")
        return (
            StaticKey.from_cst(node)
            if node.type == "static_key"
            else ComputedKey.from_cst(node)
        )

    Tree.register(from_cst, "field")


@D.dataclass(slots=True)
class Object(Expr):
    binds: list[Bind] = D.field(default_factory=list)
    asserts: list[Assert] = D.field(default_factory=list)
    fields: list[Field] = D.field(default_factory=list)

    field_scope: FieldScope | None = D.field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    member_parsers: ClassVar[dict[str, FromCST]] = {
        "assert": Assert.from_cst,
        "field": Field.from_cst,
        "object_local": Bind.from_cst,
    }

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield from self.binds
        yield from self.asserts
        yield from self.fields

    @staticmethod
    def from_cst(node: ts.Node) -> Object:
        expect_node_type(node, "object")

        binds: list[Bind] = []
        asserts: list[Assert] = []
        fields: list[Field] = []

        for member in skip_comments(node.named_children):
            match member.type:
                case "object_local":
                    bind, *_ = skip_comments(member.named_children)
                    binds.append(Bind.from_cst(bind))
                case "assert":
                    asserts.append(Assert.from_cst(member))
                case _:
                    fields.append(Field.from_cst(member))

        return Object(span_of(node), binds=binds, asserts=asserts, fields=fields)

    Tree.register(from_cst, "object")


@D.dataclass(slots=True)
class ObjComp(Expr):
    field: Field
    for_spec: ForSpec
    binds: list[Bind] = D.field(default_factory=list)
    extra_specs: list[CompSpec] = D.field(default_factory=list)

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield from self.binds
        yield self.field
        yield self.for_spec
        yield from self.extra_specs

    @staticmethod
    def from_cst(node: ts.Node) -> ObjComp:
        expect_node_type(node, "object_comp")

        binds: list[Bind] = []
        extra_specs: list[CompSpec] = []

        for local in node.children_by_field_name("object_local"):
            bind, *_ = skip_comments(local.named_children)
            binds.append(Bind.from_cst(bind))

        for spec in node.children_by_field_name("extra_specs"):
            extra_specs.append(
                IfSpec.from_cst(spec)
                if spec.type == "if_spec"
                else ForSpec.from_cst(spec)
            )

        key = field_of(node, "key")
        params = node.child_by_field_name("parameters")
        value_or_body = field_of(node, "value_or_body")

        value = (
            Expr.from_cst(value_or_body)
            if params is None
            else Fn(
                span_of(params).merge(span_of(value_or_body)),
                params=Params.from_cst(params),
                body=Expr.from_cst(value_or_body),
            )
        )

        return ObjComp(
            span_of(node),
            field=Field(
                span_of(key).merge(span_of(value_or_body)),
                key=ComputedKey.from_cst(key),
                value=value,
                inherited=node.child_by_field_name("inherited") is not None,
                visibility=Visibility.Default,
            ),
            for_spec=ForSpec.from_cst(field_of(node, "for_spec")),
            binds=binds,
            extra_specs=extra_specs,
        )

    Tree.register(from_cst, "object_comp")


@D.dataclass(slots=True)
class Error(Expr):
    expr: Expr

    @property
    @override
    def children(self) -> Iterable[Tree]:
        yield self.expr

    @staticmethod
    def from_cst(node: ts.Node) -> Error:
        expect_node_type(node, "error")
        expr, *_ = skip_comments(node.named_children)
        return Error(span_of(node), Expr.from_cst(expr))

    Tree.register(from_cst, "error")


@D.dataclass
class PrettyTree(Pretty):
    """A class for pretty-printing a Jsonnet AST."""

    node: Any

    label: str | None = None

    def node_text(self) -> str:
        match self.node:
            case Tree() as tree:
                # For all other nodes, only prints the range.
                repr = f"{tree.__class__.__qualname__} [{tree.span}]"
            case Enum():
                repr = self.node.name
            case list():
                # For lists, print a placeholder as all the elements are printed
                # separately as child nodes.
                repr = "list"
            case str() if len(self.node) > 256:
                repr = f"{self.node[: 256 - 5] + '[...]'!r}"
            case str():
                repr = f"{self.node!r}"
            case _:
                # Falls back to `__str__` for everything else.
                repr = str(self.node)

        # Prepends the label, if any.
        return repr if self.label is None else f"{self.label}={repr}"

    def children(self) -> list[Pretty]:
        match self.node:
            case Tree():
                return [
                    PrettyTree(node=field_value, label=field.name)
                    for field, field_value in self.non_empty_fields(self.node)
                    if field.name != "span" and field.repr
                ]
            case list() as array if (size := len(array)) > 0:
                return [PrettyTree(node=array[i], label=f"[{i}]") for i in range(size)]
            case _:
                return []

    def __repr__(self):
        return super().__repr__()


@D.dataclass(slots=True)
class VarBinding:
    scope: VarScope
    id: VarId
    target: Tree


@D.dataclass(slots=True)
class VarScope:
    owner: Tree
    parent: VarScope | None = None
    bindings: list[VarBinding] | None = None

    def bind(self, var: VarId, to: Tree):
        var.binding = VarBinding(self, var, to)
        if self.bindings is None:
            self.bindings = [var.binding]
        else:
            self.bindings.insert(0, var.binding)

    def get(self, name: str) -> VarBinding | None:
        return next(
            iter(
                binding
                for bindings in maybe(self.bindings)
                for binding in bindings
                if binding.id.name == name
            ),
            None if self.parent is None else self.parent.get(name),
        )

    def nest(self, owner: Tree) -> VarScope:
        child = VarScope(owner, parent=self)
        return child

    @staticmethod
    def empty(owner: Tree) -> VarScope:
        return VarScope(owner)


@D.dataclass(slots=True)
class FieldBinding:
    scope: FieldScope
    id: FieldId
    target: Expr


@D.dataclass(slots=True)
class FieldScope:
    owner: Object
    parent: FieldScope | None = None
    bindings: list[FieldBinding] | None = None

    def bind(self, key: StaticKey, to: Expr):
        key.id.binding = FieldBinding(self, key.id, to)
        if self.bindings is None:
            self.bindings = [key.id.binding]
        else:
            self.bindings.insert(0, key.id.binding)

    def get(self, name: str) -> FieldBinding | None:
        return next(
            iter(
                binding
                for bindings in maybe(self.bindings)
                for binding in bindings
                if binding.id.name == name
            ),
            None if self.parent is None else self.parent.get(name),
        )

    def nest(self, owner: Object) -> FieldScope:
        child = FieldScope(owner, parent=self)
        return child

    @staticmethod
    def empty(owner: Object) -> FieldScope:
        return FieldScope(owner)


@functools.cache
def language() -> ts.Language:
    return ts.Language(tree_sitter_jsonnet.language())


def parse(source: str | bytes) -> ts.Tree:
    @functools.cache
    def parser() -> ts.Parser:
        return ts.Parser(language())

    source = source.encode() if isinstance(source, str) else source
    return parser().parse(source)
