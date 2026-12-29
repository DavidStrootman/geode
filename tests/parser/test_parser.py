"""Parser tests: the AST shape and syntax errors (phase 2)."""

import dataclasses

import pytest

from geode.analysis.resolver import is_named
from geode.parser import ast
from tests.helpers import error, parse_module


def first(text: str) -> ast.Stmt:
    return parse_module(text).body[0]


def expr(text: str) -> ast.Expr:
    stmt = first(f"let v: int = {text}")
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
    # D10.19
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
    # D4.20
    stmt = first("if a { x() } else if b { y() } else { z() }")
    assert isinstance(stmt, ast.If) and isinstance(stmt.orelse, ast.If)
    assert isinstance(stmt.orelse.orelse, ast.Block)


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
    assert "can't mix" in error("let x: List[int] = [1, 2: 3]").message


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
    # D14.1, D14.2, D14.4, D14.7
    stmt = first(
        """
        match shape {
            Circle(let r) => { return 1 }
            Rect(let w, h=1.0, let d as depth) => {
                return 2
            }
            _ => { return 3 }
        }
        """
    )
    assert isinstance(stmt, ast.Match) and len(stmt.arms) == 3
    rect = stmt.arms[1].pattern
    assert isinstance(rect, ast.ClassPattern)
    assert [(f.name, type(f.pattern).__name__) for f in rect.fields] == [
        ("w", "CapturePattern"),
        ("h", "LiteralPattern"),
        ("d", "CapturePattern"),
    ]
    capture = rect.fields[2].pattern
    assert isinstance(capture, ast.CapturePattern) and capture.name == "depth"
    assert isinstance(stmt.arms[2].pattern, ast.WildcardPattern)


def test_patterns():
    # D14.4 to D14.6
    stmt = first(
        'match x {\n 1 => { a() }\n -2 => { a() }\n "s" => { a() }\n True => { a() }\n Nothing => { a() }\n'
        " QUIT => { a() }\n pygame.QUIT => { a() }\n let n => { a() }\n _ => { a() }\n}"
    )
    assert isinstance(stmt, ast.Match)
    assert [type(arm.pattern).__name__ for arm in stmt.arms] == [
        "LiteralPattern",
        "LiteralPattern",
        "LiteralPattern",
        "LiteralPattern",
        "NothingPattern",
        "ValuePattern",
        "ValuePattern",
        "CapturePattern",
        "WildcardPattern",
    ]
    second = stmt.arms[1].pattern
    assert isinstance(second, ast.LiteralPattern) and second.value == -2
    dotted = stmt.arms[6].pattern
    assert isinstance(dotted, ast.ValuePattern) and isinstance(
        dotted.value, ast.Attribute
    )


def test_class_patterns_have_no_positional_parts():
    # D14.7
    diagnostic = error("match s {\n    Circle(r) => { a() }\n}")
    assert diagnostic.message == "class patterns match fields by name"


def test_match_arm_body_must_be_a_block():
    assert "is a block" in error("match x {\n    1 => return\n}").message


def test_pattern_binding_with_type_is_an_error():
    # D8.6 (see O50)
    for text in [
        "match s {\n    Circle(let r: float) => { a() }\n}",
        "match s {\n    let n: int => { a() }\n}",
    ]:
        assert error(text).message == "pattern bindings don't have a type"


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


def test_type_test():
    # D10.13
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
    # D4.6, D4.14
    diagnostic = error(text)
    assert "must be on the same line" in diagnostic.message


def test_else_on_next_line_is_an_error():
    # D4.14
    diagnostic = error("if a {\n    b()\n}\nelse {\n    c()\n}")
    assert diagnostic.message == "`else` must be on the same line as the `}` before it"
    assert diagnostic.span is not None and diagnostic.span.line == 4


def test_line_starting_with_operator_is_an_error():
    # D4.18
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
    # D4.19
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
    # D6.12: `print(x = 5)` is a keyword argument.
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
    diagnostic = error("let f: fn(x: int) -> int = fn(x: int) -> int { return x }")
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


def test_comparison_chaining_is_an_error():
    # D10.11
    diagnostic = error("let ok: bool = a < b < c")
    assert diagnostic.message == "comparisons can't be chained"


def test_unary_plus_is_an_error():
    # D10.22
    assert error("let x: int = +1").message == "there's no unary `+` (D10.22)"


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
    # D6.15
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


# -- functions, parameters and function types (D5.10 to D5.17) -------------


def test_function_declaration_and_function_types():
    # D5.3, D5.12
    stmt = first(
        "fn logged(func: fn(x: int) -> int) -> fn(x: int) -> int {\n    return func\n}"
    )
    assert isinstance(stmt, ast.FnDecl)
    func_type = stmt.params[0].type
    assert isinstance(func_type, ast.FnType) and func_type.params[0].name == "x"
    assert isinstance(stmt.ret, ast.FnType)


def test_unnamed_function_type_parameter_is_an_error():
    # D5.12
    diagnostic = error("let f: fn(str) -> Nothing = print")
    assert diagnostic.message == "a function type names every parameter"
    assert (
        diagnostic.hint is not None and "fn(message: str) -> Nothing" in diagnostic.hint
    )


def test_parameter_markers_and_defaults():
    # D5.10, D5.11
    stmt = first(
        "fn clamp(value: float, /, low: float, high: float = 1.0, *, strict: bool = False) -> float {\n    return value\n}"
    )
    assert isinstance(stmt, ast.FnDecl)
    kinds = [(p.name, p.kind) for p in stmt.params]
    assert kinds == [
        ("value", ast.ParamKind.POSITIONAL_ONLY),
        ("low", ast.ParamKind.NORMAL),
        ("high", ast.ParamKind.NORMAL),
        ("strict", ast.ParamKind.KEYWORD_ONLY),
    ]
    assert isinstance(stmt.params[2].default, ast.FloatLit)


def test_function_type_markers_and_defaults():
    # D5.11, D5.17
    stmt = first("let f: fn(a: int, /, b: str = ..., *, c: bool = ...) -> Nothing = g")
    assert isinstance(stmt, ast.Let) and isinstance(stmt.type, ast.FnType)
    params = stmt.type.params
    assert [(p.name, p.kind, p.has_default) for p in params] == [
        ("a", ast.ParamKind.POSITIONAL_ONLY, False),
        ("b", ast.ParamKind.NORMAL, True),
        ("c", ast.ParamKind.KEYWORD_ONLY, True),
    ]


def test_default_in_function_type_must_be_ellipsis():
    assert "`= ...`" in error("let f: fn(a: int = 1) -> int = g").message


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "fn f(*xs: int) -> int {\n    return 1\n}",
            "`*args` and `**kwargs` aren't supported",
        ),
        (
            "fn f(/, a: int) -> int {\n    return 1\n}",
            "`/` must follow at least one parameter",
        ),
        (
            "fn f(a: int, *) -> int {\n    return 1\n}",
            "a `*` must be followed by at least one parameter",
        ),
        (
            "fn f(a: int, *, *, b: int) -> int {\n    return 1\n}",
            "`*` can appear only once",
        ),
    ],
)
def test_parameter_marker_errors(text, message):
    assert error(text).message.startswith(message)


def test_raises_in_return_types():
    # D16.3 to D16.6
    stmt = first(
        "fn f(x: int) -> Config or Nothing or raises ParseError or OSError {\n    return\n}"
    )
    assert isinstance(stmt, ast.FnDecl)
    assert isinstance(stmt.ret, ast.UnionType) and len(stmt.ret.options) == 2
    assert [r.name for r in stmt.raises] == ["ParseError", "OSError"]
    never = first(
        "fn fail() -> NoReturn or raises RuntimeError {\n    raise RuntimeError()\n}"
    )
    assert isinstance(never, ast.FnDecl) and is_named(never.ret, "NoReturn")
    typed = first("let f: fn() -> int or raises ParseError = g")
    assert (
        isinstance(typed, ast.Let)
        and isinstance(typed.type, ast.FnType)
        and len(typed.type.raises) == 1
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "let x: int or raises E = 1",
            "`raises` is only allowed in return types and function types",
        ),
        ("fn f() -> raises E {\n    return\n}", "expected a type"),
        (
            "fn f() -> int or raises E or raises F {\n    return 1\n}",
            "`raises` appears only once",
        ),
    ],
)
def test_raises_errors(text, message):
    assert error(text).message.startswith(message)


# -- use (D18) ---------------------------------------------------------------


def test_use_paths_alias_and_groups():
    # D18.1 to D18.5
    single = first("use geode.std.ops.bit_or as bool_mask")
    assert isinstance(single, ast.Use)
    item = single.items[0]
    assert (
        item.path == ("geode", "std", "ops", "bit_or")
        and item.bound_name == "bool_mask"
    )
    group = first("use geode.std.(\n    self,\n    ops as o,\n    func,\n)")
    assert isinstance(group, ast.Use)
    assert [(i.path, i.bound_name, i.module_only) for i in group.items] == [
        (("geode", "std"), "std", True),
        (("geode", "std", "ops"), "o", False),
        (("geode", "std", "func"), "func", False),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("use a.*", "there are no glob imports"),
        ("use a.()", "a `use` group needs at least one name"),
        ("use a.(b.c)", "an item in a `use` group is a single name"),
        ("import pandas", "`import` isn't used in Geode"),
    ],
)
def test_use_errors(text, message):
    assert error(text).message == message


def test_import_hint():
    # D18.8
    assert (
        error("import pandas").hint
        == "write `use a.b.c`, which binds the last part `c` (D18.1, D18.8)"
    )


# -- try, catch and with (D16) ---------------------------------------------


def test_try_with_catch_clauses():
    # D16.7, D16.8, D16.10
    stmt = first(
        "try {\n    a()\n} catch err: ParseError {\n    b()\n} catch _: ValueError or TypeError {\n    c()\n}"
    )
    assert isinstance(stmt, ast.Try) and len(stmt.catches) == 2
    assert stmt.catches[0].name == "err" and stmt.catches[1].name is None
    assert isinstance(stmt.catches[1].type, ast.UnionType)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("try {\n    a()\n}", "a `try` needs at least one `catch`"),
        (
            "try {\n    a()\n}\ncatch e: ValueError {\n}",
            "`catch` must be on the same line as the `}` before it",
        ),
        ("try {\n    a()\n} catch e {\n}", "a `catch` needs a binding with a type"),
        (
            "try {\n    a()\n} catch e: ValueError {\n} finally {\n}",
            "`finally` isn't part of Geode",
        ),
        ("try {\n    a()\n}\nfinally {\n}", "`finally` isn't part of Geode"),
        (
            "let finally: int = 1",
            "`finally` is a keyword and can't be used as a variable name",
        ),
    ],
)
def test_try_errors(text, message):
    assert error(text).message == message


def test_finally_hint_explains():
    # D16.17
    hint = error("try {\n    a()\n} catch e: ValueError {\n} finally {\n}").hint
    assert hint is not None and "ExitStack" in hint and "with" in hint


def test_with_resources():
    # D16.15, D16.16
    stmt = first(
        'with src: TextIO = open(a), dst: TextIO = open(b, "w") {\n    dst.write(src.read())\n}'
    )
    assert isinstance(stmt, ast.With) and [i.name for i in stmt.items] == ["src", "dst"]
    multi = first(
        "with (\n    conn: Connection = connect(p),\n    _: Lock = lock,\n) {\n    a()\n}"
    )
    assert isinstance(multi, ast.With) and [i.name for i in multi.items] == [
        "conn",
        None,
    ]


def test_with_needs_typed_binding():
    assert error("with f = open(p) {\n}").message == "`f` needs a type"


@pytest.mark.parametrize(
    "text",
    [
        "with f: T = g()\n{\n}",
        "try\n{\n    a()\n} catch e: E {\n}",
        "match x {\n    _ =>\n    { a() }\n}",
    ],
)
def test_brace_on_next_line_for_new_blocks(text):
    # D4.14
    assert "must be on the same line" in error(text).message
