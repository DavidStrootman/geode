"""Parser tests: the AST shape and syntax errors (phase 2)."""

import dataclasses

import pytest

from geode.parser import ast
from tests.helpers import error, parse_module


def first(text: str) -> ast.Stmt:
    return parse_module(text).body[0]


def expr(text: str) -> ast.Expr:
    stmt = first(f"let v: Any = {text}")
    assert isinstance(stmt, ast.Let) and stmt.value is not None
    return stmt.value


def show(node: object) -> object:
    """A compact structure of a node, without spans, for comparisons."""
    if isinstance(node, tuple):
        return tuple(show(item) for item in node)
    if dataclasses.is_dataclass(node) and not isinstance(node, type):
        values = {
            f.name: show(getattr(node, f.name))
            for f in dataclasses.fields(node)
            if "span" not in f.name
        }
        return (type(node).__name__, values)
    if isinstance(node, ast.BinaryOp | ast.CompareOp | ast.LogicOp | ast.UnaryOpKind):
        return node.value
    return node


def test_every_node_keeps_its_span():
    module = parse_module("fn f(a: int) -> int {\n    return a + 1\n}\n")
    fn = module.body[0]
    assert isinstance(fn, ast.FnDecl)
    ret = fn.body.stmts[0]
    assert isinstance(ret, ast.Return) and ret.value is not None
    assert (ret.span.line, ret.span.column) == (2, 5)
    assert ret.value.span.text == "a + 1"


def test_nodes_are_frozen():
    node = expr("1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(node, "value", 2)  # noqa: B010


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 + 2 * 3", "(1 + (2 * 3))"),
        ("-x ** 2", "(-(x ** 2))"),
        ("2 ** 3 ** 2", "(2 ** (3 ** 2))"),
        ("a + b << 1 & c ^ d", "(((a + b) << 1) & c) ^ d"),
        ("not a == b and c or d", "(((not (a == b)) and c) or d)"),
        ("a in b", "(a in b)"),
        ("a not in b", "(a not in b)"),
        ("x * -y", "(x * (-y))"),
        ("~a & b", "((~a) & b)"),
        ("f(x).y[0]", "f(x).y[0]"),
    ],
)
def test_precedence(text, expected):
    # D10.10
    def render(node: ast.Expr) -> str:
        match node:
            case ast.Name(name=name):
                return name
            case ast.IntLit(value=value):
                return str(value)
            case ast.BinOp(op=op, left=left, right=right):
                return f"({render(left)} {op.value} {render(right)})"
            case ast.Compare(op=op, left=left, right=right):
                return f"({render(left)} {op.value} {render(right)})"
            case ast.Logic(op=op, left=left, right=right):
                return f"({render(left)} {op.value} {render(right)})"
            case ast.UnaryOp(op=op, operand=operand):
                space = " " if op is ast.UnaryOpKind.NOT else ""
                return f"({op.value}{space}{render(operand)})"
            case ast.Call(func=func, args=args):
                return f"{render(func)}({', '.join(render(a.value) for a in args)})"
            case ast.Attribute(obj=obj, name=name):
                return f"{render(obj)}.{name}"
            case ast.Index(obj=obj, items=items):
                return f"{render(obj)}[{', '.join(render(i) for i in items if not isinstance(i, ast.Slice))}]"
            case _:
                raise AssertionError(node)

    assert render(expr(text)).strip("()") == expected.strip("()")


def test_let_and_const():
    # D13.1, D13.3
    let = first("let count: int = 0")
    const = first("const LIMITS: List[int] = [10]")
    assert isinstance(let, ast.Let) and not let.const
    assert isinstance(const, ast.Let) and const.const


def test_declaration_without_initializer():
    stmt = first("let cached: str or Nothing")
    assert isinstance(stmt, ast.Let) and stmt.value is None
    assert isinstance(stmt.type, ast.UnionType)


def test_one_line_blocks_and_semicolons():
    # D4.3, D4.4
    stmt = first("if done { count += 1; return count }")
    assert isinstance(stmt, ast.If)
    assert [type(s).__name__ for s in stmt.then.stmts] == ["AugAssign", "Return"]


def test_else_if_chain():
    # D4.19
    stmt = first("if a { x() } else if b { y() } else { z() }")
    assert isinstance(stmt, ast.If) and isinstance(stmt.orelse, ast.If)
    assert isinstance(stmt.orelse.orelse, ast.Block)


def test_function_declaration_and_function_types():
    # D5.3, D9.10
    stmt = first(
        "fn logged(func: fn(int) -> int, point: fn(x: float) -> Point) -> fn(int) -> int {\n    return func\n}"
    )
    assert isinstance(stmt, ast.FnDecl)
    func_type = stmt.params[0].type
    assert isinstance(func_type, ast.FnType) and func_type.params[0].name is None
    point_type = stmt.params[1].type
    assert isinstance(point_type, ast.FnType) and point_type.params[0].name == "x"
    assert isinstance(stmt.ret, ast.FnType)


def test_positional_after_named_in_function_type_is_an_error():
    assert (
        "positional parameters come before named ones"
        in error("let f: fn(x: int, str) -> int = g").message
    )


def test_unions_in_types():
    # D8.4
    stmt = first("let x: int or str or Nothing = 1")
    assert isinstance(stmt, ast.Let) and isinstance(stmt.type, ast.UnionType)
    assert len(stmt.type.options) == 3


def test_generic_and_dotted_types():
    stmt = first("let d: Dict[str, List[pd.DataFrame]] = [:]")
    assert isinstance(stmt, ast.Let)
    assert isinstance(stmt.type, ast.GenericType)


def test_collection_literals():
    # D7.1, D7.4
    assert isinstance(expr("[1, 2]"), ast.ListLit)
    assert isinstance(expr("[]"), ast.ListLit)
    mapping = expr('["a": 1, "b": 2]')
    assert isinstance(mapping, ast.MapLit) and len(mapping.entries) == 2
    empty = expr("[:]")
    assert isinstance(empty, ast.MapLit) and not empty.entries


def test_indexing_is_told_apart_from_literals():
    # D7.5
    index = expr("xs[0]")
    assert isinstance(index, ast.Index)
    sliced = expr("xs[1:3]")
    assert isinstance(sliced, ast.Index) and isinstance(sliced.items[0], ast.Slice)
    multi = expr("grid[i, j]")
    assert isinstance(multi, ast.Index) and len(multi.items) == 2
    nested = expr("[[1], [2]]")
    assert isinstance(nested, ast.ListLit)


def test_mixed_literal_is_an_error():
    assert "can't mix" in error("let x: Any = [1, 2: 3]").message


def test_partials():
    # D9.1, D9.7
    partial = expr('log|"warn"|')
    assert isinstance(partial, ast.Partial) and len(partial.args) == 1
    keyword = expr("Point|y=0.0|")
    assert isinstance(keyword, ast.Partial) and keyword.args[0].name == "y"
    called = expr('log|"info"|("x")')
    assert isinstance(called, ast.Call) and isinstance(called.func, ast.Partial)
    method = expr('logger.write|"ERROR"|')
    assert isinstance(method, ast.Partial) and isinstance(method.func, ast.Attribute)


def test_nested_partial_in_parentheses():
    # D9.3
    partial = expr('repeat|(log|"warn"|), 2|')
    assert isinstance(partial, ast.Partial) and isinstance(
        partial.args[0].value, ast.Partial
    )


def test_multiline_partial():
    partial = expr('log|"a",\n    "b"|')
    assert isinstance(partial, ast.Partial) and len(partial.args) == 2


def test_empty_partial_is_an_error():
    # D9.2
    diagnostic = error("let f: fn() -> int = log||")
    assert diagnostic.message == "a partial needs at least one argument"
    assert diagnostic.hint is not None and "D9.2" in diagnostic.hint


def test_unparenthesized_nested_partial_is_an_error():
    # D9.3
    diagnostic = error("let f: fn() -> int = f|g|y||")
    assert diagnostic.hint is not None and "parentheses" in diagnostic.hint


@pytest.mark.parametrize(
    "text", ["let flags: int = a | b", "let x: int = (a | b)", "let x: int = | a"]
)
def test_pipe_is_not_an_operator(text):
    # D10.1
    diagnostic = error(text)
    assert "D10.1" in diagnostic.message or (
        diagnostic.hint is not None and "D10.1" in diagnostic.hint
    )


def test_double_pipe_as_logical_or_hint():
    diagnostic = error("let x: bool = a || b")
    assert diagnostic.hint == "use `or` (D4.8)"


def test_pipe_in_types_is_an_error():
    diagnostic = error("let x: int | str = 1")
    assert diagnostic.hint is not None and "`or`" in diagnostic.hint


def test_match_arms():
    # D14.1, D14.2
    stmt = first(
        """
        match shape {
            Circle(r) => { return 1 }
            Rect(w, h=hh) => {
                return 2
            }
            _ => { return 3 }
        }
        """
    )
    assert isinstance(stmt, ast.Match) and len(stmt.arms) == 3
    rect = stmt.arms[1].pattern
    assert isinstance(rect, ast.ClassPattern) and rect.keywords[0].name == "h"
    assert isinstance(stmt.arms[2].pattern, ast.WildcardPattern)


def test_patterns():
    stmt = first(
        'match x {\n 1 => { a() }\n -2 => { a() }\n "s" => { a() }\n True => { a() }\n Nothing => { a() }\n n => { a() }\n}'
    )
    assert isinstance(stmt, ast.Match)
    assert [type(arm.pattern).__name__ for arm in stmt.arms] == [
        "LiteralPattern",
        "LiteralPattern",
        "LiteralPattern",
        "LiteralPattern",
        "NothingPattern",
        "CapturePattern",
    ]
    second = stmt.arms[1].pattern
    assert isinstance(second, ast.LiteralPattern) and second.value == -2


def test_match_arm_body_must_be_a_block():
    assert "is a block" in error("match x {\n    1 => return\n}").message


def test_pattern_binding_with_type_is_an_error():
    # D8.6
    diagnostic = error("match s {\n    Circle(r: float) => { a() }\n}")
    assert diagnostic.message == "pattern bindings don't have a type"


def test_struct_declaration():
    # D15.1, D15.2, D15.4
    stmt = first(
        """
        struct Point {
            x: float
            y: float = 0.0

            fn length(self) -> float {
                return self.x
            }
        }
        """
    )
    assert isinstance(stmt, ast.StructDecl)
    assert [f.name for f in stmt.fields] == ["x", "y"]
    assert stmt.fields[1].default is not None
    assert stmt.methods[0].params[0].type is None
    assert stmt.base is None


def test_struct_with_base():
    # D15.10
    stmt = first("struct Admin extends User {\n    level: int\n}")
    assert (
        isinstance(stmt, ast.StructDecl)
        and stmt.base is not None
        and stmt.base.name == "User"
    )
    dotted = first("struct E extends errors.Base {\n}")
    assert (
        isinstance(dotted, ast.StructDecl)
        and dotted.base is not None
        and dotted.base.parts == ("errors", "Base")
    )


def test_multiple_bases_are_an_error():
    diagnostic = error("struct A extends B, C {\n}")
    assert diagnostic.message == "a struct extends at most one base"


def test_struct_fields_one_per_line():
    assert "line break" in error("struct P {\n    x: float y: float\n}").message


def test_type_alias_and_import():
    # D15.7, D17.1
    alias = first("type Shape = Circle or Rect")
    assert isinstance(alias, ast.TypeAlias) and isinstance(alias.type, ast.UnionType)
    imp = first("import geode.std.ops.bit_or as bool_mask")
    assert isinstance(imp, ast.Import) and imp.path == ("geode", "std", "ops", "bit_or")
    assert imp.bound_name == "bool_mask"
    single = first("import geode.std.ops.any_of")
    assert isinstance(single, ast.Import) and single.bound_name == "any_of"


def test_type_test():
    # D10.17
    test = expr("x is Nothing")
    assert isinstance(test, ast.TypeTest) and not test.negated
    negated = expr("x is not Nothing")
    assert isinstance(negated, ast.TypeTest) and negated.negated
    combined = expr("x is int or y")
    assert isinstance(combined, ast.Logic)
    grouped = expr("x is (int or str)")
    assert isinstance(grouped, ast.TypeTest) and isinstance(grouped.type, ast.UnionType)


def test_for_and_loop():
    # D5.8
    loop = first("for s: int in scores { total += s }")
    assert isinstance(loop, ast.For) and loop.var == "s"
    assert isinstance(first("loop { break }"), ast.Loop)


def test_raise():
    assert isinstance(first('raise ValueError("bad")'), ast.Raise)


# -- syntax errors -----------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "fn f() -> int\n{\n    return 1\n}",
        "if a\n{\n    b()\n}",
        "for x: int in xs\n{\n}",
        "loop\n{\n    break\n}",
        "if a {\n    b()\n} else\n{\n    c()\n}",
        "match x\n{\n}",
        "struct P\n{\n}",
    ],
)
def test_brace_on_next_line_is_an_error(text):
    # D4.6, D4.16
    diagnostic = error(text)
    assert "must be on the same line" in diagnostic.message


def test_else_on_next_line_is_an_error():
    # D4.15
    diagnostic = error("if a {\n    b()\n}\nelse {\n    c()\n}")
    assert diagnostic.message == "`else` must be on the same line as the `}` before it"
    assert diagnostic.span is not None and diagnostic.span.line == 4


def test_line_starting_with_operator_is_an_error():
    # D4.17
    diagnostic = error("let sum: int = a\n    + b")
    assert diagnostic.message == "a line can't start with `+`"
    assert (
        diagnostic.hint is not None
        and "end the first line with the operator" in diagnostic.hint
    )


def test_continuation_after_operator_works():
    stmt = first("let sum: int = a +\n    b")
    assert isinstance(stmt, ast.Let) and isinstance(stmt.value, ast.BinOp)


def test_semicolon_inside_parentheses_is_an_error():
    # D4.18
    assert "`;`" in error("f(a; b)").message


def test_assignment_in_expression_suggests_equality():
    # D6.1, D6.4
    diagnostic = error("if x = 5 { a() }")
    assert diagnostic.message == "assignment isn't allowed here"
    assert diagnostic.hint is not None and "did you mean `==`?" in diagnostic.hint


def test_assignment_inside_call_arguments():
    # `f(a.b = 1)` is not a keyword argument.
    assert error("f(a.b = 1)").message == "assignment isn't allowed here"


def test_keyword_argument_is_not_assignment():
    # D10.19: `print(x = 5)` is a keyword argument.
    call = first("print(x = 5)")
    assert isinstance(call, ast.ExprStmt) and isinstance(call.expr, ast.Call)
    assert call.expr.args[0].name == "x"


def test_chained_assignment_is_an_error():
    # D6.2
    assert error("a = b = 0").message == "chained assignment isn't allowed (D6.2)"


def test_walrus_is_an_error():
    # D6.3
    assert "walrus" in error("if (n := f()) { a() }").message


def test_assignment_and_compound_assignment_are_statements():
    # D6.1, D6.6
    assign = first("p.x = 1")
    assert isinstance(assign, ast.Assign) and isinstance(assign.target, ast.Attribute)
    aug = first("xs[0] += 1")
    assert isinstance(aug, ast.AugAssign) and aug.op is ast.BinaryOp.ADD


def test_cannot_assign_to_call():
    assert error("f() = 1").message == "can't assign to this expression"


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ('let g: str = if a { "A" } else { "B" }', "`if`"),
        ("let g: str = match a { _ => { x() } }", "`match`"),
        ("let g: int = { 1 }", "a block"),
    ],
)
def test_statements_are_not_values(text, word):
    # D5.2
    diagnostic = error(text)
    assert (
        diagnostic.message
        == f"{word} is a statement and doesn't produce a value (D5.2)"
    )


def test_anonymous_function_is_an_error():
    # D5.4
    diagnostic = error("let f: fn(int) -> int = fn(x: int) -> int { return x }")
    assert diagnostic.message == "anonymous functions aren't allowed (D5.4)"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("let n = 5", "`n` needs a type"),
        ("fn f(x) -> int {\n    return 1\n}", "parameter `x` needs a type"),
        ("fn f() {\n    return\n}", "function `f` needs a return type"),
        ("for s in scores { }", "loop variable `s` needs a type"),
        ("struct P {\n    x\n}", "field `x` needs a type"),
    ],
)
def test_missing_types_are_errors(text, message):
    # D8.1, D8.5
    assert error(text).message == message


def test_parameter_defaults_and_varargs_are_errors():
    # D5.10, D5.12
    assert (
        "default values" in error("fn f(x: int = 1) -> int {\n    return x\n}").message
    )
    assert "*args" in error("fn f(*xs: int) -> int {\n    return 1\n}").message


def test_comparison_chaining_is_an_error():
    # D10.11
    diagnostic = error("let ok: bool = a < b < c")
    assert diagnostic.message == "comparisons can't be chained"


def test_unary_plus_is_an_error():
    # D10.13
    assert error("let x: int = +1").message == "there's no unary `+` (D10.13)"


@pytest.mark.parametrize(
    ("text", "hint"),
    [
        ("while running { a() }", "there's no `while`"),
        ("elif x { a() }", "write `else if`"),
        ("def f() { }", "declared with `fn`"),
        ("class P { }", "declared with `struct`"),
        ("let ok: bool = a && b", "use `and`"),
        ("let ok: bool = !a", "use `not`"),
    ],
)
def test_words_from_other_languages(text, hint):
    # D11.10
    diagnostic = error(text)
    assert diagnostic.hint is not None and hint in diagnostic.hint


def test_while_is_not_a_keyword():
    # D5.8: `while` can still be a name.
    stmt = first("let while: int = 1")
    assert isinstance(stmt, ast.Let) and stmt.name == "while"


def test_tuple_unpacking_in_for_is_an_error():
    # D6.13
    assert (
        error("for k, v: int in d { }").message == "a `for` loop has one loop variable"
    )


def test_parenthesized_tuple_is_an_error():
    assert "no tuple syntax" in error("let t: Tuple[int, int] = (1, 2)").message


def test_keyword_as_name_is_an_error():
    assert "is a keyword" in error("let match: int = 1").message


def test_syntax_error_has_location():
    diagnostic = error("let x: int = 1\nlet y: int = )")
    assert diagnostic.format().startswith("test.geo:2:14: error:")


def test_match_guards_are_not_supported():
    # D14.7
    assert (
        error("match x {\n    n if n > 1 => { a() }\n}").message
        == "expected `=>`, found `if`"
    )
