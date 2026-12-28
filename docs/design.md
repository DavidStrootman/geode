# Geode language design

This document records the design decisions for Geode, plus the questions that are still open. The implementation plan at the end has a checkbox for each decision, so you can confirm that everything here is implemented.

Each decision has an ID (for example **D3.2**), which the implementation plan refers to.

- **Status: decided** means you chose it explicitly.
- **Status: assumed** means it was proposed during the discussion and not rejected. Confirm or change these.

---

## 1. Identity

| ID | Decision | Status |
|---|---|---|
| D1.1 | The language is called **Geode**. | decided |
| D1.2 | Source files use the `.geo` extension. | decided |
| D1.3 | The command-line tool is called `geo`, and the Python package is `geode`. | decided |
| D1.4 | Geode aims to be close to Python, with ideas borrowed from Rust, but without a borrow checker. Memory is handled by Python's garbage collector. | decided |

## 2. Architecture

| ID | Decision | Status |
|---|---|---|
| D2.1 | **Phase 1:** a tree-walking interpreter written in Python, so lexing and parsing can be developed in an easy way. | decided |
| D2.2 | **Phase 2:** a compiler that turns Geode into Python AST (`ast` module nodes), which CPython's `compile()` then turns into bytecode. Geode features that Python lacks, such as static typing, live in this compiler. | decided |
| D2.3 | Geode never emits CPython bytecode directly, because the bytecode format changes with every Python minor version. | decided |
| D2.4 | At runtime, Geode values are ordinary Python objects (`int`, `str`, `list`, callables and so on), not wrapper classes. This gives Python interop even in the interpreter and makes the switch to the compiler mostly mechanical. | decided |
| D2.5 | The lexer, parser and AST are shared by the interpreter and the compiler. Only the backend changes. | decided |
| D2.6 | The interpreter is the reference implementation. The compiler's output must match the interpreter's output on the same programs, which is checked with differential tests. | decided |
| D2.7 | Generated Python AST carries line and column numbers from the `.geo` source, so tracebacks point into Geode code. | decided |

## 3. Python interop

The goal is to let users rewrite a Python codebase in Geode one piece at a time.

| ID | Decision | Status |
|---|---|---|
| D3.1 | Geode code can import Python modules, for example `use numpy`. | decided |
| D3.2 | Python code can import `.geo` modules, via an import hook (a `sys.meta_path` finder plus a loader). The loader interprets the file in phase 1 and compiles it in phase 2. | decided |
| D3.3 | The unit of mixing is the module. Mixing Geode and Python inside one file is out of scope. | decided |
| D3.4 | A collection literal passed to a Python function, where no Geode type applies, becomes a Python `list` (see D6.3). | decided |

## 4. Statements, newlines and blocks

| ID | Decision | Status |
|---|---|---|
| D4.1 | Statements end at a newline. | decided |
| D4.2 | Code blocks use braces `{ }`. | decided |
| D4.3 | `;` is an optional separator for putting several statements on one line (`x = 1; y = 2`). It's never required, and a trailing `;` has no effect. | decided |
| D4.4 | A one-statement block may be written on a single line: `if done { x = 1 }`. | decided |
| D4.5 | **Newline rule (Go style):** the lexer inserts a statement terminator after a line that ends in an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the closing `\|` of a partial. The parser never sees raw newlines. | decided |
| D4.6 | As a consequence of D4.5, the opening `{` must be on the same line as `if`, `fn`, `for`, `loop` and so on. An expression that continues onto the next line must end the first line with an operator. | decided |
| D4.7 | Line breaks inside `( )` and `[ ]` are ignored, as in Python, so multi-line calls and collections work without trailing commas. | decided |
| D4.8 | Logical operators are the keywords `and`, `or` and `not`, as in Python. There is no `\|\|` or `&&` token. | decided |
| D4.9 | Line comments start with `//` and run to the end of the line. | decided |
| D4.10 | Line breaks inside an open partial (`f\|` ... `\|`) are ignored, like D4.7. The lexer tracks whether a partial is open; nested partials need parentheses (D9.3), so the next `\|` at the same depth always closes it. | decided |
| D4.11 | Code after a `return` in the same block gives an unreachable-code warning. This catches `return` on its own line followed by the intended value on the next line, which returns absence (D12.9). | decided |
| D4.12 | Block comments use `/* ... */`, in addition to `//`. | decided |
| D4.13 | Block comments nest, as in Rust, so code that already contains a block comment can be commented out. If the file ends inside a block comment, the lexer reports an error that points at the `/*` that was never closed, including a nested one (for example the `/*` in a path like `src/*.geo`). | decided |
| D4.14 | The `{` that opens a block is always on the same line as what it belongs to: `if`, `else`, `for`, `loop`, `fn`, `struct`, `match` and its arms, `try`, `catch` and `with`. `}` and `else` (or `catch`) on separate lines is an error too. This generalises D4.6. | decided |
| D4.15 | The lexer also inserts a terminator at the end of the file when the last token qualifies (D4.5), and `True` and `False` count as literals for D4.5. So the last statement needs no trailing newline. | assumed |
| D4.16 | ~~`else` must be on the same line as the `}` before it.~~ No longer applies: see D4.14. | superseded |
| D4.17 | ~~Every block's `{` must be on the same line as the token before it.~~ No longer applies: see D4.14. | superseded |
| D4.18 | A line that starts with a binary operator or `.` is an error with a hint to end the previous line with the operator instead (D4.6). A `{` that starts a line on its own opens a bare block (D4.21), so D4.14 doesn't apply to it. | assumed |
| D4.19 | `;` inside `( )`, `[ ]` or a partial is a syntax error, since statements can't appear there. | assumed |
| D4.20 | An `if` chain is written `else if cond { ... }`; there's no `elif` (it gives an error with a hint). One spelling, as in the examples. | assumed |
| D4.21 | A bare block `{ ... }` is a statement with its own scope (D5.2). | assumed |
| D4.22 | `break` and `continue` apply to the innermost `for` or `loop`; there are no labels. Outside a loop they're an error. A `break` inside a `match`, `try` or `with` inside a loop leaves the loop (a `with` still closes its resources first). | assumed |
| D4.23 | Only a call can be used as an expression statement: `x + 1` on its own line is an error ("this expression has no effect"). Strict, and it catches an expression broken across lines the wrong way. | assumed |

## 5. Functions and returns

| ID | Decision | Status |
|---|---|---|
| D5.1 | Functions always return through an explicit `return`. There are no implicit returns from a function's last expression. | decided |
| D5.2 | `if`, `match` and blocks are statements. They don't produce values (`let g: str = if ...` is an error). A value chosen with statements comes from a function (D6.10). | decided |
| D5.3 | Functions are declared with `fn`: `fn grade(score: int) -> str { ... }`. Function types are written `fn(x: int) -> int` (D5.12). | decided |
| D5.4 | There are no closures: no anonymous function literals and no implicit capture. A function sees only its parameters and module-level names. | decided |
| D5.5 | State that a callback needs is passed in with a partial: a named function takes it as a parameter, and a partial binds it (`filter(above\|threshold\|, xs)`). | decided |
| D5.6 | Nested functions aren't allowed for now. They may be allowed later, without capture. | decided |
| D5.7 | Every path through a function ends in an explicit `return`, including in a function with return type `Nothing`, which uses a bare `return`. The `return` doesn't have to be the last statement: an `if`/`else` or a `match` whose branches all return also counts. Because a function can return early, this keeps every exit visible. A function that can reach its end without returning is an error. `NoReturn` functions are the exception: they never end normally (D12.11). | decided |
| D5.8 | There are two loops: `for` over an iterable and `loop` for an endless loop that ends with `break`. There's no `while`. A `for` loop runs once per element, and only `loop` signals an open-ended number of passes, which makes loop lengths easier to reason about. | decided |
| D5.9 | Checking D5.7 needs a flow analysis: `if` without `else` doesn't cover every path, a `match` covers every path only when it is exhaustive, and a call to a `NoReturn` function ends its path. | decided |
| D5.10 | Parameters may have default values, as in Python: `fn greet(name: str, greeting: str = "Hello") -> Nothing`. Parameters with defaults come after those without. | decided |
| D5.11 | Parameters follow Python's `/` and `*` markers, in declarations and in function types: parameters before `/` are positional-only, parameters after `*` are keyword-only, and the others can be passed either way. `fn f(a: int, /, b: int, *, c: int)`. | decided |
| D5.12 | A function type names every parameter, like a declaration: `fn(message: str) -> Nothing`, and a struct constructor is `fn(*, x: float, y: float) -> Point`. An unnamed parameter (`fn(str) -> Nothing`) is an error. | decided |
| D5.13 | A default value must be immutable: a number, string, `bool`, a `Tuple` of these, or the sentinel `MISSING` (D5.14). A list, set or mapping literal, a struct or any call as a default is an error. | decided |
| D5.14 | For a default that needs a mutable value, the parameter's default is the sentinel constant `MISSING`, of type `Missing`, and the function replaces it with a guard at its start: `fn add(item: int, items: List[int] or Missing = MISSING) -> List[int] { if items is Missing { items = [] } ... }`. `MISSING` may only be used as a default value and in that guard. | decided |
| D5.15 | An `MISSING` parameter must be replaced before it's used: every path must assign it a real value before the parameter is used for anything other than the `is Missing` test, otherwise it's an error. The guard doesn't have to be the first statement. The check uses the same path analysis as D5.9, and the type checker later enforces it through the type `List[int] or Missing`, as with `or Nothing` (D12.6). | decided |
| D5.16 | The sentinel is named `MISSING`, of type `Missing`, as in Python's `dataclasses.MISSING`. | decided |
| D5.17 | In a function type, `= ...` marks a parameter that has a default value without giving the value: `fn(name: str, greeting: str = ...) -> Nothing`. `...` is a token used only here. | decided |
| D5.18 | Compatibility: a function with extra parameters that have defaults also fits a function type that leaves them out, so `greet` fits both `fn(name: str, greeting: str = ...) -> Nothing` and `fn(name: str) -> Nothing`. | decided |
| D5.19 | At runtime, `MISSING` is poisoned: any use other than the `is Missing` test (attribute access, operators, iteration, passing it on) raises a clear error such as "`items` is still `MISSING`: replace it in a guard before using it". This catches cases the static check can't see. | decided |
| D5.20 | ~~Parameters have no default values for now.~~ No longer applies: see D5.10. | superseded |
| D5.21 | ~~Geode functions can be called with keyword arguments by parameter name.~~ No longer applies: see D5.11. | superseded |
| D5.22 | There are no `*args` and `**kwargs`, in declarations or at call sites; the bare `*` marker of D5.11 is the only `*` in a parameter list. Python functions that take variadic arguments can still be called with several arguments. | assumed |
| D5.23 | Every `fn` inside a `struct` is a method and takes `self` first; there are no static methods yet. `self` can't be reassigned. | assumed |
| D5.24 | Return statements are checked against the return type before running: `return value` in a `-> Nothing` function, a bare `return` when the return type has no `Nothing` (D12.9), and any `return` in a `NoReturn` function are errors. | assumed |
| D5.25 | Until the type checker exists, the flow analysis (D5.9) recognizes a call to a `NoReturn` function only when it's a statement that calls, by plain name, a module-level `fn` declared `-> NoReturn` (with or without `raises`) or the builtin `assert_never`. Imported functions aren't recognized yet. | assumed |
| D5.26 | A `loop` with no `break` for it ends its path for D5.7: it can only be left through `return` or `raise`. For the same check, a `try` ends its path when its block and every `catch` block do, and a `with` when its block does. | assumed |
| D5.27 | `fn`, `struct`, `type` and `use` appear only at module level (methods are the only functions inside a struct). `fn`, `struct` and `type` are hoisted, so they can be used above their declaration. `let`, `const` and `use` must come before their first use in top-level code; a function that reads a module-level variable that isn't initialized yet gets a runtime error. | assumed |
| D5.28 | `MISSING` and its type `Missing` are part of the language, like `Nothing`: they need no `use`. At runtime `MISSING` is a single poisoned object (D5.19). | assumed |
| D5.29 | `MISSING` is only allowed as a parameter default. Struct fields don't need it, because a field default is evaluated again for every struct (D15.17). | assumed |
| D5.30 | A default is a literal: a number (also negative), a string, `True`, `False`, a `Tuple` literal of these (`= [0, 0]` for a `Tuple` parameter) or `MISSING`. A name, even of a `const`, isn't allowed (D5.13). | assumed |
| D5.31 | Before the type checker exists, the D5.15 check knows that a parameter is replaced after `if p is Missing { p = ... }`, inside `if p is not Missing { ... }`, and after `if p is Missing { return }` (or `raise`). Any other read of the parameter while it may still be `MISSING` is an error. | assumed |
| D5.32 | Calls to Geode functions and structs that are known before running (by plain name, at module level) are checked for unknown keyword arguments (D6.13), missing arguments, too many positional arguments, and keyword use of positional-only parameters. Other calls are checked when they run. | assumed |

## 6. Assignment

| ID | Decision | Status |
|---|---|---|
| D6.1 | Assignment is a statement. It can never appear inside an expression. | decided |
| D6.2 | There is no chained assignment (`a = b = 0`). | decided |
| D6.3 | There is no assignment in conditions and no walrus operator (`if line = read()`, `if (n := ...)`). | decided |
| D6.4 | An `=` in an expression position is a parse error, with a hint such as "assignment isn't allowed here; did you mean `==`?". The one exception is a keyword argument in a call (D6.12). | decided |
| D6.5 | ~~Assignments are allowed inside blocks used as values.~~ No longer applies: blocks don't produce values (D5.2). | superseded |
| D6.6 | Compound assignment (`+=`, `-=` and so on) exists as a statement, like plain assignment. | decided |
| D6.7 | ~~The compiler adds `nonlocal` when a closure assigns to an outer variable.~~ No longer applies: there are no closures (D5.4). | superseded |
| D6.11 | ~~Closures may reassign variables of the enclosing function.~~ No longer applies: there are no closures (D5.4). Shared state goes through a mutable object or return values. | superseded |
| D6.12 | Inside a call's argument list, `name=value` is a keyword argument: `print(x = 5)` passes `x` to `print`; it never assigns. | decided |
| D6.13 | A keyword argument the called function doesn't take is an error. For a Geode function it's reported before the program runs; for a Python function it's reported at the call, from Python's own `TypeError`. | decided |
| D6.8 | A declaration may leave out its initializer only when its type includes `or Nothing`. The variable then starts absent (`let cached: str or Nothing`). | decided |
| D6.9 | There is no deferred initialization: `let label: str` without a value is an error, so a variable can never be read before it is written. | decided |
| D6.10 | The idiomatic way to choose a value with statements is a function that returns it: `let label: str = pick_label(big)`. | decided |
| D6.14 | An assignment target is a declared variable, an attribute (`p.x = 1.0`) or an index (`xs[0] = 1`). Assigning to an undeclared name is an error that suggests `let`. | assumed |
| D6.15 | There's no tuple unpacking (`a, b = pair`, `for k, v in ...`) for now; use indexing or a `match`. Typed unpacking syntax isn't designed, and every loop variable needs one written type (D8.5). | assumed |
| D6.16 | A function can read module-level variables (D5.4) but can't reassign them; mutating the object they refer to is fine. This follows the note in D6.11 that shared state goes through a mutable object or return values, and avoids Python's `global`. | assumed |
| D6.17 | `const` always needs an initializer, even for an `or Nothing` type, since it could never get a value later. | assumed |

## 7. Collections

| ID | Decision | Status |
|---|---|---|
| D7.1 | Every collection literal uses one delimiter: `[ ]`. That covers lists, sets, tuples and mappings. | decided |
| D7.2 | The declared type of the variable, parameter or return decides what the literal becomes: `let s: Set[int] = [1, 2, 3]`. | decided |
| D7.3 | The default collection is `List`. Users opt in to stricter collections (`Set`, `Tuple` and so on) through the type. | decided |
| D7.4 | Mappings use the same brackets: `["a": 1, "b": 2]`. An empty mapping is `[:]`. | decided |
| D7.5 | `[ ]` is also used for indexing (`xs[0]`) and type parameters (`List[int]`). The parser tells them apart by position, as Python does. | decided |
| D7.6 | **Compiler note:** each literal becomes `ast.List`, `ast.Set`, `ast.Tuple` or `ast.Dict`, depending on its type. | decided |
| D7.7 | The declared type reaches a collection literal (D7.2) in: `let` and `const`, assignment to a declared variable or a struct field, arguments to Geode functions and to struct constructors (and partials of them, by parameter or field), `return`, struct field defaults, `with` resources and elements of a typed literal (`List[Set[int]]`). | assumed |
| D7.8 | Where no declared type is known, a literal becomes a `list` or a `dict`: arguments to Python functions (D3.4), index assignment (`d["k"] = [1]`) and expression statements. | assumed |
| D7.9 | For a union such as `List[int] or Nothing`, the one collection type in the union decides. If there are several (`List[int] or Set[int]`), the literal is an error rather than silently picking one. | assumed |
| D7.10 | `[]` where a `Dict` is expected is an error that suggests `[:]` (D7.4), and a mapping literal where a `List`, `Set` or `Tuple` is expected is an error. | assumed |

## 8. Types

| ID | Decision | Status |
|---|---|---|
| D8.1 | Types must always be written: on every variable declaration, every parameter and every return. This applies even before a type checker exists. | decided |
| D8.2 | Until the type checker exists, the interpreter reads the annotations at runtime to build the right collection (D7.2). | decided |
| D8.3 | Type checking (whether the types are actually correct) comes later, as part of the compiler work (D2.2). | decided |
| D8.4 | Type unions are written with the keyword `or`: `int or str`, `str or Nothing`. `\|` is not used in types. | decided |
| D8.5 | Loop variables always have a written type: `for s: int in scores`. | decided |
| D8.6 | Pattern bindings never have a written type; the pattern already names it (`Circle(r)` gets `r`'s type from `Circle`). Writing one is an error. | decided |
| D8.7 | Until the type checker exists, the interpreter checks each loop element against the loop variable's type. This matters most when looping over Python objects. | decided |
| D8.8 | The builtin type names are `int`, `float`, `str`, `bool`, `List[T]`, `Set[T]`, `Tuple[A, B, ...]`, `Dict[K, V]`, `Iterable[T]`, `Any`, `Nothing`, `Never`, `NoReturn` and `Missing`. Structs, type aliases, function types and any Python class (`pd.DataFrame`, `use builtins.bytes`) are types too. | assumed |
| D8.9 | The lowercase `list`, `set`, `tuple` and `dict` are conversion functions (`list(filter(...))`), not types: `let xs: list = ...` is an error that suggests `List`. One spelling per type. | assumed |
| D8.10 | `bool` isn't accepted where an `int` or `float` is declared, but `int` is accepted for `float`, everywhere a type is checked (the same rule D15.12 gives for struct fields): `let x: int = True` is an error, `let y: float = 2` is fine. | assumed |
| D8.11 | `Any` accepts every value except absence; `Any or Nothing` accepts everything. This keeps D12.5 even for untyped Python values. | assumed |
| D8.12 | Until the type checker exists, the interpreter checks every binding against its type: `let` and `const`, assignment to a declared variable, struct fields (at creation and on assignment), parameters, return values, loop variables (D8.7), `catch` bindings and `with` bindings. | assumed |
| D8.13 | Runtime type checks are deep for collections: `List[int]` checks every element, `Dict[K, V]` every key and value, `Tuple[A, B]` the length and each item. `Iterable[T]` only checks that the value is iterable, since checking would consume it. | assumed |
| D8.14 | `type Name = ...` accepts any type, not only a union of structs: `type Id = int or str`. D15.7 is one use of it. | assumed |
| D8.15 | Parentheses group a type: `(int or str)`. Needed after `is`, where `or` would be ambiguous (D10.24). | assumed |
| D8.16 | At runtime a function type only checks that the value is callable, and a Python class is checked with `isinstance`; parameter types of a callable aren't visible at runtime. | assumed |
| D8.17 | Classes from Python's `typing` module (`use typing.TextIO`, `typing.BinaryIO`) only describe a value for the type checker; at runtime they only check that the value isn't absent. `open()` returns an `io.TextIOWrapper`, which isn't an instance of `typing.TextIO`. | assumed |

## 9. Partial application

| ID | Decision | Status |
|---|---|---|
| D9.1 | `f\|x\|` creates a partial: `x` is bound and `f` is called later. `f\|x\|()` calls it, and `f\|x\|(y)` calls `f(x, y)`. | decided |
| D9.2 | `f\|\|` is an error, because it's the same as `f`. | decided |
| D9.3 | Nested partials must be in parentheses, as in `f\|(g\|y\|)\|`. Inside a partial's arguments, the next `\|` always closes the list. | decided |
| D9.4 | Nested partials trigger a warning that strongly discourages them. | decided |
| D9.5 | A partial's arguments are evaluated when the partial is created, not when it is called, as `functools.partial` does. | decided |
| D9.6 | **Compiler note:** `f\|x\|` becomes `functools.partial(f, x)`. | decided |
| D9.7 | Partials accept keyword arguments: `f\|x, key=1\|`, `Point\|x=0.0\|`. | decided |
| D9.8 | Passing a keyword at call time that the partial already bound is an error (`Point\|y=0.0\|(x=2.0, y=5.0)`). Python's `functools.partial` would silently replace it, so the compiler wraps the partial in a check. | decided |
| D9.9 | A partial has a function type, written Rust style: `log\|"warn"\|` has type `fn(message: str) -> Nothing`. There's no separate `Partial` type. | decided |
| D9.10 | ~~In a function type, a named parameter is a keyword parameter and an unnamed one is positional.~~ No longer applies: see D5.11, D5.12. | superseded |
| D9.11 | At runtime a partial is a subclass of `functools.partial` that also enforces D9.8, so the check holds when Python code calls a Geode partial too. | assumed |

## 10. Operators and the standard library

| ID | Decision | Status |
|---|---|---|
| D10.1 | `\|` is not an operator in expressions. It's used only for partials (D9). | decided |
| D10.2 | Python's `__or__` (bitwise or, set union, dict merge, pandas masks) is reached through stdlib functions instead. | decided |
| D10.3 | The stdlib lives in the `geode.std` namespace, the same name in Geode and in Python, so it can't be mistaken for a Python package. Example: `use geode.std.ops.bit_or as bool_mask`. | decided |
| D10.4 | Stdlib functions are named after what they do (`bit_or`, `bit_and`, `union`), not after the character. | decided |
| D10.5 | There are variadic helpers for combining several conditions: `any_of(a, b, c)` and `all_of(a, b, c)`, built from `functools.reduce` and `operator.or_`/`operator.and_`. | decided |
| D10.6 | The stdlib source lives in `src/geode/std/`, so the folder matches the import name. It can be written in Python first and ported to Geode later. | decided |
| D10.7 | **Compiler note:** later, the compiler may replace calls to known stdlib operators with the operator itself (`ast.BinOp(op=ast.BitOr())`). | decided |
| D10.8 | The other bitwise operators stay: `&`, `^`, `~`, `<<` and `>>`. Only `\|` is removed (D10.1), so bitwise or goes through `geode.std.ops.bit_or`. | decided |
| D10.9 | Common short functions that would otherwise be lambdas live in a helper module of `geode.std`, like Python's `operator` and `functools`: operator functions (`mul`, `add`, ...), attribute and item getters, and similar. Module names are chosen when the stdlib is built. | decided |
| D10.10 | There's no `//` floor division operator, because `//` starts a comment (D4.9). Floor division is a stdlib function: `geode.std.ops.floor_div(a, b)`. | decided |
| D10.11 | Comparisons can't be chained: `a < b < c` is an error with the hint "write `a < b and b < c`". | decided |
| D10.12 | Conditions need a real `bool`: `if`, `and`, `or` and `not` don't accept other values, so there's no truthiness. Other values are converted explicitly: `if bool(items) { ... }`. | decided |
| D10.13 | `is` is only a type test: `x is Circle`, `x is not int`, `line is Nothing`, `items is Missing`. The right side must be a type; `x is y` with a value on the right is an error. | decided |
| D10.14 | Python's identity test ("the same object") isn't an operator. It's a stdlib function: `geode.std.same(a, b)`. | decided |
| D10.15 | `==` and `!=` are strict. Comparing values of incompatible types is an error (before running where the types are written, otherwise at runtime), not `False`: `1 == "1"` is an error. An `int` compares with a `float` (`1 == 1.0` is `True`), the same exception as D15.12; a `bool` doesn't compare with an `int` (`True == 1` is an error). Making the mismatch an error forces code that wants to compare different types to say how, with its own function or method.  | decided |
| D10.16 | Collections compare element by element, and both sides must be the same kind of collection: `[1, 2] == [1, 2]` for two `List`s, while a `List` compared with a `Tuple` is an error. | decided |
| D10.17 | Python objects keep their own `__eq__`. Where it doesn't return a `bool` (numpy, pandas), the result can be stored (`let mask: pd.Series = df["age"] == 65`) but not used as a condition (D10.12). | decided |
| D10.18 | **Compiler note:** `x is T` becomes `isinstance(x, T)`; `x is Nothing` becomes `x is None` and `x is Missing` becomes `x is MISSING`; `same(a, b)` becomes `a is b`. | decided |
| D10.19 | Operator precedence, from lowest to highest: `or`; `and`; `not`; comparisons (`==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`, `is`, `is not`); `^`; `&`; `<<` and `>>`; `+` and `-`; `*`, `/` and `%`; unary `-` and `~`; `**` (right-associative); postfix forms (call, index, attribute, partial). This is Python's order without `\|`. | assumed |
| D10.20 | ~~Comparisons can't be chained.~~ No longer applies: see D10.11. | superseded |
| D10.21 | ~~There's no floor-division operator; floor division is `geode.std.ops.floor_div`.~~ No longer applies: see D10.10. | superseded |
| D10.22 | There's no unary `+`. | assumed |
| D10.23 | ~~The operands of `and`, `or` and `not` must be `bool`.~~ No longer applies: see D10.12. | superseded |
| D10.24 | The right side of `is` is a single type, because `or` would be ambiguous (`x is int or y`): a union needs parentheses, `x is (int or str)`, or an alias. `and` and `or` short-circuit, and their result is a `bool`. | assumed |
| D10.25 | ~~`==` is Python's equality.~~ No longer applies: see D10.15 to D10.17. | superseded |
| D10.26 | ~~`is` is a type test; identity is `geode.std.ops.same`.~~ No longer applies: see D10.13, D10.14. | superseded |
| D10.27 | Indexing supports Python's slices (`xs[1:3]`, `xs[::2]`) and several indexes (`grid[i, j]`, an index with a tuple), needed for numpy and pandas. | assumed |
| D10.28 | ~~`name=value` inside call parentheses is a keyword argument.~~ No longer applies: see D6.12. | superseded |
| D10.29 | The stdlib modules are `geode.std` itself (`same`), `geode.std.ops` (operator functions such as `add`, `mul`, `floor_div`, `bit_or`, `bit_and`, `union`, `any_of`, `all_of`, and the getters `attrgetter`, `itemgetter`, `methodcaller`), `geode.std.func` (`reduce`, `identity`, `compose`) and `geode.std.nothing` (D12.14 to D12.16). They mirror Python's `operator` and `functools`. | assumed |
| D10.30 | Absence compares only with absence: `x == "a"` where `x` is absent is an error under D10.15, so an optional value is tested with `is Nothing` first. | assumed |
| D10.31 | Which types are compatible for D10.15: numbers (`int` and `float`) with each other; `bool` with `bool`; `str` with `str`; two collections of the same kind (`List`, `Tuple`, `Set`, `Dict`), compared element by element for lists and tuples, by keys and values for mappings, and with Python's set equality for sets; two structs of exactly the same type (D15.19). Any other Python object keeps its own `__eq__` (D10.17), also against Geode values. | assumed |
| D10.32 | Before running, D10.15 is checked where both sides have a known kind: literals, and variables and parameters with a written builtin or struct type. Everything else is checked when the comparison runs. | assumed |
| D10.33 | `x is y` where `y` is a value is an error whose hint points to `geode.std.same(x, y)` (D10.13, D10.14). | assumed |

## 11. Tooling and diagnostics

| ID | Decision | Status |
|---|---|---|
| D11.1 | Tooling warnings include duplicate elements in a `Set` literal, nested partials (D9.4) and unreachable code after `return` (D4.11). | decided |
| D11.2 | The project uses uv, Python 3.14, ruff for linting and formatting, and ty for type checking. | decided |
| D11.3 | Examples live in `examples/` at the repository root, not in `src/`. | decided |
| D11.4 | Diagnostics are printed as `file:line:column: error: message` (or `warning:`), followed by the source line with a `^` marker and an optional `hint:` line, like rustc and gcc. | assumed |
| D11.5 | The lexer and the parser stop at the first error. The checks after parsing (names, scopes, flow, structs, errors) report every error they find. Error recovery in the parser can come later. | assumed |
| D11.6 | Warnings don't stop a program. `geo` prints them to standard error; when Python imports a `.geo` module they are Python `warnings`. | assumed |
| D11.7 | The unreachable-code warning (D4.11) is also given after `break`, `continue`, `raise`, an endless `loop`, and a statement whose paths all end (an `if`/`else` that returns in both branches). | assumed |
| D11.8 | The nested-partial warning (D9.4) is given for a partial inside another partial's arguments (`f\|(g\|y\|)\|`), the case D9.3 needs parentheses for. A partial of a partial (`(f\|x\|)\|y\|`) isn't warned about. | assumed |
| D11.9 | Duplicate keys in a mapping literal give a warning, like duplicate `Set` elements (D11.1), since Python keeps only the last value. | assumed |
| D11.10 | Words from other languages get an error with a hint: `while`, `elif`, `def`, `class`, `lambda`, `except`, `None`, `null`, `nil`, `&&`, `\|\|` and `!` (for example "there's no `while`; use `for` or `loop`"). | assumed |

## 12. Absence (`Nothing`) and the bottom type (`Never`)

| Type | How many values it has | Meaning | Where it's written |
|---|---|---|---|
| `Nothing` | One: absence (Python's `None` at runtime) | "There's no value here" | `T or Nothing`, `-> Nothing` |
| `Never` | Zero | "This can't happen" | Parameters, exhaustiveness checks |
| `NoReturn` | Zero (the same type as `Never`) | "This function doesn't finish" | Return types only |

| ID | Decision | Status |
|---|---|---|
| D12.1 | `Nothing` is the type of absence. It has exactly one value, but that value has no literal: `Nothing` can only be written as a type. Absence comes from a bare `return` (D12.9), an `or Nothing` declaration without an initializer (D6.8), or Python returning `None`. | decided |
| D12.2 | Geode has no `None` literal. | decided |
| D12.3 | A value that may be absent says so in its type: `str or Nothing` (D8.4). | decided |
| D12.4 | A function that returns no value has the return type `Nothing` (`fn log(...) -> Nothing`). | decided |
| D12.5 | At runtime, absence is Python's `None` (D2.4). Binding a `None` to a type without `or Nothing` is an error: at runtime in the interpreter, and at check time once the type checker exists. | decided |
| D12.6 | A value from Python that may be `None` needs a default or an accepted error before it can be used as a non-optional value. | decided |
| D12.7 | Passing `None` into Python (`sorted(key=None)` and so on) goes through the stdlib, not a literal. | decided |
| D12.8 | Testing for absence uses a type test: `if x is Nothing { ... }` (D10.13). | decided |
| D12.9 | A bare `return` in a function returning `T or Nothing` (or `Nothing`) returns absence. | decided |
| D12.10 | `Never` is the bottom type: a type with no values. It's used where a value can't exist, for example a parameter that proves a `match` is exhaustive (like Python's `assert_never`). | decided |
| D12.11 | `NoReturn` is the return type of a function that never ends normally: it always raises or loops forever. | decided |
| D12.12 | `NoReturn` is only allowed as a return type, and `-> Never` is an error (use `-> NoReturn`), so each name has one job. A `raises` part is the exception (D16.5). | decided |
| D12.13 | A `NoReturn` function that returns is an error: at runtime in the interpreter, and at check time once the type checker exists. | decided |
| D12.14 | `None` is passed into Python (D12.7) with `geode.std.nothing.none`, a constant holding `None`: `use geode.std.nothing.none`, then `sorted(xs, key=none)`. | assumed |
| D12.15 | A variable is made absent by assigning `geode.std.nothing.none`; there's no `clear` statement. | assumed |
| D12.16 | The default and the accept-the-error forms are functions, not syntax: `or_else(value, fallback)` and `expect(value, "message")` in `geode.std.nothing`. There's no `??` or `.expect()` method yet. | assumed |
| D12.17 | When absence reaches a binding whose type has no `Nothing` (D12.5), the error names the fix: "absence (`Nothing`) can't be stored in `x: str`", with the hint "declare it as `str or Nothing`". | assumed |

## 13. Variables and scope

| ID | Decision | Status |
|---|---|---|
| D13.1 | Variables are declared with `let`: `let count: int = 0`. The keyword may still change. | decided |
| D13.2 | Variables are mutable by default: a declared variable can be reassigned (`count = 1`). | decided |
| D13.3 | `const` declares a variable that can't be reassigned. The object it refers to stays mutable (`const xs: List[int] = [1]` followed by `xs.append(2)` is fine). | decided |
| D13.4 | Inside a function, no name may be declared twice and nothing may be shadowed. This covers parameters, locals, loop variables, and pattern bindings. | decided |
| D13.5 | Sibling blocks may reuse a name, because their scopes don't overlap (`if a { let x ... } else { let x ... }`, two loops that both use `s`). | decided |
| D13.6 | Module-level names and builtins may be shadowed for now. To be revisited when module exports are designed (O16). | decided |
| D13.7 | Using a variable after the block that declared it is an error. A variable exists only inside its own block. | decided |
| D13.8 | Two functions with the same name in one module is an error (no overloading). | decided |
| D13.9 | **Compiler note:** because nothing is shadowed inside a function, Geode locals map straight onto Python locals without renaming, and sibling blocks share one Python variable. **Exception:** a local that shadows a module-level name or a builtin (allowed by D13.6) is renamed, for example `count` to `count_1`. Python treats a name assigned anywhere in a function as local to the whole function, so without renaming, earlier reads of the module-level name or builtin would fail with `UnboundLocalError`. | decided |
| D13.10 | ~~A loop variable captured by a closure gets a fresh binding on every pass.~~ No longer applies: there are no closures (D5.4), and partials evaluate their arguments right away (D9.5), so `callbacks.append(print\|i\|)` stores the current `i`. | superseded |
| D13.11 | Loop variables are `const`: reassigning one inside the loop body is an error. | decided |
| D13.12 | Code in top-level blocks (an `if`, `for`, `loop`, `match`, `try` or `with` at module level) follows D13.4 too: it can't redeclare a name of an enclosing block or of the module, but sibling blocks may reuse names (D13.5). | assumed |
| D13.13 | Names are resolved by position, not per function: inside a function, a read of a module-level name before a local with the same name is declared still sees the module-level name (as D13.9 requires of the compiler). | assumed |

## 14. Pattern matching

| ID | Decision | Status |
|---|---|---|
| D14.1 | `match` uses Rust-style arms: `Pattern => { ... }`. | decided |
| D14.2 | `match` is a statement (D5.2), so each arm's body is a block. Arms are separated by line breaks, without commas. A one-statement arm fits on one line (D4.4): `Circle(r) => { return 3.14 * r * r }`. | decided |
| D14.3 | **Compiler note:** `match` lowers to Python's `match` statement. | decided |
| D14.4 | The patterns are: wildcard `_`, capture `name`, literals (numbers, negative numbers, strings, `True`, `False`), `Nothing`, and class patterns `Circle(r)`, `Point(x, y)`, `Point(x=0.0, y=py)` and `Circle()`. Positional sub-patterns follow the field order (D15.6). Literal patterns follow D10.15: `1` doesn't match `True`. | assumed |
| D14.5 | A bare name in a pattern is always a capture, except `_` and `Nothing`. A bare struct or type name (`Circle =>`) is an error that suggests `Circle()`, which avoids Python's silent-capture trap. | assumed |
| D14.6 | A builtin type in a class pattern matches the type and binds the whole value, as in Python: `int(n)`. Following D8.10, `int()` doesn't match `True`. | assumed |
| D14.7 | There are no guards (`if` in an arm) and no or-patterns yet. | assumed |
| D14.8 | Until the type checker exists, a `match` counts as exhaustive for D5.9 when an arm is a capture or `_`, or when the subject is a variable whose written type is a union of structs or classes (also through a `type` alias, and including a `catch` binding, D16.9), `bool`, or `T or Nothing`, and the arms cover every case with sub-patterns that are all captures or `_`. | assumed |
| D14.9 | A value that no arm matches is a runtime error; Python would silently do nothing. | assumed |

## 15. Structs

| ID | Decision | Status |
|---|---|---|
| D15.1 | Data types are declared with `struct`. | decided |
| D15.2 | Fields are declared one per line with a type and an optional default (`y: float = 0.0`), following D4.1 and D8.1. | decided |
| D15.3 | A struct is created with a call and keyword arguments only: `Point(x=1.0, y=2.0)`. Positional arguments are an error. | decided |
| D15.4 | Methods are declared inside the struct with `fn`. Their first parameter is `self`, which has no written type (an exception to D8.1, since its type is the struct). | decided |
| D15.5 | Fields are mutable by default. | decided |
| D15.6 | Patterns may still match fields by position, in declaration order: `Point(x, y) => { ... }`. Only construction is keyword-only. | decided |
| D15.7 | A type with variants is a union of structs, declared with `type`: `type Shape = Circle or Rect`. Each variant is an ordinary struct and a type of its own. | decided |
| D15.8 | There's no shared behaviour on unions for now: a union has no methods of its own. Code that works on every variant is a function with a `match`. | decided |
| D15.9 | Single inheritance: a struct may extend one base, which is either a Python class or another struct. There's no multiple inheritance. | decided |
| D15.10 | A base is written with `extends`: `struct Admin extends User { ... }`. | decided |
| D15.11 | Structs are strict about data types: creating a struct or assigning a field checks the value against the field's declared type, and a mismatch is an error. Values are never converted: `Point(x="1.0")` is an error, not `1.0`. | decided |
| D15.12 | Strictness details: `bool` isn't accepted for an `int` or `float` field, even though Python treats `bool` as an `int`; `int` is accepted for a `float` field; collection fields are checked element by element (`List[int]`, `Dict[str, int]`). | decided |
| D15.13 | A struct may redefine a method of its base (overriding). The base's version is called with `super()`, as in Python. | decided |
| D15.14 | Structs are real Python classes at runtime, in the interpreter too, with `__annotations__` holding real Python types, so Python libraries that inspect classes work with them. | decided |
| D15.19 | Structs compare their fields by default: two `Point`s are equal when all their fields are equal. Comparing two different struct types, including a struct with its base or a struct extending it (`Point` with `Point3D`), is an error under D10.15. | decided |
| D15.20 | A struct may replace the default comparison with its own `__eq__` method, which takes the same struct type and returns `bool`: `fn __eq__(self, other: Point) -> bool`. `!=` follows from it automatically. Because D10.15 is checked first, the method only receives structs of its own type. | decided |
| D15.21 | Methods that implement operators and Python protocols use Python's own names (`__eq__`, `__enter__`, `__iter__`, ...), so they need no translation for interop. | decided |
| D15.22 | For now only `__eq__` may be defined. Any other double-underscore method is an error that says it isn't supported yet. More are added when needed (for example `__enter__`/`__exit__` for structs used with `with`, or `__hash__` together with O21). | decided |
| D15.15 | There are no `const` fields and no frozen structs for now: all fields are mutable (D15.5), and structs aren't hashable, so they can't go in a `Set` or be mapping keys (see O21). | assumed |
| D15.16 | At runtime a struct is a Python `@dataclass(kw_only=True)` with `__match_args__` in field order, so it fits D15.14 (see O23). Its generated `__eq__` follows D15.19 and D10.31; for Python callers, comparing with a different type returns `NotImplemented` instead of raising. Assigning a field checks its type (D15.11), and assigning an unknown field is an error. | assumed |
| D15.17 | A field default is evaluated again for every new struct, so `tags: List[str] = []` never shares one list between structs. Defaults may only use module-level names. | assumed |
| D15.18 | A struct that extends another struct inherits its fields (base fields first, for D15.6) and methods, and may not redeclare a base field. A struct that extends a Python class calls the class's `__init__()` without arguments after setting its fields. A struct whose base comes from `use` is created when top-level code reaches its declaration, because the `use` must run first. `super()` works only inside methods. | assumed |
| D15.23 | A struct's own `__eq__` (D15.20) is checked before running: exactly one parameter after `self`, typed with the struct itself, and the return type `bool`. | assumed |
| D15.24 | A struct gets the field-by-field `__eq__` of D15.19 only when neither it nor a struct it extends defines its own `__eq__`; otherwise the inherited method is used, as in Python. | assumed |

## 16. Errors

| ID | Decision | Status |
|---|---|---|
| D16.1 | Errors are Python exceptions. `raise` raises one, and it propagates up through the callers until something catches it; if nothing does, the program stops with that error. There's no `Result` type and no `?` operator. | decided |
| D16.2 | An error type is a struct that extends a Python exception class (`struct ParseError extends Exception { ... }`, D15.9) or a Python exception class itself. | decided |
| D16.3 | A function lists the errors it raises itself in its return type, after `raises`: `fn parse_age(text: str) -> int or raises ParseError`. Only errors raised by the function's own `raise` statements must be listed, including re-raises (D16.11). Errors that propagate from calls, or from operations such as `xs[i]`, don't need to be listed, because handling every possible exception would need far too many cases. | decided |
| D16.4 | `raises` appears once, at the end of the return type, and every type after it is an error: `-> Config or Nothing or raises ParseError or IoError`. A non-error type after `raises` is an error. `raises` is only allowed in return types and function types. | decided |
| D16.5 | A `NoReturn` function may have a `raises` part (`-> NoReturn or raises RuntimeError`): it either runs until the program stops or raises. This is the one case where `NoReturn` is combined with anything (D12.12). | decided |
| D16.6 | Function types may include a `raises` part (`fn() -> int or raises ParseError`). It's information only and doesn't affect which functions fit the type, because errors propagate anyway. | decided |
| D16.7 | Errors are caught with typed `catch` clauses: `try { ... } catch err: ParseError { ... }`. Clauses are tried in order and the first one whose type matches runs. An error that no clause catches keeps propagating. | decided |
| D16.8 | The type in a `catch` may be a union (`catch err: ValueError or TypeError`) or a union alias (`type InputError = ...`, D15.7). Every type in it must be an error type. | decided |
| D16.9 | `err` is a binding with a type, not a pattern, and exists only inside its `catch` block (D13.7). To take an error apart, write an explicit `match` on it inside the block; that `match` is checked against every type in the clause. | decided |
| D16.10 | `catch _: ValueError` catches without binding a name, for a block that doesn't use the error. | decided |
| D16.11 | Inside a `catch` block, `raise err` raises the caught error again. Like every `raise`, it must be listed in the function's `raises` part (D16.3). | decided |
| D16.12 | A `catch` clause that can never run, because an earlier clause catches the same type or a base class of it, gives a warning. | decided |
| D16.13 | `raise`, `raises`, `try`, `catch` and `with` are keywords, and `finally` is reserved (D16.17). | decided |
| D16.14 | **Compiler note:** errors compile to Python's own `raise` and `try`/`except`. A union or alias in a `catch` becomes a tuple of classes: `except (ParseError, ValueError) as err:`. | decided |
| D16.15 | Guaranteed cleanup uses `with`: `with f: TextIO = open(path) { ... }`. The resource's `__exit__` runs when the block ends, whether normally or because of an error. The binding has a type (D8.1) and exists only inside the block (D13.7). | decided |
| D16.16 | A `with` may hold several resources, separated by commas as in Python: `with src: TextIO = open(a), dst: TextIO = open(b, "w") { ... }`. For several lines, the list goes in parentheses, where line breaks are ignored (D4.7). Resources are entered left to right and closed in reverse order; if a later one fails to open, the earlier ones are still closed. A later resource may use an earlier one. `_` names a value the block doesn't use (`with _: Lock = lock { ... }`). Commas are used rather than Java's `;`, because `;` already separates statements (D4.3). | decided |
| D16.17 | There's no `finally`. Writing one after a `try` is an error that explains the decision and what to do instead, for example: "`finally` isn't part of Geode. Use `with` so the resource cleans up after itself. For a one-off cleanup step, register it on a `contextlib.ExitStack`: `with stack: ExitStack = ExitStack() { stack.callback(conn.close) ... }`." `finally` is a reserved word, so it can't be used as a name either. | decided |
| D16.18 | A warning tells the user to use `with` when a context manager is created and then neither used in a `with`, returned from the function, stored in a struct field or collection, nor passed to a call. Before the type checker exists the check uses a list of known resource functions (`open`, `socket.socket`, `sqlite3.connect`, `tempfile.TemporaryFile`, ...); the type checker extends it to every type with `__enter__` and `__exit__`. | decided |
| D16.19 | **Compiler note:** `with` compiles to Python's `with` statement. | decided |
| D16.20 | An error type listed after `raises` that the function can't raise (no `raise` of that type in the function) is an error. | decided |
| D16.21 | ~~`raise` raises an exception value and ends its path.~~ No longer applies: see D16.1. | superseded |
| D16.22 | ~~Errors can't be caught in Geode yet: there's no `try`.~~ No longer applies: see D16.7. | superseded |
| D16.23 | Errors raised by the interpreter itself are `geode.GeodeRuntimeError`, and failed type checks are `geode.GeodeTypeError` (also a Python `TypeError`), so Python callers and `catch err: TypeError` can catch them. `geo` shows the file, line and column, the source line and a Geode traceback. | assumed |
| D16.24 | Before the type checker exists, the type of a `raise` is known when it raises a constructor call of a class (`raise ParseError(text=t)`, `raise ValueError("x")`), a class itself, or a variable or `catch` binding with a written type. Raising anything else is an error that asks for one of these forms, so D16.3 can always be checked. | assumed |
| D16.25 | A raised type is covered by a listed type (D16.3) when it is the same class or, as far as is known before running, a subclass of it. For a struct the chain of `extends` is followed; builtin exception classes use Python's hierarchy; a class from `use` is only covered by its own name. | assumed |
| D16.26 | A `raise` inside a `try` whose `catch` clause catches that type in the same function doesn't leave the function, so it doesn't need to be listed after `raises`. A re-raise (`raise err`) inside the `catch` does (D16.11). | assumed |
| D16.27 | Every `try` needs at least one `catch`. A `catch` without a type, or with a type that isn't an error type, is an error. A class from `use` is accepted as an error type until the type checker exists. | assumed |
| D16.28 | The name in `with name: T = expr` is bound to the value of `expr.__enter__()`, as with Python's `as`. The value is checked against `T` (D8.12). | assumed |
| D16.29 | The known resource functions for D16.18 are `open`, `socket.socket`, `socket.create_connection`, `sqlite3.connect`, `tempfile.TemporaryFile`, `tempfile.NamedTemporaryFile`, `tempfile.TemporaryDirectory`, `zipfile.ZipFile` and `tarfile.open`, whether called through the module (`sqlite3.connect(...)`) or a name bound by `use` (`connect(...)`). A resource stored in a `let` counts as used when the variable is used in one of the allowed ways. | assumed |
| D16.30 | An error raised inside a `catch` block keeps the caught error as its context, as Python does automatically. There's no `raise ... from` form yet. | assumed |

## 17. Literals

| ID | Decision | Status |
|---|---|---|
| D17.1 | Booleans are written `True` and `False`, as in Python. | decided |
| D17.2 | Strings use double quotes only: `"text"`. A single-quoted string is an error that suggests double quotes. | decided |
| D17.3 | String escapes: `\n`, `\t`, `\r`, `\0`, `\\` and `\"`, plus Unicode code points as `\u{1F600}` (1 to 6 hex digits). | decided |
| D17.4 | An unknown escape such as `\d` is an error. Python keeps it unchanged with only a warning, which hides bugs in regular expressions and Windows paths. Python's rare escapes (`\a`, `\b`, `\f`, `\v`, octal codes, `\N{name}`) aren't supported. Raw strings may come later. | decided |
| D17.5 | ~~Booleans are written `True` and `False`, as keywords.~~ No longer applies: see D17.1. | superseded |
| D17.6 | Integer literals are decimal (`42`), hexadecimal (`0xFF`), octal (`0o17`) or binary (`0b1010`), with `_` between digits (`1_000_000`). A leading zero (`007`), a trailing or doubled `_` and an empty prefix (`0x`) are errors. | assumed |
| D17.7 | Float literals are `1.5`, `1.5e-3` and `2e10`, with `_` between digits. A digit is needed on both sides of the `.` (`1.` and `.5` are errors). There are no complex literals. | assumed |
| D17.8 | A string can't span lines. There are no triple-quoted, raw, byte or f-strings yet; text is joined with `+` and `str()`. | assumed |
| D17.9 | ~~String escapes are `\n`, `\t`, `\r`, `\0`, `\\`, `\"`, `\xHH` and `\u{H...}`.~~ No longer applies: see D17.3, D17.4. | superseded |
| D17.10 | Identifiers follow Python's rules (`str.isidentifier`), so every Geode name is a valid Python name for the compiler. | assumed |
| D17.11 | The keywords are `let const fn return if else for in loop break continue match struct extends type use as and or not is raise raises try catch with True False`, and `import` (D18.8) and `finally` (D16.17) are reserved. `self`, `super`, `MISSING` and `Missing` are ordinary names with special rules, and `while` is not a keyword (D5.8). | assumed |
| D17.12 | `:=` is lexed as one token, so that the parser can report "the walrus operator isn't allowed" (D6.3). `...` is one token too, used only in function types (D5.17). | assumed |
| D17.13 | After `.` (attributes and `use` paths) and as the name of a keyword argument, a Geode keyword that isn't a Python keyword is accepted as a name: `event.type`, `f(type=1)`, `re.match`. Python libraries use these names, and they can't be ambiguous there. | assumed |

## 18. Modules and imports

| ID | Decision | Status |
|---|---|---|
| D18.1 | Imports use `use`, following Rust: `use operator.attrgetter`. Python's `import a.b.c` binds `a`, while Geode binds the last part, so a different keyword avoids a false friend. | decided |
| D18.2 | Paths use `.`, as in Python module names (`geode.std.ops`), not Rust's `::`. `use a.b.c` binds the last part, `c`. | decided |
| D18.3 | `as` renames: `use pandas as pd`, `use geode.std.ops.bit_or as bool_mask`. | decided |
| D18.4 | Several names from one module go in a parenthesised group: `use geode.std.ops.(any_of, mul, bit_or as bool_mask)`. Parentheses rather than Rust's braces, because `{` only opens blocks (D4.2) and line breaks inside `( )` are ignored (D4.7), so a group may span several lines. | decided |
| D18.5 | `self` in a group binds the module itself too: `use geode.std.(self, ops)` binds `std` and `ops`. | decided |
| D18.6 | In `use a.b.c`, `c` may be a name defined in module `a.b` or a submodule of it. The name is looked for first, then the submodule, as Python's `from a.b import c` does. | decided |
| D18.7 | There are no glob imports (`use a.b.*`): every imported name is written out. | decided |
| D18.8 | `use` is a keyword. `import` is reserved and unused: writing it is an error that suggests `use` and explains that `use` binds the last part of the path. | decided |
| D18.9 | Re-exporting (Rust's `pub use`) is designed together with module exports (O16). There's no `mod` declaration: modules come from files, as in Python. | decided |
| D18.10 | **Compiler note:** `use a.b.c` becomes `from a.b import c`; a group becomes one `from a.b import x, y as z`; `use pandas as pd` becomes `import pandas as pd`. | decided |
| D18.11 | `geode.*` always resolves to Geode itself. No project module can shadow it. | decided |
| D18.12 | Every other name is looked up in Python's own `sys.path` order (the program's directory, then the standard library, then installed packages), with `.geo` files recognised at each location. Geode and Python therefore always find the same file, so a module is never loaded twice under one name. | decided |
| D18.13 | A `.geo` and a `.py` module with the same name in the same location is an error, from Geode's `use` and from Python's `import` alike. Neither wins silently; during a partial rewrite the old file is removed or renamed. | decided |
| D18.14 | A top-level Geode module whose name is also a Python standard library module (`random.geo`, `json.geo`, checked against `sys.stdlib_module_names`) is an error: a name that generic deserves a better one. Modules inside a package (`myapp/json.geo`, used as `myapp.json`) don't shadow anything and are fine. | decided |
| D18.15 | ~~There's one import form: `import a.b.c`, binding the last part.~~ No longer applies: see D18.1 to D18.6. | superseded |
| D18.16 | ~~A `.geo` file wins over a `.py` file with the same name.~~ No longer applies: see D18.11 to D18.14. | superseded |
| D18.17 | Every module-level name is visible to modules that `use` it, as in Python, until module exports are designed (O16). Module-level names and builtins can be shadowed inside functions (D13.6). | assumed |
| D18.18 | `import geode` installs the import hook of D3.2, so Python code needs one line before importing `.geo` modules. `geo` installs it before running a program. | assumed |
| D18.19 | Until the type checker exists, names that come from `use` aren't checked further before running: their attributes, signatures and `NoReturn` status are unknown, because no module is loaded during checking. | assumed |
| D18.20 | A program is its module: `geo file.geo` runs the top-level statements from top to bottom. There's no `main` function. Extra command-line arguments are in `sys.argv`. | assumed |
| D18.21 | There are no relative imports for now (see O36): every `use` path starts from a top-level module on `sys.path`, which includes the program's directory. | assumed |
| D18.22 | An item in a `use` group is a single name, `self`, or either of them with `as`. Groups don't nest. A trailing comma is allowed. | assumed |
| D18.23 | `use` is only allowed at module level (D5.27). | assumed |

## 19. Builtins

| ID | Decision | Status |
|---|---|---|
| D19.1 | A small set of builtins, available without `use`, which can be extended later: `print`, `input`, `open`, `len`, `range`, `enumerate`, `zip`, `map`, `filter`, `sorted`, `reversed`, `min`, `max`, `sum`, `abs`, `round`, `repr`, the conversions `int`, `float`, `str`, `bool`, `list`, `set`, `tuple`, `dict`, and `assert_never`. | decided |
| D19.2 | The common exception classes are builtins too, so `raise` and `catch` need no `use`: `Exception`, `ValueError`, `TypeError`, `KeyError`, `IndexError`, `RuntimeError`, `OSError`. | decided |
| D19.3 | Python builtins outside this set aren't available by name. Some are replaced by Geode features: `isinstance`/`issubclass` by `is` (D10.13), `id` and identity by `geode.std.same` (D10.14), `pow` by `**`. Dynamic ones are left out on purpose: `eval`, `exec`, `compile`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `hasattr`, `__import__`. | decided |
| D19.4 | Any other Python builtin can still be used explicitly through the `builtins` module: `use builtins.hex`. | decided |
| D19.5 | ~~The builtin exception classes are `Exception`, `ValueError`, `TypeError`, `KeyError`, `IndexError`, `LookupError`, `RuntimeError`, `ArithmeticError`, `ZeroDivisionError`, `AssertionError`, `NotImplementedError`, `OSError` and `FileNotFoundError`.~~ No longer applies: see D19.2. | superseded |
| D19.6 | ~~The builtin functions are Python's common builtins, without `isinstance`, `type`, `id`, `getattr`, `setattr`, `eval`, `exec` and `globals`.~~ No longer applies: see D19.1, D19.3. | superseded |
| D19.7 | ~~`assert_never` is a builtin.~~ No longer applies: see D19.1. | superseded |
| D19.8 | Type-only names used as values are an error: "`Nothing` is a type, not a value" (D12.1), and likewise for `List`, `Set`, `Tuple`, `Dict`, `Iterable`, `Any`, `Never`, `NoReturn` and `Missing`. | assumed |
| D19.9 | A Python builtin that isn't in D19.1 or D19.2 gets an error with a hint: `use builtins.hex`, or the Geode replacement from D19.3 (`is`, `geode.std.same`, `**`). | assumed |

---

## Open questions

| ID | Question | Notes |
|---|---|---|
| O29 | Pydantic integration. Left out for now. The preferred direction was opting in per struct through inheritance (`struct User extends BaseModel`); a global install flag that switches all structs was considered but makes the same code behave differently. Pydantic also needs decorators, class methods and class-level attributes, which Geode doesn't have yet. | Deferred. |
| O21 | `const` fields, and frozen structs: a mutable struct can't be hashed, so it can't go in a `Set` or be a mapping key. Freeze a struct automatically when all its fields are `const`? | A struct with its own `__eq__` isn't hashable either, as in Python. Assumed for the interpreter: D15.15. |
| O23 | What structs compile into: a Python `@dataclass` (with `kw_only=True` and `__match_args__` for patterns), a plain class, or something else. | Left open for now. Assumed for the interpreter: D15.16. |
| O36 | Relative imports (Python's `from . import x`). Geode's `super` already means the base class (D15.13), so Rust's `super::` doesn't fit. | Left for later. Assumed for the interpreter: D18.21. |
| O13 | `Nothing` details: the default operator (such as `??`), the accept-the-error form (such as `.expect("msg")`), the stdlib name for passing `None` to Python, and how to make a variable absent without a value (a statement such as `clear x`). Bare `return` (D12.9) and declarations without an initializer (D6.8) are decided. | `Nothing` is decided (D12). Python's `or` doesn't work as a default, because it also replaces `0`, `""` and `[]`. Assumed for the interpreter: D12.14, D12.15, D12.16. |
| O16 | Module exports: how a module exposes functionality to other modules, and whether module-level names may be shadowed inside functions (D13.6). | Assumed for the interpreter: D18.17. |

---

## Implementation plan

Each phase lists the checks that show its decisions are implemented. The phases are mostly in order, but the type checker (phase 7) can start earlier.

### Phase 0: project setup (done)

- [x] uv project with a `src/` layout, a `geo` script and Python 3.14 (D1.3, D11.2)
- [x] ruff and ty configured; both pass (D11.2)
- [x] `examples/` at the repository root (D11.3)
- [x] pytest added, with a `tests/` folder

### Phase 1: lexer

- [x] Token kinds and a `Token` type that carries its source location (line, column, start and end)
- [x] Identifiers, keywords, numbers, strings, operators and delimiters
- [x] Statement terminators are inserted after lines ending in an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the closing `|` of a partial (D4.5)
- [x] Line breaks inside `( )` and `[ ]` produce no terminator (D4.7)
- [x] Line breaks inside an open partial produce no terminator; the lexer tells opening and closing `|` apart (D4.10)
- [x] `;` produces a separator, and a trailing `;` has no effect (D4.3)
- [x] `||` is never lexed as a single token (D4.8, D9.2)
- [x] `|` is lexed as one token kind, used only for partials (D9)
- [x] `//` comments are skipped up to the end of the line (D4.9)
- [x] `/* ... */` comments are skipped, including nested ones (D4.12, D4.13)
- [x] A file that ends inside a block comment is an error pointing at the unclosed `/*` (D4.13)
- [x] `raise`, `raises`, `try`, `catch` and `with` are keywords, and `finally` is reserved (D16.13)
- [x] `use` is a keyword, and `import` is reserved with a hint (D18.1, D18.8)
- [x] Bitwise operators `&`, `^`, `~`, `<<` and `>>` are lexed (D10.8)
- [x] Errors report the file, line and column
- [x] Tests for every rule above
- [x] Number literals, strings on one line, identifiers, keywords, `:=` and `...` (D17.6 to D17.8, D17.10 to D17.12)
- [x] A terminator is inserted at the end of the file when the last token qualifies (D4.15)

### Phase 2: parser and AST

- [x] AST nodes are frozen dataclasses joined in union types, handled with `match` plus `assert_never` so ty checks for missing cases
- [x] Every node keeps its source location (needed for D2.7)
- [x] `let` and `const` declarations (D13.1, D13.3)
- [x] Name resolution: a redeclaration or shadowing inside a function is an error (D13.4)
- [x] Name resolution: sibling blocks may reuse a name (D13.5)
- [x] Name resolution: shadowing a module-level name or builtin is allowed (D13.6)
- [x] Name resolution: reassigning a `const` is an error (D13.3)
- [x] Name resolution: using a variable after the block that declared it is an error (D13.7)
- [x] Two functions with the same name in a module is an error (D13.8)
- [x] Blocks use `{ }`, and one-statement blocks work on one line (D4.2, D4.4)
- [x] A `{` on the next line after `if` or `fn` is a parse error with a clear message (D4.6)
- [x] A `{`, `else` or `catch` on the next line is an error for every block construct (D4.14)
- [x] `True` and `False`; single-quoted strings are an error suggesting double quotes (D17.1, D17.2)
- [x] `name=value` in a call is a keyword argument (D6.12)
- [x] Default parameter values, after the parameters without one (D5.10)
- [x] `/` and `*` markers in declarations and function types (D5.11)
- [x] A function type with an unnamed parameter is an error (D5.12)
- [x] `= ...` for parameters with defaults in function types (D5.17)
- [x] A mutable default value is an error; `MISSING` is only allowed as a default and in its guard (D5.13, D5.14)
- [x] Using an `MISSING` parameter before every path has replaced it is an error (D5.15)
- [x] Escapes `\n \t \r \0 \\ \"` and `\u{...}`; an unknown escape is an error (D17.3, D17.4)
- [x] Chained comparisons are an error with a hint (D10.11)
- [x] An error type after `raises` that the function can't raise is an error (D16.20)
- [x] Assignment and compound assignment are parsed only as statements (D6.1, D6.6)
- [x] `=` in an expression is an error that suggests `==` (D6.4)
- [x] Chained assignment and assignment in conditions are rejected (D6.2, D6.3)
- [x] `if`, `match` and blocks are parsed as statements; using one as a value is an error (D5.2)
- [x] Explicit `return` (D5.1)
- [x] `fn` declarations and `fn(...) -> T` function types (D5.3)
- [x] A function with a path that reaches its end without `return` is an error, including `-> Nothing` functions; `NoReturn` functions are exempt (D5.7)
- [x] The path check handles `if`/`else`, exhaustive `match` and calls to `NoReturn` functions (D5.9)
- [x] `for` and `loop`, with `break` and `continue`; `while` is not a keyword (D5.8)
- [x] An anonymous `fn` literal is an error (D5.4)
- [x] A nested function declaration is an error (D5.6)
- [x] `match` with Rust-style arms, each with a block body (D14.1, D14.2)
- [x] A loop variable without a type is an error (D8.5)
- [x] A pattern binding with a type is an error (D8.6)
- [x] `struct` declarations with typed fields, defaults and methods (D15.1, D15.2, D15.4)
- [x] `self` is the only parameter allowed without a type (D15.4)
- [x] Positional arguments when creating a struct are an error (D15.3)
- [x] `type Name = A or B` declarations (D15.7)
- [x] `raises` at the end of a return type or function type, once, followed only by error types (D16.4, D16.6)
- [x] `-> NoReturn or raises E` is allowed (D16.5)
- [x] A `raise` whose error type isn't listed in the function's `raises` part is an error (D16.3, D16.11)
- [x] `try` with typed `catch` clauses, unions, aliases and `_` (D16.7, D16.8, D16.10)
- [x] `use` paths with `.`, `as`, parenthesised groups over several lines and `self`; a glob is an error (D18.2 to D18.5, D18.7)
- [x] `with name: Type = expr { ... }` with one or more comma-separated resources, optionally in parentheses, and `_` allowed (D16.15, D16.16)
- [x] `finally` after a `try` is an error that explains the decision and suggests `with` or `ExitStack` (D16.17)
- [x] Name resolution: reassigning a loop variable is an error (D13.11)
- [x] Collection literals `[a, b]`, mapping literals `[k: v]` and the empty mapping `[:]` (D7.1, D7.4)
- [x] Indexing and type parameters are told apart from literals (D7.5)
- [x] Type annotations are required on variable declarations, parameters and returns; a missing one is a parse error (D8.1)
- [x] `or` in type position parses as a union (D8.4)
- [x] `NoReturn` outside a return type, and `-> Never`, are errors (D12.12)
- [x] A declaration without an initializer is accepted only for `or Nothing` types, and starts absent (D6.8, D6.9)
- [x] `Nothing` is accepted only in type position; as a value it's an error (D12.1)
- [x] There is no `None` literal (D12.2)
- [x] `f|x|` parses as a partial, as a postfix form like a call (D9.1)
- [x] Partials accept keyword arguments (D9.7)
- [x] `f||` is an error (D9.2)
- [x] Inside a partial's arguments, `|` closes the list; a nested partial needs parentheses (D9.3)
- [x] `|` anywhere else in an expression is an error (D10.1)
- [x] Tests for every rule above, including error messages
- [x] A line that starts with an operator, `;` inside brackets, `else if`, bare blocks, `break`/`continue` rules and calls as the only expression statements (D4.18 to D4.23)
- [x] No `*args`; methods take `self` first; return statements are checked against the return type (D5.22 to D5.24)
- [x] The flow analysis recognizes `NoReturn` calls, endless `loop`s, `try` and `with` (D5.25, D5.26)
- [x] `fn`, `struct`, `type` and `use` only at module level, with hoisting (D5.27, D18.23)
- [x] `MISSING` needs no `use`, is only a parameter default, defaults are literals, and the guard forms of D5.31 (D5.28 to D5.31)
- [x] Calls to known Geode functions and structs are checked before running (D5.32)
- [x] Assignment targets, no tuple unpacking, no reassigning module-level variables in functions, `const` needs a value (D6.14 to D6.17)
- [x] Builtin type names, lowercase collection types rejected, any type in `type` aliases, parentheses in types (D8.8, D8.9, D8.14, D8.15)
- [x] Operator precedence, no unary `+`, `is` with a single type, slices, `x is y` hint (D10.19, D10.22, D10.24, D10.27, D10.33)
- [x] `==` is checked before running where both kinds are known (D10.32)
- [x] Top-level blocks follow D13.4, and names are resolved by position (D13.12, D13.13)
- [x] Patterns, bare struct names in patterns, exhaustiveness for D5.9 (D14.4, D14.5, D14.7, D14.8)
- [x] A struct's own `__eq__` signature is checked (D15.23)
- [x] The type of every `raise` is known, subclasses are covered, locally caught raises need no listing, and `try` needs a typed `catch` (D16.24 to D16.27)
- [x] Words from other languages and Python builtins outside D19.1 give an error with a hint (D11.10, D19.9)
- [x] Type-only names as values are an error (D19.8)
- [x] Geode-only keywords as attribute, keyword-argument and module names (D17.13)

### Phase 3: interpreter

- [x] Evaluates the AST, with values as plain Python objects (D2.4)
- [x] `return` (and `break`, if needed) implemented as Python exceptions or signals
- [x] Collection literals become `list`, `set`, `tuple` or `dict` according to their annotation (D7.2, D8.2)
- [x] The default is `list` (D7.3)
- [x] Partials are created with their arguments evaluated right away (D9.1, D9.5)
- [x] Conditions that aren't a `bool` are an error; there's no truthiness (D10.12)
- [x] `is` checks types only; a value on its right is an error (D10.13)
- [x] `==` between incompatible types is an error; `int` and `float` compare, `bool` and `int` don't; collections compare by element and kind (D10.15, D10.16)
- [x] Structs compare by fields by default, can replace it with their own method, and two different struct types don't compare (D15.19, D15.20)
- [x] `__eq__` is the only double-underscore method allowed in a struct; others are an error (D15.21, D15.22)
- [x] A keyword argument the function doesn't take is an error (D6.13)
- [x] Using the `MISSING` value for anything but the `is Missing` test raises a clear error (D5.19)
- [x] Calling a partial with a keyword it already bound is an error (D9.8)
- [x] Each loop element is checked against the loop variable's type (D8.7)
- [x] A `NoReturn` function that returns raises an error (D12.13)
- [x] `raise` raises a Python exception, `catch` clauses run in order, and uncaught errors propagate (D16.1, D16.7)
- [x] `with` calls `__exit__` when the block ends, also on errors (D16.15)
- [x] Structs are created with keyword arguments, have mutable fields and can be matched by position (D15.3, D15.5, D15.6)
- [x] `geo file.geo` runs a program (D1.3)
- [x] Every program in `examples/` runs, with its output checked by tests
- [x] Literals get their collection type wherever a declared type is known, and are `list`/`dict` elsewhere; ambiguous unions and `[]` for a `Dict` are errors (D7.7 to D7.10)
- [x] Every binding is checked against its type, deeply for collections; `bool` isn't `int` or `float`, `int` is accepted for `float`; `Any` excludes absence; function types, Python classes and `typing` classes (D8.10 to D8.13, D8.16, D8.17)
- [x] Partials enforce D9.8 for Python callers too (D9.11)
- [x] Absence compares only with absence, and the compatibility rules of D10.31 (D10.30, D10.31)
- [x] The absence error names the fix (D12.17)
- [x] Builtin types in class patterns, and an error when no arm matches (D14.6, D14.9)
- [x] Structs are kw-only dataclasses with checked fields, per-instance defaults, inheritance and Python bases (D15.15 to D15.18)
- [x] `with` binds the value of `__enter__()` (D16.28); interpreter errors and the Geode traceback (D16.23)
- [x] A program runs its top-level statements; `sys.argv` holds the arguments (D18.20)
- [x] Structs get the default `__eq__` only without their own or an inherited one (D15.24); errors raised in a `catch` keep their context (D16.30)

### Phase 4: Python interop

- [x] `use` of a Python module from Geode (D3.1, D18.1)
- [x] `use a.b.c` binds `c`, as a name in `a.b` first and a submodule second (D18.2, D18.6)
- [x] `geode.*` can't be shadowed; other names follow Python's `sys.path` order (D18.11, D18.12)
- [x] A `.geo` and `.py` module with the same name in one location is an error, for `use` and for Python's `import` (D18.13)
- [x] A top-level `.geo` module named like a Python standard library module is an error (D18.14)
- [x] Literals passed to Python functions arrive as `list` (D3.4)
- [x] An import hook lets Python `import` a `.geo` module (D3.2)
- [x] A test with a mixed project: Python importing Geode, and Geode importing Python (D3.3)
- [x] Everything is exported, `import geode` installs the hook, names from `use` aren't checked statically, no relative imports, single-name group items (D18.17 to D18.19, D18.21, D18.22)

### Phase 5: standard library

- [x] The `geode.std` namespace is importable from Geode and from Python (D10.3, D10.6)
- [x] `geode.std.ops` contains `bit_or`, `bit_and` and the other operator functions (D10.2, D10.4)
- [x] `any_of` and `all_of` (D10.5)
- [x] Helper module with short functions in the style of `operator` and `functools` (D10.9)
- [x] `floor_div` in `geode.std.ops` (D10.10)
- [x] `geode.std.same(a, b)` for identity (D10.14)
- [x] Only the builtins of D19.1 and D19.2 are available without `use`; others through `use builtins.x` (D19.1 to D19.4)
- [x] The `MISSING` sentinel and its `Missing` type (D5.14)
- [ ] A test that filters a pandas DataFrame with a boolean mask (D10.2)
- [x] `same`, the other `geode.std.ops`, `geode.std.func` and `geode.std.nothing` functions (D10.29, D12.14 to D12.16)

### Phase 6: diagnostics and warnings

- [x] Errors and warnings share one diagnostic type with a severity and a source location
- [x] Warning for duplicate elements in a `Set` literal (D11.1)
- [x] Warning for nested partials (D9.4, D11.1)
- [x] Warning for unreachable code after `return` (D4.11)
- [x] Warning for a `catch` clause that can never run (D16.12)
- [x] Warning to use `with` for a context manager that isn't used in `with`, returned, stored or passed on (D16.18)
- [x] Diagnostic format with source line, marker and hint (D11.4)
- [x] The parser stops at the first error; later checks report them all; warnings don't stop a program (D11.5, D11.6)
- [x] Unreachable-code, nested-partial and duplicate-mapping-key warnings as in D11.7 to D11.9
- [x] The known resource functions for the `with` warning (D16.29)

### Phase 7: type checker

- [ ] Checks that annotations are consistent (D8.3)
- [ ] Infers collection literal types from context: parameters, returns and enclosing literals (D7.2)
- [ ] A function with extra defaulted parameters fits a function type that leaves them out (D5.18)
- [ ] Type unions (D8.4)
- [ ] `Never` and `NoReturn`, including the error when a `NoReturn` function can return (D12.10 to D12.13)
- [ ] Python calls that may return `None` must be bound to an `or Nothing` type or handled (D12.5)

### Phase 8: compiler to Python AST

- [ ] Geode AST becomes Python `ast` nodes and runs through `compile()` (D2.2)
- [ ] No bytecode is emitted directly (D2.3)
- [ ] Line and column numbers are carried over, so tracebacks point into `.geo` files (D2.7)
- [ ] Collection literals become `ast.List`, `ast.Set`, `ast.Tuple` or `ast.Dict` (D7.6)
- [ ] Partials become `functools.partial`, wrapped in a check when keywords are bound (D9.6, D9.8)
- [ ] `match` becomes Python's `match` statement (D14.3)
- [ ] Structs compile to the Python form chosen in O23
- [ ] `raise` and `try`/`catch` become Python `raise` and `try`/`except`, with unions and aliases expanded to tuples (D16.14)
- [ ] `with` becomes Python's `with` statement (D16.19)
- [ ] `use` becomes Python's `from ... import` or `import ... as` (D18.10)
- [ ] `is` and `same` compile as in D10.18
- [ ] Locals map straight onto Python locals, without renaming (D13.9)
- [ ] Locals that shadow a module-level name or a builtin are renamed, so earlier reads of that name still work (D13.9)
- [ ] Optional: calls to known stdlib operators are replaced with the operator itself (D10.7)
- [ ] The import hook compiles instead of interpreting (D3.2)
- [ ] Differential tests: every example gives the same output from the interpreter and the compiler (D2.6)
