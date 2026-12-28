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

## 7. Collections

| ID | Decision | Status |
|---|---|---|
| D7.1 | Every collection literal uses one delimiter: `[ ]`. That covers lists, sets, tuples and mappings. | decided |
| D7.2 | The declared type of the variable, parameter or return decides what the literal becomes: `let s: Set[int] = [1, 2, 3]`. | decided |
| D7.3 | The default collection is `List`. Users opt in to stricter collections (`Set`, `Tuple` and so on) through the type. | decided |
| D7.4 | Mappings use the same brackets: `["a": 1, "b": 2]`. An empty mapping is `[:]`. | decided |
| D7.5 | `[ ]` is also used for indexing (`xs[0]`) and type parameters (`List[int]`). The parser tells them apart by position, as Python does. | decided |
| D7.6 | **Compiler note:** each literal becomes `ast.List`, `ast.Set`, `ast.Tuple` or `ast.Dict`, depending on its type. | decided |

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

## 11. Tooling and diagnostics

| ID | Decision | Status |
|---|---|---|
| D11.1 | Tooling warnings include duplicate elements in a `Set` literal, nested partials (D9.4) and unreachable code after `return` (D4.11). | decided |
| D11.2 | The project uses uv, Python 3.14, ruff for linting and formatting, and ty for type checking. | decided |
| D11.3 | Examples live in `examples/` at the repository root, not in `src/`. | decided |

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

## 14. Pattern matching

| ID | Decision | Status |
|---|---|---|
| D14.1 | `match` uses Rust-style arms: `Pattern => { ... }`. | decided |
| D14.2 | `match` is a statement (D5.2), so each arm's body is a block. Arms are separated by line breaks, without commas. A one-statement arm fits on one line (D4.4): `Circle(r) => { return 3.14 * r * r }`. | decided |
| D14.3 | **Compiler note:** `match` lowers to Python's `match` statement. | decided |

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

## 17. Literals

| ID | Decision | Status |
|---|---|---|
| D17.1 | Booleans are written `True` and `False`, as in Python. | decided |
| D17.2 | Strings use double quotes only: `"text"`. A single-quoted string is an error that suggests double quotes. | decided |
| D17.3 | String escapes: `\n`, `\t`, `\r`, `\0`, `\\` and `\"`, plus Unicode code points as `\u{1F600}` (1 to 6 hex digits). | decided |
| D17.4 | An unknown escape such as `\d` is an error. Python keeps it unchanged with only a warning, which hides bugs in regular expressions and Windows paths. Python's rare escapes (`\a`, `\b`, `\f`, `\v`, octal codes, `\N{name}`) aren't supported. Raw strings may come later. | decided |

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

## 19. Builtins

| ID | Decision | Status |
|---|---|---|
| D19.1 | A small set of builtins, available without `use`, which can be extended later: `print`, `input`, `open`, `len`, `range`, `enumerate`, `zip`, `map`, `filter`, `sorted`, `reversed`, `min`, `max`, `sum`, `abs`, `round`, `repr`, the conversions `int`, `float`, `str`, `bool`, `list`, `set`, `tuple`, `dict`, and `assert_never`. | decided |
| D19.2 | The common exception classes are builtins too, so `raise` and `catch` need no `use`: `Exception`, `ValueError`, `TypeError`, `KeyError`, `IndexError`, `RuntimeError`, `OSError`. | decided |
| D19.3 | Python builtins outside this set aren't available by name. Some are replaced by Geode features: `isinstance`/`issubclass` by `is` (D10.13), `id` and identity by `geode.std.same` (D10.14), `pow` by `**`. Dynamic ones are left out on purpose: `eval`, `exec`, `compile`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `hasattr`, `__import__`. | decided |
| D19.4 | Any other Python builtin can still be used explicitly through the `builtins` module: `use builtins.hex`. | decided |

---

## Open questions

| ID | Question | Notes |
|---|---|---|
| O29 | Pydantic integration. Left out for now. The preferred direction was opting in per struct through inheritance (`struct User extends BaseModel`); a global install flag that switches all structs was considered but makes the same code behave differently. Pydantic also needs decorators, class methods and class-level attributes, which Geode doesn't have yet. | Deferred. |
| O21 | `const` fields, and frozen structs: a mutable struct can't be hashed, so it can't go in a `Set` or be a mapping key. Freeze a struct automatically when all its fields are `const`? | A struct with its own `__eq__` isn't hashable either, as in Python. |
| O23 | What structs compile into: a Python `@dataclass` (with `kw_only=True` and `__match_args__` for patterns), a plain class, or something else. | Left open for now. |
| O36 | Relative imports (Python's `from . import x`). Geode's `super` already means the base class (D15.13), so Rust's `super::` doesn't fit. | Left for later. |
| O13 | `Nothing` details: the default operator (such as `??`), the accept-the-error form (such as `.expect("msg")`), the stdlib name for passing `None` to Python, and how to make a variable absent without a value (a statement such as `clear x`). Bare `return` (D12.9) and declarations without an initializer (D6.8) are decided. | `Nothing` is decided (D12). Python's `or` doesn't work as a default, because it also replaces `0`, `""` and `[]`. |
| O16 | Module exports: how a module exposes functionality to other modules, and whether module-level names may be shadowed inside functions (D13.6). | |

---

## Implementation plan

Each phase lists the checks that show its decisions are implemented. The phases are mostly in order, but the type checker (phase 7) can start earlier.

### Phase 0: project setup (done)

- [x] uv project with a `src/` layout, a `geo` script and Python 3.14 (D1.3, D11.2)
- [x] ruff and ty configured; both pass (D11.2)
- [x] `examples/` at the repository root (D11.3)
- [ ] pytest added, with a `tests/` folder

### Phase 1: lexer

- [ ] Token kinds and a `Token` type that carries its source location (line, column, start and end)
- [ ] Identifiers, keywords, numbers, strings, operators and delimiters
- [ ] Statement terminators are inserted after lines ending in an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the closing `|` of a partial (D4.5)
- [ ] Line breaks inside `( )` and `[ ]` produce no terminator (D4.7)
- [ ] Line breaks inside an open partial produce no terminator; the lexer tells opening and closing `|` apart (D4.10)
- [ ] `;` produces a separator, and a trailing `;` has no effect (D4.3)
- [ ] `||` is never lexed as a single token (D4.8, D9.2)
- [ ] `|` is lexed as one token kind, used only for partials (D9)
- [ ] `//` comments are skipped up to the end of the line (D4.9)
- [ ] `/* ... */` comments are skipped, including nested ones (D4.12, D4.13)
- [ ] A file that ends inside a block comment is an error pointing at the unclosed `/*` (D4.13)
- [ ] `raise`, `raises`, `try`, `catch` and `with` are keywords, and `finally` is reserved (D16.13)
- [ ] `use` is a keyword, and `import` is reserved with a hint (D18.1, D18.8)
- [ ] Bitwise operators `&`, `^`, `~`, `<<` and `>>` are lexed (D10.8)
- [ ] Errors report the file, line and column
- [ ] Tests for every rule above

### Phase 2: parser and AST

- [ ] AST nodes are frozen dataclasses joined in union types, handled with `match` plus `assert_never` so ty checks for missing cases
- [ ] Every node keeps its source location (needed for D2.7)
- [ ] `let` and `const` declarations (D13.1, D13.3)
- [ ] Name resolution: a redeclaration or shadowing inside a function is an error (D13.4)
- [ ] Name resolution: sibling blocks may reuse a name (D13.5)
- [ ] Name resolution: shadowing a module-level name or builtin is allowed (D13.6)
- [ ] Name resolution: reassigning a `const` is an error (D13.3)
- [ ] Name resolution: using a variable after the block that declared it is an error (D13.7)
- [ ] Two functions with the same name in a module is an error (D13.8)
- [ ] Blocks use `{ }`, and one-statement blocks work on one line (D4.2, D4.4)
- [ ] A `{` on the next line after `if` or `fn` is a parse error with a clear message (D4.6)
- [ ] A `{`, `else` or `catch` on the next line is an error for every block construct (D4.14)
- [ ] `True` and `False`; single-quoted strings are an error suggesting double quotes (D17.1, D17.2)
- [ ] `name=value` in a call is a keyword argument (D6.12)
- [ ] Default parameter values, after the parameters without one (D5.10)
- [ ] `/` and `*` markers in declarations and function types (D5.11)
- [ ] A function type with an unnamed parameter is an error (D5.12)
- [ ] `= ...` for parameters with defaults in function types (D5.17)
- [ ] A mutable default value is an error; `MISSING` is only allowed as a default and in its guard (D5.13, D5.14)
- [ ] Using an `MISSING` parameter before every path has replaced it is an error (D5.15)
- [ ] Escapes `\n \t \r \0 \\ \"` and `\u{...}`; an unknown escape is an error (D17.3, D17.4)
- [ ] Chained comparisons are an error with a hint (D10.11)
- [ ] An error type after `raises` that the function can't raise is an error (D16.20)
- [ ] Assignment and compound assignment are parsed only as statements (D6.1, D6.6)
- [ ] `=` in an expression is an error that suggests `==` (D6.4)
- [ ] Chained assignment and assignment in conditions are rejected (D6.2, D6.3)
- [ ] `if`, `match` and blocks are parsed as statements; using one as a value is an error (D5.2)
- [ ] Explicit `return` (D5.1)
- [ ] `fn` declarations and `fn(...) -> T` function types (D5.3)
- [ ] A function with a path that reaches its end without `return` is an error, including `-> Nothing` functions; `NoReturn` functions are exempt (D5.7)
- [ ] The path check handles `if`/`else`, exhaustive `match` and calls to `NoReturn` functions (D5.9)
- [ ] `for` and `loop`, with `break` and `continue`; `while` is not a keyword (D5.8)
- [ ] An anonymous `fn` literal is an error (D5.4)
- [ ] A nested function declaration is an error (D5.6)
- [ ] `match` with Rust-style arms, each with a block body (D14.1, D14.2)
- [ ] A loop variable without a type is an error (D8.5)
- [ ] A pattern binding with a type is an error (D8.6)
- [ ] `struct` declarations with typed fields, defaults and methods (D15.1, D15.2, D15.4)
- [ ] `self` is the only parameter allowed without a type (D15.4)
- [ ] Positional arguments when creating a struct are an error (D15.3)
- [ ] `type Name = A or B` declarations (D15.7)
- [ ] `raises` at the end of a return type or function type, once, followed only by error types (D16.4, D16.6)
- [ ] `-> NoReturn or raises E` is allowed (D16.5)
- [ ] A `raise` whose error type isn't listed in the function's `raises` part is an error (D16.3, D16.11)
- [ ] `try` with typed `catch` clauses, unions, aliases and `_` (D16.7, D16.8, D16.10)
- [ ] `use` paths with `.`, `as`, parenthesised groups over several lines and `self`; a glob is an error (D18.2 to D18.5, D18.7)
- [ ] `with name: Type = expr { ... }` with one or more comma-separated resources, optionally in parentheses, and `_` allowed (D16.15, D16.16)
- [ ] `finally` after a `try` is an error that explains the decision and suggests `with` or `ExitStack` (D16.17)
- [ ] Name resolution: reassigning a loop variable is an error (D13.11)
- [ ] Collection literals `[a, b]`, mapping literals `[k: v]` and the empty mapping `[:]` (D7.1, D7.4)
- [ ] Indexing and type parameters are told apart from literals (D7.5)
- [ ] Type annotations are required on variable declarations, parameters and returns; a missing one is a parse error (D8.1)
- [ ] `or` in type position parses as a union (D8.4)
- [ ] `NoReturn` outside a return type, and `-> Never`, are errors (D12.12)
- [ ] A declaration without an initializer is accepted only for `or Nothing` types, and starts absent (D6.8, D6.9)
- [ ] `Nothing` is accepted only in type position; as a value it's an error (D12.1)
- [ ] There is no `None` literal (D12.2)
- [ ] `f|x|` parses as a partial, as a postfix form like a call (D9.1)
- [ ] Partials accept keyword arguments (D9.7)
- [ ] `f||` is an error (D9.2)
- [ ] Inside a partial's arguments, `|` closes the list; a nested partial needs parentheses (D9.3)
- [ ] `|` anywhere else in an expression is an error (D10.1)
- [ ] Tests for every rule above, including error messages

### Phase 3: interpreter

- [ ] Evaluates the AST, with values as plain Python objects (D2.4)
- [ ] `return` (and `break`, if needed) implemented as Python exceptions or signals
- [ ] Collection literals become `list`, `set`, `tuple` or `dict` according to their annotation (D7.2, D8.2)
- [ ] The default is `list` (D7.3)
- [ ] Partials are created with their arguments evaluated right away (D9.1, D9.5)
- [ ] Conditions that aren't a `bool` are an error; there's no truthiness (D10.12)
- [ ] `is` checks types only; a value on its right is an error (D10.13)
- [ ] `==` between incompatible types is an error; `int` and `float` compare, `bool` and `int` don't; collections compare by element and kind (D10.15, D10.16)
- [ ] Structs compare by fields by default, can replace it with their own method, and two different struct types don't compare (D15.19, D15.20)
- [ ] `__eq__` is the only double-underscore method allowed in a struct; others are an error (D15.21, D15.22)
- [ ] A keyword argument the function doesn't take is an error (D6.13)
- [ ] Using the `MISSING` value for anything but the `is Missing` test raises a clear error (D5.19)
- [ ] Calling a partial with a keyword it already bound is an error (D9.8)
- [ ] Each loop element is checked against the loop variable's type (D8.7)
- [ ] A `NoReturn` function that returns raises an error (D12.13)
- [ ] `raise` raises a Python exception, `catch` clauses run in order, and uncaught errors propagate (D16.1, D16.7)
- [ ] `with` calls `__exit__` when the block ends, also on errors (D16.15)
- [ ] Structs are created with keyword arguments, have mutable fields and can be matched by position (D15.3, D15.5, D15.6)
- [ ] `geo file.geo` runs a program (D1.3)
- [ ] Every program in `examples/` runs, with its output checked by tests

### Phase 4: Python interop

- [ ] `use` of a Python module from Geode (D3.1, D18.1)
- [ ] `use a.b.c` binds `c`, as a name in `a.b` first and a submodule second (D18.2, D18.6)
- [ ] `geode.*` can't be shadowed; other names follow Python's `sys.path` order (D18.11, D18.12)
- [ ] A `.geo` and `.py` module with the same name in one location is an error, for `use` and for Python's `import` (D18.13)
- [ ] A top-level `.geo` module named like a Python standard library module is an error (D18.14)
- [ ] Literals passed to Python functions arrive as `list` (D3.4)
- [ ] An import hook lets Python `import` a `.geo` module (D3.2)
- [ ] A test with a mixed project: Python importing Geode, and Geode importing Python (D3.3)

### Phase 5: standard library

- [ ] The `geode.std` namespace is importable from Geode and from Python (D10.3, D10.6)
- [ ] `geode.std.ops` contains `bit_or`, `bit_and` and the other operator functions (D10.2, D10.4)
- [ ] `any_of` and `all_of` (D10.5)
- [ ] Helper module with short functions in the style of `operator` and `functools` (D10.9)
- [ ] `floor_div` in `geode.std.ops` (D10.10)
- [ ] `geode.std.same(a, b)` for identity (D10.14)
- [ ] Only the builtins of D19.1 and D19.2 are available without `use`; others through `use builtins.x` (D19.1 to D19.4)
- [ ] The `MISSING` sentinel and its `Missing` type (D5.14)
- [ ] A test that filters a pandas DataFrame with a boolean mask (D10.2)

### Phase 6: diagnostics and warnings

- [ ] Errors and warnings share one diagnostic type with a severity and a source location
- [ ] Warning for duplicate elements in a `Set` literal (D11.1)
- [ ] Warning for nested partials (D9.4, D11.1)
- [ ] Warning for unreachable code after `return` (D4.11)
- [ ] Warning for a `catch` clause that can never run (D16.12)
- [ ] Warning to use `with` for a context manager that isn't used in `with`, returned, stored or passed on (D16.18)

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
