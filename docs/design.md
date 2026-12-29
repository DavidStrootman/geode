# Geode language design

This document describes the Geode language: its syntax and rules, how it works with Python, and how it is implemented. Part I is a reference for the language itself, ordered from the smallest building blocks (comments, lines, literals) up to modules. Part II covers the implementation. The open questions and the implementation plan are at the end.

Every rule has an ID in parentheses, such as (D5.7). The IDs stay the same when the document is reorganised, so the implementation plan and other documents can refer to them. All rules in this document are decided; rules that were replaced later are listed in [Appendix A](#appendix-a-superseded-decisions). [examples/example.geo](../examples/example.geo) shows the syntax in one file, including what isn't allowed. On the `interpreter` branch, rules marked "assumed", such as (D16.24, assumed), are the exception: they were chosen while building the interpreter and still need confirmation.

**Contents**

- Part I: the language
  1. [Overview](#1-overview)
  2. [Lexical structure](#2-lexical-structure)
  3. [Types](#3-types)
  4. [Variables and scope](#4-variables-and-scope)
  5. [Assignment](#5-assignment)
  6. [Expressions and operators](#6-expressions-and-operators)
  7. [Control flow](#7-control-flow)
  8. [Functions](#8-functions)
  9. [Partial application](#9-partial-application)
  10. [Structs](#10-structs)
  11. [Errors and cleanup](#11-errors-and-cleanup)
  12. [Modules and imports](#12-modules-and-imports)
  13. [Builtins and the standard library](#13-builtins-and-the-standard-library)
- Part II: implementation
  14. [Python interop](#14-python-interop)
  15. [Architecture](#15-architecture)
  16. [Compiler notes](#16-compiler-notes)
  17. [Tooling and diagnostics](#17-tooling-and-diagnostics)
- [Appendix A: superseded decisions](#appendix-a-superseded-decisions)
- [Open questions](#open-questions)
- [Implementation plan](#implementation-plan)

---

# Part I: the language

## 1. Overview

```rust
use geode.std.ops.(any_of, mul)

struct Circle {
    r: float
}

struct Rect {
    w: float
    h: float
}

type Shape = Circle or Rect

fn area(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 3.14 * r * r }
        Rect(let w, let h) => { return w * h }
    }
}

let shapes: List[Shape] = [Circle(r=1.0), Rect(w=2.0, h=3.0)]
for shape: Shape in shapes {
    print(area(shape))
}
```

- The language is called **Geode** (D1.1). Source files use the `.geo` extension (D1.2). The command-line tool is `geo`, and the Python package is `geode` (D1.3).
- Geode aims to be close to Python, with ideas borrowed from Rust, but without a borrow checker. Memory is handled by Python's garbage collector (D1.4).
- Geode runs on Python, and Geode and Python code can import each other ([section 14](#14-python-interop)).

## 2. Lexical structure

### 2.1 Comments

```rust
// A line comment
/* A block comment /* which may contain another one */ */
```

- Line comments start with `//` and run to the end of the line (D4.9).
- Block comments use `/* ... */` (D4.12). They nest, as in Rust, so code that already contains a block comment can be commented out. If the file ends inside a block comment, the lexer reports an error that points at the `/*` that was never closed, including a nested one, for example the `/*` in a path like `src/*.geo` (D4.13).

### 2.2 Statements and line breaks

```rust
let a: int = 1
let b: int = 2; a += b                  // `;` puts several statements on one line

let total: int = first_value + second_value +
    third_value                          // continue after an operator

let matrix: List[List[int]] = [
    [1, 0],
    [0, 1]
]                                        // line breaks inside [ ] are ignored
```

- Statements end at a newline (D4.1). `;` is an optional separator for putting several statements on one line (`x = 1; y = 2`). It's never required, and a trailing `;` has no effect (D4.3).
- **Newline rule (Go style):** the lexer inserts a statement terminator after a line that ends in an identifier, a literal, `)`, `]`, `}`, `return`, `break`, `continue` or the closing `|` of a partial. The parser never sees raw newlines (D4.5).
- As a consequence, an expression that continues onto the next line must end the first line with an operator (D4.6).
- Line breaks inside `( )` and `[ ]` are ignored, as in Python, so multi-line calls and collections work without trailing commas (D4.7).
- Line breaks inside an open partial (`f|` ... `|`) are ignored too. The lexer tracks whether a partial is open; nested partials need parentheses (D9.3), so the next `|` at the same depth always closes it (D4.10).
- The lexer also inserts a terminator at the end of the file when the last token qualifies (D4.5), and `True` and `False` count as literals for D4.5. So the last statement needs no trailing newline (D4.15, assumed).
- A line that starts with a binary operator or `.` is an error with a hint to end the previous line with the operator instead (D4.6). A `{` that starts a line on its own opens a bare block (D4.21), so D4.14 doesn't apply to it (D4.18, assumed).
- `;` inside `( )`, `[ ]` or a partial is a syntax error, since statements can't appear there (D4.19, assumed).

### 2.3 Blocks

```rust
if done { count += 1 }                   // one statement on one line

if score >= 90 {
    return "A"
} else {                                 // `}` and `else` on the same line
    return "B"
}
```

- Code blocks use braces `{ }` (D4.2). A one-statement block may be written on a single line: `if done { x = 1 }` (D4.4).
- The `{` that opens a block is always on the same line as what it belongs to: `if`, `else`, `for`, `loop`, `fn`, `struct`, `match` and its arms, `try`, `catch` and `with`. `}` and `else` (or `catch`) on separate lines is an error too (D4.14, generalising D4.6).
- A bare block `{ ... }` is a statement with its own scope (D5.2) (D4.21, assumed).

### 2.4 Literals

```rust
let ok: bool = True
let quote: str = "She said \"hi\"\n"
let smile: str = "\u{1F600}"
let scores: List[int] = [90, 72, 85]
let ages: Dict[str, int] = ["ada": 36, "linus": 28]
let empty: Dict[str, int] = [:]
```

- Booleans are written `True` and `False`, as in Python (D17.1).
- Strings use double quotes only: `"text"`. A single-quoted string is an error that suggests double quotes (D17.2).
- String escapes are `\n`, `\t`, `\r`, `\0`, `\\` and `\"`, plus Unicode code points as `\u{1F600}` (1 to 6 hex digits) (D17.3).
- An unknown escape such as `\d` is an error. Python keeps it unchanged with only a warning, which hides bugs in regular expressions and Windows paths. Python's rare escapes (`\a`, `\b`, `\f`, `\v`, octal codes, `\N{name}`) aren't supported. Raw strings may come later (D17.4).
- Every collection literal uses one delimiter, `[ ]`: lists, sets, tuples and mappings (D7.1). What a literal becomes depends on its declared type ([section 3.2](#32-collections)).
- Mappings use the same brackets: `["a": 1, "b": 2]`. An empty mapping is `[:]` (D7.4).
- `[ ]` is also used for indexing (`xs[0]`) and type parameters (`List[int]`). The parser tells them apart by position, as Python does (D7.5).
- There is no `None` literal (D12.2); see [section 3.4](#34-absence-nothing).
- Integer literals are decimal (`42`), hexadecimal (`0xFF`), octal (`0o17`) or binary (`0b1010`), with `_` between digits (`1_000_000`). A leading zero (`007`), a trailing or doubled `_` and an empty prefix (`0x`) are errors (D17.6, assumed).
- Float literals are `1.5`, `1.5e-3` and `2e10`, with `_` between digits. A digit is needed on both sides of the `.` (`1.` and `.5` are errors). There are no complex literals (D17.7, assumed).
- A string can't span lines. There are no triple-quoted, raw, byte or f-strings yet; text is joined with `+` and `str()` (D17.8, assumed).

### 2.5 Words with special meaning

Collected from the rules in this document:

| Group | Words |
|---|---|
| Declarations | `let`, `const`, `fn`, `struct`, `extends`, `type`, `use`, `as` |
| Control flow | `if`, `else`, `for`, `in`, `loop`, `break`, `continue`, `match`, `return` |
| Absence | `unset` (D12.23) |
| Errors and cleanup | `raise`, `raises`, `try`, `catch`, `with` (D16.13), `from` (D16.22) |
| Operators | `and`, `or`, `not` (D4.8), `is` (D10.13) |
| Constants | `True`, `False` (D17.1) |
| Types with a special role | `Nothing`, `Never`, `NoReturn` |
| Reserved, with an explanatory error | `finally` (D16.17), `import` (D18.8), `del` (D12.23) |

- A keyword is accepted as a plain name in three places: after `.` (`event.type`, `obj.match`), as a keyword-argument name in a call (`f(type="x")`), and as a part of a `use` path. Geode can't know every attribute, parameter or module name an imported Python object may have, so Python names must never be blocked by Geode's keywords. Everywhere else, such as declarations, parameters and struct fields, keywords stay reserved (D17.5).
- Identifiers follow Python's rules (`str.isidentifier`), so every Geode name is a valid Python name for the compiler (D17.10, assumed).
- The keywords are `let const fn return if else for in loop break continue match struct extends type use as and or not is raise raises try catch with from unset True False`, and `import` (D18.8), `finally` (D16.17) and `del` (D12.23) are reserved. `self` and `super` are ordinary names with special rules, and `while` is not a keyword (D5.8) (D17.11, assumed).
- `:=` is lexed as one token, so that the parser can report "the walrus operator isn't allowed" (D6.3). `...` is one token too, used only in function types (D5.17) (D17.12, assumed).

## 3. Types

### 3.1 Writing types

```rust
let count: int = 0
fn grade(score: int) -> str { ... }
for s: int in scores { ... }
```

- Types must always be written: on every variable declaration, every parameter and every return. This applies even before a type checker exists (D8.1).
- Loop variables always have a written type: `for s: int in scores` (D8.5).
- Pattern bindings never have a written type; the pattern already names it (`Circle(r)` gets `r`'s type from `Circle`). Writing one is an error (D8.6).
- The one parameter without a written type is a method's `self` (D15.4).
- Type checking (whether the types are actually correct) comes later, as part of the compiler work (D8.3). Until then, the interpreter reads the annotations at runtime to build the right collection (D8.2) and checks each loop element against the loop variable's type, which matters most when looping over Python objects (D8.7).
- A runtime type check (D8.7, D12.5, D15.11) works from the declared type itself, decided once per declaration, not per value. Ordinary classes and `Protocol`s marked `@runtime_checkable` are checked with `isinstance`. Generics and unions are taken apart with `typing.get_origin` and `get_args`, and each part is checked by the same rule (`List[int]` checks `list`, then each element). Types that Python refuses to check with `isinstance`, such as a plain `Protocol`, `TypedDict`, `NewType` and `Literal`, are only checked for absence (D8.18).
- Some `typing` classes accept `isinstance` but describe no real class, so the check fails for correct values: `open()` returns an `_io.TextIOWrapper`, which isn't a `typing.TextIO` at runtime. A failed check against a type from `typing` says so, and suggests the real class (`io.TextIOBase`) or `unchecked` (D8.19).
- `geode.std.py.unchecked(value)` skips the runtime type check for one value: `Log(out=unchecked(open(path, "w")))`. It still checks for absence (D12.5). The type checker will treat it as a cast, like Python's `typing.cast` (D8.20).
- `unchecked` belongs to Python interop, so it lives in `geode.std.py` and only makes sense with Python types. Using it where the declared type is a Geode type, such as a struct, `int`, `str`, `List[int]` or a union of these, is an error: those can always be checked, so code that only uses Geode never needs it (D8.21).
- `Any` (`typing.Any`) isn't allowed as a type, also not for Python values whose type is hard to find. It would switch off the guarantees that written types give, and it's too easy to reach for, by people and especially by AI tools that can't quickly find a type. The error asks for the value's real type and points out that Python's `type(value)` shows it (D8.22).
- The builtin type names are `int`, `float`, `str`, `bool`, `List[T]`, `Set[T]`, `Tuple[A, B, ...]`, `Dict[K, V]`, `Iterable[T]`, `Nothing`, `Never` and `NoReturn`. Structs, type aliases, function types and any Python class (`pd.DataFrame`, `use builtins.bytes`) are types too (D8.8, assumed).
- The lowercase `list`, `set`, `tuple` and `dict` are conversion functions (`list(filter(...))`), not types: `let xs: list = ...` is an error that suggests `List`. One spelling per type (D8.9, assumed).
- `bool` isn't accepted where an `int` or `float` is declared, but `int` is accepted for `float`, everywhere a type is checked (the same rule D15.12 gives for struct fields): `let x: int = True` is an error, `let y: float = 2` is fine (D8.10, assumed).
- Until the type checker exists, the interpreter checks every binding against its type: `let` and `const`, assignment to a declared variable, struct fields (at creation and on assignment), parameters, return values, loop variables (D8.7), `catch` bindings and `with` bindings (D8.12, assumed).
- Runtime type checks are deep for collections: `List[int]` checks every element, `Dict[K, V]` every key and value, `Tuple[A, B]` the length and each item. `Iterable[T]` only checks that the value is iterable, since checking would consume it (D8.13, assumed).
- `unchecked(...)` may only be the direct value of a declaration, an assignment, an argument, a `return` or a `with` resource, since it skips the check of exactly that binding. D8.21 is checked before running where the declared type is written (including parameters and fields of Geode functions and structs known by name), otherwise when the binding runs (D8.23, assumed).
- For D8.18, a generic Python class (`collections.abc.Sequence[int]`) is checked with `isinstance` against its origin; its elements are checked only when the origin is a `Mapping` (keys and values) or a `Collection` other than `str` and `bytes` (elements), because anything else could be consumed or has no known element type. A class counts as a `typing` class for D8.19 when its `__module__` is `typing` (D8.24, assumed).

### 3.2 Collections

```rust
let xs: List[int] = [1, 2, 3]
let s: Set[int] = [1, 2, 3]
let t: Tuple[int, int] = [3, 4]
let m: Dict[str, int] = ["a": 1]
```

- The declared type of the variable, parameter or return decides what a literal becomes: `let s: Set[int] = [1, 2, 3]` (D7.2).
- The default collection is `List`. Users opt in to stricter collections (`Set`, `Tuple` and so on) through the type (D7.3).
- The declared type reaches a collection literal (D7.2) in: `let` and `const`, assignment to a declared variable or a struct field, arguments to Geode functions and to struct constructors (and partials of them, by parameter or field), `return`, struct field defaults, `with` resources and elements of a typed literal (`List[Set[int]]`) (D7.7, assumed).
- Where no declared type is known, a literal becomes a `list` or a `dict`: arguments to Python functions (D3.4), index assignment (`d["k"] = [1]`) and expression statements (D7.8, assumed).
- For a union such as `List[int] or Nothing`, the one collection type in the union decides. If there are several (`List[int] or Set[int]`), the literal is an error rather than silently picking one (D7.9, assumed).
- `[]` where a `Dict` is expected is an error that suggests `[:]` (D7.4), and a mapping literal where a `List`, `Set` or `Tuple` is expected is an error (D7.10, assumed).

### 3.3 Unions and type aliases

```rust
let id: int or str = 42
type Shape = Circle or Rect
```

- Type unions are written with the keyword `or`: `int or str`, `str or Nothing`. `|` is not used in types (D8.4).
- `type` declares a union alias. A type with variants is a union of structs: `type Shape = Circle or Rect`. Each variant is an ordinary struct and a type of its own (D15.7).
- A union has no methods of its own for now. Code that works on every variant is a function with a `match` (D15.8).
- `type Name = ...` accepts any type, not only a union of structs: `type Id = int or str`. D15.7 is one use of it (D8.14, assumed).
- Parentheses group a type: `(int or str)`. Needed after `is`, where `or` would be ambiguous (D10.24) (D8.15, assumed).

### 3.4 Absence: `Nothing`

```rust
let cached: str or Nothing               // starts absent

fn find_user(name: str) -> User or Nothing {
    for user: User in users {
        if user.name == name { return user }
    }
    return                               // a bare `return` returns absence
}

if cached is Nothing { ... }

let name: str = cached ?? "anonymous"    // default when absent
let user: User = find_user("ada") !! "ada must exist"   // raises AbsentError when absent

use geode.std.py.none
let ordered: List[str] = sorted(names, key=none)   // `None` only as an argument to Python

unset cached                             // cached is absent again
unset user.nickname                      // also fields and mapping entries
unset scores["ada"]                      // the key stays; its value becomes absent
```

| Type | How many values it has | Meaning | Where it's written |
|---|---|---|---|
| `Nothing` | One: absence (Python's `None` at runtime) | "There's no value here" | `T or Nothing`, `-> Nothing` |
| `Never` | Zero | "This can't happen" | Parameters, exhaustiveness checks |
| `NoReturn` | Zero (the same type as `Never`) | "This function doesn't finish" | Return types only |

- `Nothing` is the type of absence. It has exactly one value, but that value has no literal: `Nothing` can only be written as a type. Absence comes from a bare `return` (D12.9), an `or Nothing` declaration without an initializer (D6.8), an `unset` statement (D12.21), or Python returning `None` (D12.1). Geode has no `None` literal (D12.2).
- A value that may be absent says so in its type: `str or Nothing` (D12.3).
- A function that returns no value has the return type `Nothing` (`fn log(...) -> Nothing`) (D12.4).
- A bare `return` in a function returning `T or Nothing` (or `Nothing`) returns absence (D12.9).
- Testing for absence uses a type test: `if x is Nothing { ... }` (D12.8, D10.13).
- At runtime, absence is Python's `None` (D2.4). Binding a `None` to a type without `or Nothing` is an error: at runtime in the interpreter, and at check time once the type checker exists (D12.5).
- A value from Python that may be `None` needs a default or an accepted error before it can be used as a non-optional value (D12.6).
- Passing `None` into Python (`sorted(key=None)` and so on) goes through the stdlib, not a literal (D12.7).
- **Default:** `x ?? fallback` gives `x` when it isn't absent and `fallback` when it is. Only absence is replaced; `0`, `""` and `[]` are kept, unlike Python's `or`. The fallback is evaluated only when it's needed (D12.14).
- The type of `x ?? fallback` is `x`'s type without `Nothing`, joined with the fallback's type: `str or Nothing` with a `str` fallback gives `str` (D12.15).
- `??` groups from the right, so `a ?? b ?? c` is `a ?? (b ?? c)`. A `??` whose left side can't be absent gives a warning (D12.16).
- **Accepting the error:** `x !! "message"` gives `x` when it isn't absent, and raises `AbsentError` with that message when it is. The message must be a `str` and is evaluated only when it's needed. The result type is `x`'s type without `Nothing` (D12.17).
- `AbsentError` lives in `geode.std` and extends Python's `ValueError`. Like errors from other operations (`xs[i]`), it doesn't need to be listed after `raises` (D16.3) (D12.18).
- `??` and `!!` share one precedence level: below arithmetic and above comparisons, so `x ?? 0 + 1` is `x ?? (0 + 1)` and `x ?? 0 == 1` is `(x ?? 0) == 1`. They group from the right, so `a ?? b !! "msg"` is `a ?? (b !! "msg")` (D12.19).
- **`None` for Python:** the value for D12.7 is `geode.std.py.none`. It may only be used as an argument in a call to a Python function: `sorted(xs, key=none)`. Anywhere else (assigning it, returning it, passing it to a Geode function) it's an error, so absence in Geode code still only comes from the sources in D12.1, D6.8, D12.9 and D12.21 (D12.20).
- **Clearing:** `unset x` makes a variable absent again. It also works on a field (`unset user.nickname`) and a mapping entry (`unset scores["ada"]`), where the key stays and its value becomes absent. To remove a key, use the mapping's own methods, such as `.pop()` (D12.21).
- `unset` on a target whose type doesn't include `Nothing` is an error (D12.22).
- `unset` is a keyword. `del` is reserved and unused: writing it is an error that explains that Python's `del` removes a name or key, and suggests `unset` to make a value absent or `.pop()` to remove a key (D12.23).
- When absence reaches a binding whose type has no `Nothing` (D12.5), the error names the fix: "absence (`Nothing`) can't be stored in `x: str`", with the hint "declare it as `str or Nothing`" (D12.27, assumed).
- For D12.20, a call to a Python function is any call whose callee isn't a Geode function or struct known by name before running. Method calls (`obj.f(none)`) therefore count as Python calls; a Geode method that gets `none` still rejects it through its parameter type (D12.5) (D12.28, assumed).
- Until the type checker exists, the D12.16 warning is given when the left side of `??` is a literal, the result of `!!`, or a variable or parameter whose written type has no `Nothing` (D12.29, assumed).
- Until the type checker exists, D12.22 is checked before running for variables, for fields of variables whose written type is a struct, and for entries of variables written as `Dict[K, V]`. A field is otherwise checked when the `unset` runs (D15.11); other mappings aren't checked (D12.30, assumed).

### 3.5 `Never` and `NoReturn`

```rust
fn fail(message: str) -> NoReturn or raises RuntimeError {
    raise RuntimeError(message)
}
```

- `Never` is the bottom type: a type with no values. It's used where a value can't exist, for example a parameter that proves a `match` is exhaustive (like Python's `assert_never`) (D12.10).
- `NoReturn` is the return type of a function that never ends normally: it always raises or loops forever (D12.11).
- `NoReturn` is only allowed as a return type, and `-> Never` is an error (use `-> NoReturn`), so each name has one job (D12.12). The one combination allowed is a `raises` part: `-> NoReturn or raises RuntimeError` (D16.5).
- A `NoReturn` function that returns is an error: at runtime in the interpreter, and at check time once the type checker exists (D12.13).

### 3.6 Function types

```rust
let warn: fn(message: str) -> Nothing = log|"warn"|
let make: fn(*, x: float) -> Point = Point|y=0.0|
let full: fn(name: str, greeting: str = ...) -> Nothing = greet
let short: fn(name: str) -> Nothing = greet
```

- Function types are written with `fn`: `fn(x: int) -> int` (D5.3).
- A function type names every parameter, like a declaration: `fn(message: str) -> Nothing`, and a struct constructor is `fn(*, x: float, y: float) -> Point`. An unnamed parameter (`fn(str) -> Nothing`) is an error (D5.12).
- The `/` and `*` markers work in function types as in declarations (D5.11).
- `= ...` marks a parameter that has a default value without giving the value: `fn(name: str, greeting: str = ...) -> Nothing`. `...` is a token used only here (D5.17).
- **Compatibility:** a function with extra parameters that have defaults also fits a function type that leaves them out, so `greet` fits both `fn(name: str, greeting: str = ...) -> Nothing` and `fn(name: str) -> Nothing` (D5.18).
- A function type may include a `raises` part (`fn() -> int or raises ParseError`). It's information only and doesn't affect which functions fit the type, because errors propagate anyway (D16.6).
- A partial has a function type; there's no separate `Partial` type (D9.9).
- At runtime a function type only checks that the value is callable, and a Python class is checked with `isinstance`; parameter types of a callable aren't visible at runtime (D8.16, assumed).

## 4. Variables and scope

```rust
let count: int = 0
count += 1                               // variables are mutable

const LIMITS: List[int] = [10, 20]
LIMITS.append(30)                        // fine: the list itself is mutable

fn describe(big: bool) -> Nothing {
    if big { let word: str = "large" } else { let word: str = "small" }   // sibling blocks
    return
}
```

- Variables are declared with `let`: `let count: int = 0`. The keyword may still change (D13.1).
- Variables are mutable by default: a declared variable can be reassigned (`count = 1`) (D13.2).
- `const` declares a variable that can't be reassigned. The object it refers to stays mutable (`const xs: List[int] = [1]` followed by `xs.append(2)` is fine) (D13.3).
- A declaration may leave out its initializer only when its type includes `or Nothing`. The variable then starts absent (`let cached: str or Nothing`) (D6.8).
- There is no deferred initialization: `let label: str` without a value is an error, so a variable can never be read before it is written (D6.9).
- Inside a function, no name may be declared twice and nothing may be shadowed. This covers parameters, locals, loop variables and pattern bindings (D13.4).
- Sibling blocks may reuse a name, because their scopes don't overlap (`if a { let x ... } else { let x ... }`, two loops that both use `s`) (D13.5).
- Using a variable after the block that declared it is an error. A variable exists only inside its own block (D13.7).
- Module-level names and builtins may be shadowed for now. To be revisited when module exports are designed (O16) (D13.6).
- Two functions with the same name in one module is an error (no overloading) (D13.8).
- Loop variables are `const`: reassigning one inside the loop body is an error (D13.11).
- `const` always needs an initializer, even for an `or Nothing` type, since it could never get a value later (D6.17, assumed).
- Code in top-level blocks (an `if`, `for`, `loop`, `match`, `try` or `with` at module level) follows D13.4 too: it can't redeclare a name of an enclosing block or of the module, but sibling blocks may reuse names (D13.5) (D13.12, assumed).
- Names are resolved by position, not per function: inside a function, a read of a module-level name before a local with the same name is declared still sees the module-level name (as D13.9 requires of the compiler) (D13.13, assumed).

## 5. Assignment

```rust
count = 1
count += 1
print(sep = ", ")                        // a keyword argument, not an assignment
```

- Assignment is a statement. It can never appear inside an expression (D6.1).
- There is no chained assignment (`a = b = 0`) (D6.2).
- There is no assignment in conditions and no walrus operator (`if line = read()`, `if (n := ...)`) (D6.3).
- An `=` in an expression position is a parse error, with a hint such as "assignment isn't allowed here; did you mean `==`?". The one exception is a keyword argument in a call (D6.12) (D6.4).
- Compound assignment (`+=`, `-=` and so on) exists as a statement, like plain assignment (D6.6).
- An assignment target is a declared variable, an attribute (`p.x = 1.0`) or an index (`xs[0] = 1`). Assigning to an undeclared name is an error that suggests `let` (D6.14, assumed).
- There's no tuple unpacking (`a, b = pair`, `for k, v in ...`) for now; use indexing or a `match`. Typed unpacking syntax isn't designed, and every loop variable needs one written type (D8.5) (D6.15, assumed).
- A function can read module-level variables (D5.4) but can't reassign them; mutating the object they refer to is fine. This follows the note in D6.11 that shared state goes through a mutable object or return values, and avoids Python's `global` (D6.16, assumed).

## 6. Expressions and operators

### 6.1 Conditions and logic

```rust
if bool(items) and not done { ... }
```

- Logical operators are the keywords `and`, `or` and `not`, as in Python. There is no `||` or `&&` token (D4.8).
- Conditions need a real `bool`: `if`, `and`, `or` and `not` don't accept other values, so there's no truthiness. Other values are converted explicitly: `if bool(items) { ... }` (D10.12).

### 6.2 Comparison and equality

```rust
1 == 1.0                                 // True: int and float compare
[1, 2] == [1, 2]                         // True: same kind, same elements
// 1 == "1"                              error: incompatible types
// a < b < c                             error: write `a < b and b < c`
```

- `==` and `!=` are strict. Comparing values of incompatible types is an error (before running where the types are written, otherwise at runtime), not `False`: `1 == "1"` is an error. An `int` compares with a `float` (`1 == 1.0` is `True`), the same exception as D15.12; a `bool` doesn't compare with an `int` (`True == 1` is an error). Making the mismatch an error forces code that wants to compare different types to say how, with its own function or method (D10.15).
- Collections compare element by element, and both sides must be the same kind of collection: `[1, 2] == [1, 2]` for two `List`s, while a `List` compared with a `Tuple` is an error (D10.16).
- Structs compare their fields by default, and a struct may define its own `__eq__` ([section 10.4](#104-equality)).
- Python objects keep their own `__eq__`. Where it doesn't return a `bool` (numpy, pandas), the result can be stored (`let mask: pd.Series = df["age"] == 65`) but not used as a condition (D10.17).
- Comparisons can't be chained: `a < b < c` is an error with the hint "write `a < b and b < c`" (D10.11).
- Absence compares only with absence: `x == "a"` where `x` is absent is an error under D10.15, so an optional value is tested with `is Nothing` first (D10.30, assumed).
- Which types are compatible for D10.15: numbers (`int` and `float`) with each other; `bool` with `bool`; `str` with `str`; two collections of the same kind (`List`, `Tuple`, `Set`, `Dict`), compared element by element for lists and tuples, by keys and values for mappings, and with Python's set equality for sets; two structs of exactly the same type (D15.19). Any other Python object keeps its own `__eq__` (D10.17), also against Geode values (D10.31, assumed).
- Before running, D10.15 is checked where both sides have a known kind: literals, and variables and parameters with a written builtin or struct type. Everything else is checked when the comparison runs (D10.32, assumed).

### 6.3 Type tests and identity

```rust
if shape is Circle { ... }
if value is not int { ... }
if geode.std.same(a, b) { ... }          // the same object
```

- `is` is only a type test: `x is Circle`, `x is not int`, `line is Nothing`. The right side must be a type; `x is y` with a value on the right is an error (D10.13).
- Python's identity test ("the same object") isn't an operator. It's a stdlib function: `geode.std.same(a, b)` (D10.14).
- The right side of `is` is a single type, because `or` would be ambiguous (`x is int or y`): a union needs parentheses, `x is (int or str)`, or an alias. `and` and `or` short-circuit, and their result is a `bool` (D10.24, assumed).
- `x is y` where `y` is a value is an error whose hint points to `geode.std.same(x, y)` (D10.13, D10.14) (D10.33, assumed).

### 6.4 Arithmetic and bitwise operators

```rust
let low: int = flags & 0xFF
let half: int = floor_div(n, 2)          // `//` starts a comment
let mask: pd.Series = bit_or(a > 1, b < 2)
```

- `|` is not an operator in expressions. It's used only for partials ([section 9](#9-partial-application)) (D10.1).
- The other bitwise operators stay: `&`, `^`, `~`, `<<` and `>>`. Only `|` is removed, so bitwise or goes through `geode.std.ops.bit_or` (D10.8).
- Python's `__or__` (bitwise or, set union, dict merge, pandas masks) is reached through stdlib functions instead (D10.2).
- There's no `//` floor division operator, because `//` starts a comment (D4.9). Floor division is a stdlib function: `geode.std.ops.floor_div(a, b)` (D10.10).
- There's no unary `+` (D10.22, assumed).

### 6.5 Calls and keyword arguments

```rust
greet("Ada", greeting="Hi")
```

- Inside a call's argument list, `name=value` is a keyword argument: `print(x = 5)` passes `x` to `print`; it never assigns (D6.12).
- A keyword argument the called function doesn't take is an error. For a Geode function it's reported before the program runs; for a Python function it's reported at the call, from Python's own `TypeError` (D6.13).
- Calls to Geode functions and structs that are known before running (by plain name, at module level) are checked for unknown keyword arguments (D6.13), missing arguments, too many positional arguments, and keyword use of positional-only parameters. Other calls are checked when they run (D5.45, assumed).
- Only a call can be used as an expression statement: `x + 1` on its own line is an error ("this expression has no effect"). Strict, and it catches an expression broken across lines the wrong way (D4.23, assumed).

### 6.6 Indexing and slices

```rust
let first: int = scores[0]
let rest: List[int] = scores[1:]
let cell: float = grid[i, j]
```

- Indexing supports Python's slices (`xs[1:3]`, `xs[::2]`) and several indexes (`grid[i, j]`, an index with a tuple), needed for numpy and pandas (D10.27, assumed).

### 6.7 Precedence

```rust
let ok: bool = not a == b and c < d or e     // ((not (a == b)) and (c < d)) or e
let n: int = -2 ** 2                          // -(2 ** 2)
```

- Operator precedence, from lowest to highest: `or`; `and`; `not`; comparisons (`==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `not in`, `is`, `is not`); `^`; `&`; `<<` and `>>`; `+` and `-`; `*`, `/` and `%`; unary `-` and `~`; `**` (right-associative); postfix forms (call, index, attribute, partial). This is Python's order without `|` (D10.19, assumed).

## 7. Control flow

### 7.1 `if` and choosing values

```rust
fn pick_label(big: bool) -> str {
    if big { return "large" }
    return "small"
}

let label: str = pick_label(big)
```

- `if`, `match` and blocks are statements. They don't produce values (`let g: str = if ...` is an error). A value chosen with statements comes from a function (D5.2).
- The idiomatic way to choose a value with statements is a function that returns it: `let label: str = pick_label(big)` (D6.10).
- An `if` chain is written `else if cond { ... }`; there's no `elif` (it gives an error with a hint). One spelling, as in the examples (D4.20, assumed).

### 7.2 Loops

```rust
for s: int in scores { total += s }

loop {
    let line: str or Nothing = read_line()
    if line is Nothing { break }
    process(line)
}
```

- There are two loops: `for` over an iterable and `loop` for an endless loop that ends with `break`. There's no `while`. A `for` loop runs once per element, and only `loop` signals an open-ended number of passes, which makes loop lengths easier to reason about (D5.8).
- Loop variables have a written type (D8.5) and are `const` (D13.11).
- `break` and `continue` apply to the innermost `for` or `loop`; there are no labels. Outside a loop they're an error. A `break` inside a `match`, `try` or `with` inside a loop leaves the loop (a `with` still closes its resources first) (D4.22, assumed).

### 7.3 `match`

```rust
match shape {
    Circle(let r) => { return 3.14 * r * r }       // binds the field `r`
    Rect(let w, let h) => { return w * h }         // order doesn't matter
    Point(x=0.0, let y) => { return y }            // x is compared, y is bound
    Point(let x as px, let y as py) => { ... }     // bound under other names
    Line(start=Point(let x, let y)) => { ... }     // nested
    _ => { ... }
}

match event.type {
    pygame.QUIT => { return }                      // a value, compared with ==
    QUIT => { return }                             // also a value: `use pygame.QUIT`
    0 => { ... }
    let other => { log(other) }                    // a capture
}

match shape_at(point) as shape: Shape {            // the subject gets a name
    Circle(r=0.0) => { skip(shape) }               // shape is narrowed to Circle
    Circle() => { draw_circle(shape) }
    Rect() => { draw_rect(shape) }
}
```

- `match` uses Rust-style arms: `Pattern => { ... }` (D14.1).
- `match` is a statement (D5.2), so each arm's body is a block. Arms are separated by line breaks, without commas. A one-statement arm fits on one line (D4.4): `Circle(let r) => { return 3.14 * r * r }` (D14.2).
- A capture is written `let name`. It's the only way a pattern introduces a name, so a pattern never binds a name by accident (D14.4).
- A bare name, a dotted name and a literal (a number, a negative number, a string, `True`, `False`) are value patterns: `QUIT`, `pygame.QUIT`, `0`, `"quit"`. They're compared with `==`, so strict equality applies (D10.15): an incompatible kind is an error, not a silent mismatch. `Nothing` as a pattern matches absence (D14.5).
- An absent subject doesn't match a value pattern: it isn't compared, so strict `==` (D10.15) never raises an error for it and the order of arms doesn't matter. An absent value only matches `Nothing`, `_` and a `let` capture (D14.15).
- `_` matches anything without binding (D14.6).
- A class pattern `Name(...)` tests the type and matches fields by name only, like construction (D15.3). Each part is `field=pattern`, `let field` (binds the field under its own name) or `let field as name` (binds it under another name, as `as` does in `use`). There are no positional parts. `Name()` tests the type only. A field the class doesn't have is an error (D14.7).
- A bare type name as a pattern (`Circle =>`) is an error that suggests `Circle()` (D14.8).
- Pattern bindings have no written type (D8.6).
- `match <expr> as <name>: <type> { ... }` binds the subject under a name, with a written type (D8.1) that's checked at runtime like any declaration (D8.18). The name exists only inside the `match`, like a `catch` binding (D13.7), and can't reuse an existing name (D13.4). Inside each arm the type checker narrows it to the type the arm's pattern tests, so `Circle(r=0.0) => { skip(shape) }` passes a `Circle`. This is how a pattern both tests a type and gives access to the whole value; there are no typed captures such as `let n: int` (D14.9).
- Every `match` must be exhaustive, and this is checked before the program runs, from the subject's type. A `match` that isn't exhaustive is an error that names what's missing, such as "`Rect` isn't covered" (D14.10).
- The subject's type is known before running when it's a variable, parameter or loop variable (its written type), a field of a Geode struct (the field's type), a call to a Geode function (its return type), or named with `as name: T` (D14.9). A match covers: a union of structs or classes when every member is covered; `bool` with `True` and `False`; `T or Nothing` with `Nothing` and `T`; a single struct or class with one covering pattern. `int`, `str`, `float`, collections and other open types need a `_` or `let` arm (D14.11).
- A class pattern covers its type only when none of its parts can fail: `Circle()` and `Circle(let r)` cover `Circle`, `Circle(r=0.0)` doesn't. Nested patterns follow the same simple rule; a full analysis like Rust's may come later. The simple rule may ask for a `_` arm that isn't strictly needed, but never misses a gap (D14.12).
- When the subject's type isn't known before running, such as a Python attribute or call (`event.type`), and the `match` has no `_` or `let` arm, the subject must be named with a type: `match event.type as kind: int { ... }`. With a catch-all arm, `as` isn't required (D14.13).
- A value that no arm matches at runtime is an error, not silently ignored as in Python. It can only happen when a declared type wasn't fully checked at runtime (D8.18), so it's a safety net (D14.14).
- There are no guards (`if` in an arm) and no or-patterns yet (D14.18, assumed).
- In a union, a builtin type such as `int` or `str` is one case of D14.11, covered by its type-only pattern: `match v { int() => ... str() => ... }` covers `int or str`. On its own, as the whole subject type, it stays open and needs a `_` or `let` arm (D14.26, assumed).
- A call to a struct by name (`Point(x=1.0)`) counts as a call to a Geode function for D14.11: its type is the struct (D14.27, assumed).
- A class pattern for a base class also covers subclasses that are known before running: structs through `extends`, and Python's builtin exception classes through their hierarchy. A class from `use` only covers itself (D14.28, assumed).
- For a struct, a field in a class pattern that the struct doesn't have is reported before running (D14.7). For a Python class it's reported when the arm is tried (D14.22, assumed).

## 8. Functions

### 8.1 Declarations and returns

```rust
fn grade(score: int) -> str {
    if score >= 90 { return "A" }
    return "B"
}

fn log(level: str, message: str) -> Nothing {
    print("[" + level + "] " + message)
    return                               // `-> Nothing` functions return too
}
```

- Functions are declared with `fn`: `fn grade(score: int) -> str { ... }` (D5.3).
- Functions always return through an explicit `return`. There are no implicit returns from a function's last expression (D5.1).
- Every path through a function ends in an explicit `return`, including in a function with return type `Nothing`, which uses a bare `return`. The `return` doesn't have to be the last statement: an `if`/`else` or a `match` whose branches all return also counts. Because a function can return early, this keeps every exit visible. A function that can reach its end without returning is an error. `NoReturn` functions are the exception: they never end normally (D12.11) (D5.7).
- Checking D5.7 needs a flow analysis: `if` without `else` doesn't cover every path, a `match` covers every path only when it is exhaustive, and a call to a `NoReturn` function ends its path (D5.9).
- Whether a call is to a `NoReturn` function is decided from types only: the callee is a Geode function declared `-> NoReturn`, or a name declared with a function type that returns `NoReturn`. That also covers a Python function given such a type: `const exit: fn(status: int, /) -> NoReturn = sys.exit`. Geode doesn't read Python's annotations and keeps no list of known functions (D5.22).
- A Python function that never returns but has no such type, such as `sys.exit` used directly, doesn't end a path: a `return` after the call is still required (D5.23).
- A call whose type says `NoReturn` but that does return is an error at runtime, as in D12.13 (D5.24).
- Code after a `return` in the same block gives an unreachable-code warning. This catches `return` on its own line followed by the intended value on the next line, which returns absence (D12.9) (D4.11).
- Return statements are checked against the return type before running: `return value` in a `-> Nothing` function, a bare `return` when the return type has no `Nothing` (D12.9), and any `return` in a `NoReturn` function are errors (D5.37, assumed).
- A `loop` with no `break` for it ends its path for D5.7: it can only be left through `return` or `raise`. For the same check, a `try` ends its path when its block and every `catch` block do, and a `with` when its block does (D5.39, assumed).

### 8.2 Parameters

```rust
fn greet(name: str, greeting: str = "Hello") -> Nothing { ... }
fn clamp(value: float, /, low: float, high: float, *, strict: bool = False) -> float { ... }
```

- Parameters may have default values, as in Python: `fn greet(name: str, greeting: str = "Hello") -> Nothing`. Parameters with defaults come after those without (D5.10).
- Parameters follow Python's `/` and `*` markers, in declarations and in function types: parameters before `/` are positional-only, parameters after `*` are keyword-only, and the others can be passed either way. `fn f(a: int, /, b: int, *, c: int)` (D5.11).
- There are no `*args` and `**kwargs`, in declarations or at call sites; the bare `*` marker of D5.11 is the only `*` in a parameter list. Python functions that take variadic arguments can still be called with several arguments (D5.35, assumed).

### 8.3 Default values

```rust
fn add(item: int, items: List[int] = []) -> List[int] {   // a new [] on every call
    items.append(item)
    return items
}

struct Game {
    blocks: List[Block] = []                               // a new [] for every Game
}
```

- A default value is any expression, and it's evaluated again every time it's used: on every call that leaves the parameter out, and for every new struct that leaves the field out. This applies to every default, mutable or not, so there's one rule and no shared mutable default as in Python (D5.20).
- A default can't refer to other parameters of the same function, or to other fields of the same struct. Names in a default are looked up when the default is evaluated, so a module-level `let` is read at the time of the call (D5.21).
- A default is checked in module scope: it may use module-level names and builtins, including ones declared further down the module, since it's only evaluated when it's used (D5.21) (D5.46, assumed).

### 8.4 No closures

```rust
fn above(threshold: int, x: int) -> bool {
    return x > threshold
}

let big_scores: List[int] = list(filter(above|threshold|, scores))
```

- There are no closures: no anonymous function literals and no implicit capture. A function sees only its parameters and module-level names (D5.4).
- State that a callback needs is passed in with a partial: a named function takes it as a parameter, and a partial binds it (`filter(above|threshold|, xs)`) (D5.5).
- Nested functions aren't allowed for now. They may be allowed later, without capture (D5.6).
- Common short functions that would otherwise be lambdas come from the standard library (D10.9).

## 9. Partial application

```rust
let warn: fn(message: str) -> Nothing = log|"warn"|
warn("disk almost full")                 // log("warn", "disk almost full")

let report: fn() -> Nothing = log|"info", "done"|
report()                                 // a deferred call

let on_x_axis: fn(*, x: float) -> Point = Point|y=0.0|
```

- `f|x|` creates a partial: `x` is bound and `f` is called later. `f|x|()` calls it, and `f|x|(y)` calls `f(x, y)` (D9.1).
- `f||` is an error, because it's the same as `f` (D9.2).
- Nested partials must be in parentheses, as in `f|(g|y|)|`. Inside a partial's arguments, the next `|` always closes the list (D9.3). Nested partials trigger a warning that strongly discourages them (D9.4).
- A partial's arguments are evaluated when the partial is created, not when it is called, as `functools.partial` does (D9.5).
- Partials accept keyword arguments: `f|x, key=1|`, `Point|x=0.0|` (D9.7).
- Passing a keyword at call time that the partial already bound is an error (`Point|y=0.0|(x=2.0, y=5.0)`). Python's `functools.partial` would silently replace it, so the compiler wraps the partial in a check (D9.8).
- A partial has a function type, written Rust style: `log|"warn"|` has type `fn(message: str) -> Nothing`. There's no separate `Partial` type (D9.9).
- At runtime a partial is a subclass of `functools.partial` that also enforces D9.8, so the check holds when Python code calls a Geode partial too (D9.11, assumed).

## 10. Structs

### 10.1 Declaring and creating structs

```rust
struct Point {
    x: float
    y: float = 0.0

    fn length(self) -> float {
        return (self.x ** 2 + self.y ** 2) ** 0.5
    }
}

let p: Point = Point(x=3.0, y=4.0)
p.x = 6.0
```

- Data types are declared with `struct` (D15.1).
- Fields are declared one per line with a type and an optional default (`y: float = 0.0`), following D4.1 and D8.1 (D15.2).
- A struct is created with a call and keyword arguments only: `Point(x=1.0, y=2.0)`. Positional arguments are an error (D15.3).
- Methods are declared inside the struct with `fn`. Their first parameter is `self`, which has no written type (an exception to D8.1, since its type is the struct) (D15.4).
- Fields are mutable by default (D15.5).
- Structs are strict about data types: creating a struct or assigning a field checks the value against the field's declared type, and a mismatch is an error. Values are never converted: `Point(x="1.0")` is an error, not `1.0` (D15.11).
- Strictness details: `bool` isn't accepted for an `int` or `float` field, even though Python treats `bool` as an `int`; `int` is accepted for a `float` field; collection fields are checked element by element (`List[int]`, `Dict[str, int]`) (D15.12).
- Structs are real Python classes at runtime, in the interpreter too, with `__annotations__` holding real Python types, so Python libraries that inspect classes work with them (D15.14).
- Every `fn` inside a `struct` is a method and takes `self` first; there are no static methods yet. `self` can't be reassigned (D5.36, assumed).
- At runtime a struct is a Python `@dataclass(kw_only=True)`, so it fits D15.14 (see O23). Its generated `__eq__` follows D15.19 and D10.31; for Python callers, comparing with a different type returns `NotImplemented` instead of raising. Assigning a field checks its type (D15.11), and assigning an unknown field is an error. A const struct (D15.23) also gets a `__hash__` over its fields and rejects field assignment once it's created (D15.16, assumed).

### 10.2 Variants

Types with variants are unions of structs, declared with `type` (D15.7), and unions have no methods of their own for now (D15.8); see [section 3.3](#33-unions-and-type-aliases).

### 10.3 Inheritance

```rust
struct Point3D extends Point {
    z: float = 0.0

    fn length(self) -> float {
        let flat: float = super().length()
        return (flat ** 2 + self.z ** 2) ** 0.5
    }
}

struct NotFound extends Exception {
    name: str
}
```

- Single inheritance: a struct may extend one base, which is either a Python class or another struct. There's no multiple inheritance (D15.9).
- A base is written with `extends`: `struct Admin extends User { ... }` (D15.10).
- A struct may redefine a method of its base (overriding). The base's version is called with `super()`, as in Python (D15.13).
- A struct that extends another struct inherits its fields and methods, and may not redeclare a base field. A struct that extends a Python class calls the class's `__init__()` without arguments after setting its fields. A struct whose base comes from `use` is created when top-level code reaches its declaration, because the `use` must run first. `super()` works only inside methods (D15.18, assumed).

### 10.4 Equality

```rust
struct Version {
    major: int
    minor: int
    label: str

    fn __eq__(self, other: Version) -> bool {
        return self.major == other.major and self.minor == other.minor
    }
}
```

- Structs compare their fields by default: two `Point`s are equal when all their fields are equal. Comparing two different struct types, including a struct with its base or a struct extending it (`Point` with `Point3D`), is an error under D10.15 (D15.19).
- A struct may replace the default comparison with its own `__eq__` method, which takes the same struct type and returns `bool`: `fn __eq__(self, other: Point) -> bool`. `!=` follows from it automatically. Because D10.15 is checked first, the method only receives structs of its own type (D15.20).
- A struct's own `__eq__` (D15.20) is checked before running: exactly one parameter after `self`, typed with the struct itself, and the return type `bool` (D15.31, assumed).
- A struct gets the field-by-field `__eq__` of D15.19 only when neither it nor a struct it extends defines its own `__eq__`; otherwise the inherited method is used, as in Python (D15.32, assumed).

### 10.5 Const structs

```rust
const struct Point {
    x: float
    y: float
}

let seen: Set[Point] = [Point(x=0.0, y=0.0)]
let moved: Point = replace(origin, x=2.0)    // `use geode.std.replace`
origin.x = 1.0                               // error: `Point` is a const struct
```

- `const struct` declares a struct whose fields can't be reassigned after it's created. Like a `const` variable (D13.3) this is shallow: an object held in a field keeps its own mutability. Assigning a field of a const struct is an error. Const structs are hashable by their fields, so they can be `Set` elements and mapping keys (D15.23).
- Every field of a const struct must have a hashable type. Allowed: `int`, `float`, `str`, `bool`, `Nothing`, other const structs, and `Tuple`s and unions made only of allowed types. `List`, `Set`, `Dict`, ordinary structs and `object` are an error. Geode's own types are known from the source, so this is checked before the program runs, with no tracking of values (D15.29).
- A field whose type is a Python class gives a warning that the type may not be hashable. Geode doesn't check Python classes for now (D15.30).
- Immutability is declared on the struct as a whole, never per field, so adding a field can't silently make a type unhashable. `const` on a single field is an error (D15.24).
- A const struct may only extend another const struct, and an ordinary struct can't extend a const struct (D15.25).
- An error struct can't be const: `const struct X extends Exception` is an error, because Python changes exceptions after they're raised (`__traceback__`, `__context__`, notes). D15.25 already rules out a Python base; this rule gives the specific message (D15.26).
- A const struct can't define `__eq__`, because Python makes a class with its own `__eq__` unhashable unless it also defines `__hash__`, which isn't allowed (D15.22). See O37 (D15.27).
- `geode.std.replace(value, field=...)` returns a copy of a struct with the given fields changed. It takes keyword arguments only and checks them like construction (D15.3, D15.11). It works on every struct and is the way to "change" a const struct. The name is provisional (O38) (D15.28).
- At runtime a const struct accepts field assignment only while it's being created; afterwards assignment is an error (D15.23). Its `__hash__` combines its type and its field values, and its `__eq__` is the default one (D15.19, D15.27) (D15.33, assumed).

### 10.6 Special methods

- Methods that implement operators and Python protocols use Python's own names (`__eq__`, `__enter__`, `__iter__`, ...), so they need no translation for interop (D15.21).
- For now only `__eq__` may be defined. Any other double-underscore method is an error that says it isn't supported yet. More are added when needed (for example `__enter__`/`__exit__` for structs used with `with`, or `__hash__` together with O37) (D15.22).

## 11. Errors and cleanup

### 11.1 Raising errors

```rust
struct ParseError extends Exception {
    text: str
}

fn parse_age(text: str) -> int or raises ParseError {
    if not text.isdigit() { raise ParseError(text=text) }
    return int(text)
}

fn read_config(path: str) -> Config or Nothing or raises ParseError or OSError { ... }
```

- Errors are Python exceptions. `raise` raises one, and it propagates up through the callers until something catches it; if nothing does, the program stops with that error. There's no `Result` type and no `?` operator (D16.1).
- An error type is a struct that extends a Python exception class (`struct ParseError extends Exception { ... }`, D15.9) or a Python exception class itself (D16.2).
- A function lists the errors it raises itself in its return type, after `raises`: `fn parse_age(text: str) -> int or raises ParseError`. Only errors raised by the function's own `raise` statements must be listed, including re-raises (D16.11). Errors that propagate from calls, or from operations such as `xs[i]`, don't need to be listed, because handling every possible exception would need far too many cases (D16.3).
- `raises` appears once, at the end of the return type, and every type after it is an error: `-> Config or Nothing or raises ParseError or IoError`. A non-error type after `raises` is an error. `raises` is only allowed in return types and function types (D16.4).
- An error type listed after `raises` that the function can't raise (no `raise` of that type in the function) is an error (D16.20).
- A `NoReturn` function may have a `raises` part (`-> NoReturn or raises RuntimeError`): it either runs until the program stops or raises. This is the one case where `NoReturn` is combined with anything (D12.12) (D16.5).
- Before the type checker exists, the type of a `raise` is known when it raises a constructor call of a class (`raise ParseError(text=t)`, `raise ValueError("x")`), a class itself, or a variable or `catch` binding with a written type. Raising anything else is an error that asks for one of these forms, so D16.3 can always be checked (D16.24, assumed).
- A raised type is covered by a listed type (D16.3) when it is the same class or, as far as is known before running, a subclass of it. For a struct the chain of `extends` is followed; builtin exception classes use Python's hierarchy; a class from `use` is only covered by its own name (D16.25, assumed).
- A `raise` inside a `try` whose `catch` clause catches that type in the same function doesn't leave the function, so it doesn't need to be listed after `raises`. A re-raise (`raise err`) inside the `catch` does (D16.11) (D16.26, assumed).

### 11.2 Catching errors

```rust
type InputError = ParseError or ValueError or TypeError

fn safe_age(raw: str) -> int {
    try {
        return parse_age(raw)
    } catch err: ParseError {
        print("bad age: " + err.text)
        return 0
    } catch _: ValueError or TypeError {
        return -1
    }
}
```

- Errors are caught with typed `catch` clauses: `try { ... } catch err: ParseError { ... }`. Clauses are tried in order and the first one whose type matches runs. An error that no clause catches keeps propagating (D16.7).
- The type in a `catch` may be a union (`catch err: ValueError or TypeError`) or a union alias (`type InputError = ...`, D15.7). Every type in it must be an error type (D16.8).
- `err` is a binding with a type, not a pattern, and exists only inside its `catch` block (D13.7). To take an error apart, write an explicit `match` on it inside the block; that `match` is checked against every type in the clause (D16.9).
- `catch _: ValueError` catches without binding a name, for a block that doesn't use the error (D16.10).
- `raise X from err` raises `X` with `err` as its direct cause, as in Python: `catch err: ValueError { raise ConfigError(path=path) from err }`. The cause must have an error type and can be any error value, not only a `catch` binding. Python's traceback then shows the original as "the direct cause", not as an error "during handling". The outer error is what the function raises, so D16.3 is unchanged. There's no form that hides the original, such as Python's `from None` (D16.21).
- Inside a `catch` block, `raise err` raises the caught error again. Like every `raise`, it must be listed in the function's `raises` part (D16.3) (D16.11).
- A `catch` clause that can never run, because an earlier clause catches the same type or a base class of it, gives a warning (D16.12).
- `raise`, `raises`, `try`, `catch` and `with` are keywords, and `finally` is reserved (D16.17) (D16.13).
- `from` is a keyword, used only in `raise ... from`. Python's `from x import y` is an error that explains Geode uses `use` instead: `use x.y` (D16.22).
- Every `try` needs at least one `catch`. A `catch` without a type, or with a type that isn't an error type, is an error. A class from `use` is accepted as an error type until the type checker exists (D16.27, assumed).

### 11.3 Cleanup with `with`

```rust
use typing.TextIO

with f: TextIO = open(path) {
    return f.readline()
}

with src: TextIO = open(a), dst: TextIO = open(b, "w") {
    dst.write(src.read())
}

with (
    conn: Connection = sqlite3.connect(path),
    cur: Cursor = conn.cursor()
) {
    cur.execute("SELECT 1")
}
```

- Guaranteed cleanup uses `with`: `with f: TextIO = open(path) { ... }`. The resource's `__exit__` runs when the block ends, whether normally or because of an error. The binding has a type (D8.1) and exists only inside the block (D13.7) (D16.15).
- A `with` may hold several resources, separated by commas as in Python. For several lines, the list goes in parentheses, where line breaks are ignored (D4.7). Resources are entered left to right and closed in reverse order; if a later one fails to open, the earlier ones are still closed. A later resource may use an earlier one. `_` names a value the block doesn't use (`with _: Lock = lock { ... }`). Commas are used rather than Java's `;`, because `;` already separates statements (D4.3) (D16.16).
- There's no `finally`. Writing one after a `try` is an error that explains the decision and what to do instead, for example: "`finally` isn't part of Geode. Use `with` so the resource cleans up after itself. For a one-off cleanup step, register it on a `contextlib.ExitStack`: `with stack: ExitStack = ExitStack() { stack.callback(conn.close) ... }`." `finally` is a reserved word, so it can't be used as a name either (D16.17).
- A warning tells the user to use `with` when a context manager is created and then neither used in a `with`, returned from the function, stored in a struct field or collection, nor passed to a call. Before the type checker exists the check uses a list of known resource functions (`open`, `socket.socket`, `sqlite3.connect`, `tempfile.TemporaryFile`, ...); the type checker extends it to every type with `__enter__` and `__exit__` (D16.18).
- The name in `with name: T = expr` is bound to the value of `expr.__enter__()`, as with Python's `as`. The value is checked against `T` (D8.12) (D16.28, assumed).
- The known resource functions for D16.18 are `open`, `socket.socket`, `socket.create_connection`, `sqlite3.connect`, `tempfile.TemporaryFile`, `tempfile.NamedTemporaryFile`, `tempfile.TemporaryDirectory`, `zipfile.ZipFile` and `tarfile.open`, whether called through the module (`sqlite3.connect(...)`) or a name bound by `use` (`connect(...)`). A resource stored in a `let` counts as used when the variable is used in one of the allowed ways (D16.29, assumed).

## 12. Modules and imports

```rust
use pandas as pd
use operator.attrgetter
use geode.std.ops.(any_of, mul, bit_or as bool_mask)
use geode.std.ops.(
    all_of,
    floor_div
)
```

### 12.1 `use`

- Imports use `use`, following Rust: `use operator.attrgetter`. Python's `import a.b.c` binds `a`, while Geode binds the last part, so a different keyword avoids a false friend (D18.1).
- Paths use `.`, as in Python module names (`geode.std.ops`), not Rust's `::`. `use a.b.c` binds the last part, `c` (D18.2).
- `as` renames: `use pandas as pd`, `use geode.std.ops.bit_or as bool_mask` (D18.3).
- Several names from one module go in a parenthesised group: `use geode.std.ops.(any_of, mul, bit_or as bool_mask)`. Parentheses rather than Rust's braces, because `{` only opens blocks (D4.2) and line breaks inside `( )` are ignored (D4.7), so a group may span several lines (D18.4).
- `self` in a group binds the module itself too: `use geode.std.(self, ops)` binds `std` and `ops` (D18.5).
- In `use a.b.c`, `c` may be a name defined in module `a.b` or a submodule of it. The name is looked for first, then the submodule, as Python's `from a.b import c` does (D18.6).
- There are no glob imports (`use a.b.*`): every imported name is written out (D18.7).
- `use` is a keyword. `import` is reserved and unused: writing it is an error that suggests `use` and explains that `use` binds the last part of the path (D18.8).
- Re-exporting (Rust's `pub use`) is designed together with module exports (O16). There's no `mod` declaration: modules come from files, as in Python (D18.9).
- There are no relative imports for now (see O36): every `use` path starts from a top-level module on `sys.path`, which includes the program's directory (D18.21, assumed).
- An item in a `use` group is a single name, `self`, or either of them with `as`. Groups don't nest. A trailing comma is allowed (D18.22, assumed).
- `use` is only allowed at module level (D5.40) (D18.23, assumed).
- Every module-level name is visible to modules that `use` it, as in Python, until module exports are designed (O16). Module-level names and builtins can be shadowed inside functions (D13.6) (D18.17, assumed).

### 12.2 Finding modules

- `geode.*` always resolves to Geode itself. No project module can shadow it (D18.11).
- Every other name is looked up in Python's own `sys.path` order (the program's directory, then the standard library, then installed packages), with `.geo` files recognised at each location. Geode and Python therefore always find the same file, so a module is never loaded twice under one name (D18.12).
- A `.geo` and a `.py` module with the same name in the same location is an error, from Geode's `use` and from Python's `import` alike. Neither wins silently; during a partial rewrite the old file is removed or renamed (D18.13).
- A top-level Geode module whose name is also a Python standard library module (`random.geo`, `json.geo`, checked against `sys.stdlib_module_names`) is an error: a name that generic deserves a better one. Modules inside a package (`myapp/json.geo`, used as `myapp.json`) don't shadow anything and are fine (D18.14).
- Until the type checker exists, names that come from `use` aren't checked further before running: their attributes, signatures and `NoReturn` status are unknown, because no module is loaded during checking (D18.19, assumed).

### 12.3 Programs and module-level code

```rust
use sys

fn main_score(args: List[str]) -> int { ... }   // functions are hoisted

print(main_score(sys.argv[1:]))          // top-level statements run in order
```

- A program is its module: `geo file.geo` runs the top-level statements from top to bottom. There's no `main` function. Extra command-line arguments are in `sys.argv` (D18.20, assumed).
- `fn`, `struct`, `type` and `use` appear only at module level (methods are the only functions inside a struct). `fn`, `struct` and `type` are hoisted, so they can be used above their declaration. `let`, `const` and `use` must come before their first use in top-level code; a function that reads a module-level variable that isn't initialized yet gets a runtime error (D5.40, assumed).

## 13. Builtins and the standard library

### 13.1 Builtins

- A small set of builtins, available without `use`, which can be extended later: `print`, `input`, `open`, `len`, `range`, `enumerate`, `zip`, `map`, `filter`, `sorted`, `reversed`, `min`, `max`, `sum`, `abs`, `round`, `repr`, the conversions `int`, `float`, `str`, `bool`, `list`, `set`, `tuple`, `dict`, and `assert_never` (D19.1).
- The common exception classes are builtins too, so `raise` and `catch` need no `use`: `Exception`, `ValueError`, `TypeError`, `KeyError`, `IndexError`, `RuntimeError`, `OSError` (D19.2).
- Python builtins outside this set aren't available by name. Some are replaced by Geode features: `isinstance`/`issubclass` by `is` (D10.13), `id` and identity by `geode.std.same` (D10.14), `pow` by `**`. Dynamic ones are left out on purpose: `eval`, `exec`, `compile`, `globals`, `locals`, `vars`, `getattr`, `setattr`, `delattr`, `hasattr`, `__import__` (D19.3).
- Any other Python builtin can still be used explicitly through the `builtins` module: `use builtins.hex` (D19.4).
- Type-only names used as values are an error: "`Nothing` is a type, not a value" (D12.1), and likewise for `List`, `Set`, `Tuple`, `Dict`, `Iterable`, `Never` and `NoReturn` (D19.8, assumed).
- A Python builtin that isn't in D19.1 or D19.2 gets an error with a hint: `use builtins.hex`, or the Geode replacement from D19.3 (`is`, `geode.std.same`, `**`) (D19.9, assumed).

### 13.2 The standard library

- The stdlib lives in the `geode.std` namespace, the same name in Geode and in Python, so it can't be mistaken for a Python package. Example: `use geode.std.ops.bit_or as bool_mask` (D10.3).
- Stdlib functions are named after what they do (`bit_or`, `bit_and`, `union`), not after the character (D10.4).
- There are variadic helpers for combining several conditions: `any_of(a, b, c)` and `all_of(a, b, c)`, built from `functools.reduce` and `operator.or_`/`operator.and_` (D10.5).
- Common short functions that would otherwise be lambdas live in a helper module of `geode.std`, like Python's `operator` and `functools`: operator functions (`mul`, `add`, ...), attribute and item getters, and similar. Module names are chosen when the stdlib is built (D10.9).
- Also in the stdlib: `geode.std.ops.bit_or` (D10.8), `geode.std.ops.floor_div` (D10.10), `geode.std.same` (D10.14), `replace` (D15.28), `geode.std.py.none` for passing `None` to Python (D12.20), `geode.std.py.unchecked` (D8.20), and `AbsentError` (D12.18).
- The stdlib source lives in `src/geode/std/`, so the folder matches the import name. It can be written in Python first and ported to Geode later (D10.6).
- The stdlib modules are `geode.std` itself (`same`, `replace`, `AbsentError`), `geode.std.py` (`none`, `unchecked`), `geode.std.ops` (operator functions such as `add`, `mul`, `floor_div`, `bit_or`, `bit_and`, `union`, `any_of`, `all_of`, and the getters `attrgetter`, `itemgetter`, `methodcaller`) and `geode.std.func` (`reduce`, `identity`, `compose`). They mirror Python's `operator` and `functools` (D10.29, assumed).

---

# Part II: implementation

## 14. Python interop

The goal is to let users rewrite a Python codebase in Geode one piece at a time.

- Geode code can import Python modules, for example `use numpy` (D3.1).
- Python code can import `.geo` modules, via an import hook (a `sys.meta_path` finder plus a loader). The loader interprets the file in phase 1 and compiles it in phase 2 (D3.2).
- The unit of mixing is the module. Mixing Geode and Python inside one file is out of scope (D3.3).
- A collection literal passed to a Python function, where no Geode type applies, becomes a Python `list` (D3.4).
- At runtime, Geode values are ordinary Python objects (D2.4), absence is Python's `None` (D12.5), errors are Python exceptions (D16.1), and structs are real Python classes (D15.14).
- Module lookup follows Python's `sys.path`, so Geode and Python always find the same file (D18.12).
- `import geode` installs the import hook of D3.2, so Python code needs one line before importing `.geo` modules. `geo` installs it before running a program (D18.18, assumed).

## 15. Architecture

- **Phase 1:** a tree-walking interpreter written in Python, so lexing and parsing can be developed in an easy way (D2.1).
- **Phase 2:** a compiler that turns Geode into Python AST (`ast` module nodes), which CPython's `compile()` then turns into bytecode. Geode features that Python lacks, such as static typing, live in this compiler (D2.2).
- Geode never emits CPython bytecode directly, because the bytecode format changes with every Python minor version (D2.3).
- At runtime, Geode values are ordinary Python objects (`int`, `str`, `list`, callables and so on), not wrapper classes. This gives Python interop even in the interpreter and makes the switch to the compiler mostly mechanical (D2.4).
- The lexer, parser and AST are shared by the interpreter and the compiler. Only the backend changes (D2.5).
- The interpreter is the reference implementation. The compiler's output must match the interpreter's output on the same programs, which is checked with differential tests (D2.6).
- Generated Python AST carries line and column numbers from the `.geo` source, so tracebacks point into Geode code (D2.7).

## 16. Compiler notes

How Geode constructs become Python in phase 2:

| Geode | Python | ID |
|---|---|---|
| Collection literal | `ast.List`, `ast.Set`, `ast.Tuple` or `ast.Dict`, depending on its type | D7.6 |
| `f\|x\|` | `functools.partial(f, x)`, wrapped in a check when keywords are bound (D9.8) | D9.6 |
| Calls to known stdlib operators | Optionally the operator itself (`ast.BinOp(op=ast.BitOr())`) | D10.7 |
| `x is T`, `x is Nothing`, `same(a, b)` | `isinstance(x, T)`, `x is None`, `a is b` | D10.18 |
| A parameter default (D5.20) | A private sentinel as the Python default, and `if p is _sentinel: p = <default>` at the start of the function. Python callers work normally; `inspect.signature` shows the sentinel | D5.20 |
| A struct field default (D5.20) | `field(default_factory=lambda: <default>)` | D5.20 |
| `x ?? y`, `x !! "msg"` | `t if (t := x) is not None else y`, and the same with a call that raises `AbsentError("msg")`, using a fresh temporary name | D12.14, D12.17 |
| Locals | Python locals with the same name, without renaming; sibling blocks share one Python variable | D13.9 |
| A local that shadows a module-level name or builtin (allowed by D13.6) | Renamed, for example `count` to `count_1`. Python treats a name assigned anywhere in a function as local to the whole function, so without renaming, earlier reads of the module-level name or builtin would fail with `UnboundLocalError`. | D13.9 |
| `match` | Python's `match` statement | D14.3 |
| `match e as name: T { ... }` | `name = e` followed by `match name:` | D14.9 |
| Class patterns, value patterns | Python keyword patterns (`case Point(x=0.0, y=y):`), so no `__match_args__` is needed. A dotted name is a Python value pattern; a bare name or a literal Geode can't express directly becomes a capture with a guard (`case _v if _v == QUIT:`) | D14.7, D14.5 |
| `raise`, `raise X from err`, `try`/`catch` | Python's `raise`, `raise X from err` and `try`/`except`; a union or alias in a `catch` becomes a tuple of classes: `except (ParseError, ValueError) as err:` | D16.14 |
| `with` | Python's `with` statement | D16.19 |
| `use a.b.c`, a group, `use pandas as pd` | `from a.b import c`, one `from a.b import x, y as z`, `import pandas as pd` | D18.10 |
| Structs | Open: see O23 | |

## 17. Tooling and diagnostics

- The project uses uv, Python 3.14, ruff for linting and formatting, and ty for type checking (D11.2).
- Examples live in `examples/` at the repository root, not in `src/` (D11.3).
- Warnings (D11.1):
  - duplicate elements in a `Set` literal (D11.1)
  - nested partials (D9.4)
  - unreachable code after `return` (D4.11)
  - a `catch` clause that can never run (D16.12)
  - a context manager that isn't used in `with`, returned, stored or passed on (D16.18)
- Errors come with hints where a common mistake is likely, for example `=` instead of `==` (D6.4), chained comparisons (D10.11), single quotes (D17.2), `finally` (D16.17), `import` (D18.8) and `from ... import` (D16.22).
- Diagnostics are printed as `file:line:column: error: message` (or `warning:`), followed by the source line with a `^` marker and an optional `hint:` line, like rustc and gcc (D11.4, assumed).
- The lexer and the parser stop at the first error. The checks after parsing (names, scopes, flow, structs, errors) report every error they find. Error recovery in the parser can come later (D11.5, assumed).
- Warnings don't stop a program. `geo` prints them to standard error; when Python imports a `.geo` module they are Python `warnings` (D11.6, assumed).
- The unreachable-code warning (D4.11) is also given after `break`, `continue`, `raise`, an endless `loop`, and a statement whose paths all end (an `if`/`else` that returns in both branches) (D11.7, assumed).
- The nested-partial warning (D9.4) is given for a partial inside another partial's arguments (`f|(g|y|)|`), the case D9.3 needs parentheses for. A partial of a partial (`(f|x|)|y|`) isn't warned about (D11.8, assumed).
- Duplicate keys in a mapping literal give a warning, like duplicate `Set` elements (D11.1), since Python keeps only the last value (D11.9, assumed).
- Words from other languages get an error with a hint: `while`, `elif`, `def`, `class`, `lambda`, `except`, `None`, `null`, `nil`, `&&`, `||` and `!` (for example "there's no `while`; use `for` or `loop`") (D11.10, assumed).
- Errors raised by the interpreter itself are `geode.GeodeRuntimeError`, and failed type checks are `geode.GeodeTypeError` (also a Python `TypeError`), so Python callers and `catch err: TypeError` can catch them. `geo` shows the file, line and column, the source line and a Geode traceback (D16.23, assumed).

---

## Appendix A: superseded decisions

These decisions were made earlier and later replaced. They're kept so that their IDs stay meaningful.

| ID | Former decision | Replaced because |
|---|---|---|
| D6.5 | Assignments are allowed inside blocks used as values. | Blocks don't produce values (D5.2). |
| D6.7 | The compiler adds `nonlocal` when a closure assigns to an outer variable. | There are no closures (D5.4). |
| D6.11 | Closures may reassign variables of the enclosing function. | There are no closures (D5.4). Shared state goes through a mutable object or return values. |
| D5.13 | A default value must be immutable: a number, string, `bool`, a `Tuple` of these, or `MISSING`. | Defaults are evaluated on every call (D5.20), so a mutable default is no longer shared. |
| D5.14 | A mutable default uses the sentinel `MISSING` and a guard at the start of the function that replaces it. | Not needed with D5.20. |
| D5.15 | A `MISSING` parameter must be replaced on every path before it's used. | `MISSING` is gone (D5.20). |
| D5.16 | The sentinel is named `MISSING`, of type `Missing`. | `MISSING` is gone (D5.20). |
| D5.19 | At runtime `MISSING` is poisoned and raises a clear error when used. | `MISSING` is gone (D5.20). |
| D15.6 | Patterns may match struct fields by position, in declaration order: `Point(x, y)`. | Class patterns match by name only (D14.7): positional binding silently changes meaning when fields are reordered, and Python classes often don't define `__match_args__`. |
| D13.10 | A loop variable captured by a closure gets a fresh binding on every pass. | There are no closures (D5.4), and partials evaluate their arguments right away (D9.5), so `callbacks.append(print\|i\|)` stores the current `i`. |
| D4.16 | `else` must be on the same line as the `}` before it. | An interpreter assumption, replaced by D4.14. |
| D4.17 | Every block's `{` must be on the same line as the token before it. | An interpreter assumption, replaced by D4.14. |
| D5.33 | Parameters have no default values for now. | An interpreter assumption, replaced by D5.10. |
| D5.34 | Geode functions can be called with keyword arguments by parameter name. | An interpreter assumption, replaced by D5.11. |
| D9.10 | In a function type, a named parameter is a keyword parameter and an unnamed one is positional. | An interpreter assumption, replaced by D5.11, D5.12. |
| D10.20 | Comparisons can't be chained. | An interpreter assumption, replaced by D10.11. |
| D10.21 | There's no floor-division operator; floor division is `geode.std.ops.floor_div`. | An interpreter assumption, replaced by D10.10. |
| D10.23 | The operands of `and`, `or` and `not` must be `bool`. | An interpreter assumption, replaced by D10.12. |
| D10.25 | `==` is Python's equality. | An interpreter assumption, replaced by D10.15 to D10.17. |
| D10.26 | `is` is a type test; identity is `geode.std.ops.same`. | An interpreter assumption, replaced by D10.13, D10.14. |
| D10.28 | `name=value` inside call parentheses is a keyword argument. | An interpreter assumption, replaced by D6.12. |
| D16.31 | `raise` raises an exception value and ends its path. | An interpreter assumption, replaced by D16.1. |
| D16.32 | Errors can't be caught in Geode yet: there's no `try`. | An interpreter assumption, replaced by D16.7. |
| D17.14 | Booleans are written `True` and `False`, as keywords. | An interpreter assumption, replaced by D17.1. |
| D17.9 | String escapes are `\n`, `\t`, `\r`, `\0`, `\\`, `\"`, `\xHH` and `\u{H...}`. | An interpreter assumption, replaced by D17.3, D17.4. |
| D18.15 | There's one import form: `import a.b.c`, binding the last part. | An interpreter assumption, replaced by D18.1 to D18.6. |
| D18.16 | A `.geo` file wins over a `.py` file with the same name. | An interpreter assumption, replaced by D18.11 to D18.14. |
| D19.5 | The builtin exception classes are `Exception`, `ValueError`, `TypeError`, `KeyError`, `IndexError`, `LookupError`, `RuntimeError`, `ArithmeticError`, `ZeroDivisionError`, `AssertionError`, `NotImplementedError`, `OSError` and `FileNotFoundError`. | An interpreter assumption, replaced by D19.2. |
| D19.6 | The builtin functions are Python's common builtins, without `isinstance`, `type`, `id`, `getattr`, `setattr`, `eval`, `exec` and `globals`. | An interpreter assumption, replaced by D19.1, D19.3. |
| D19.7 | `assert_never` is a builtin. | An interpreter assumption, replaced by D19.1. |
| D17.13 | After `.` (attributes and `use` paths) and as the name of a keyword argument, a Geode keyword that isn't a Python keyword is accepted as a name: `event.type`, `f(type=1)`, `re.match`. Python libraries use these names, and they can't be ambiguous there. | An interpreter assumption, replaced by D17.5. |
| D8.11 | `Any` accepts every value except absence; `Any or Nothing` accepts everything. This keeps D12.5 even for untyped Python values. | An interpreter assumption, replaced by D8.22. |
| D8.17 | Classes from Python's `typing` module (`use typing.TextIO`, `typing.BinaryIO`) only describe a value for the type checker; at runtime they only check that the value isn't absent. `open()` returns an `io.TextIOWrapper`, which isn't an instance of `typing.TextIO`. | An interpreter assumption, replaced by D8.18 to D8.20. |
| D12.24 | `None` is passed into Python (D12.7) with `geode.std.nothing.none`, a constant holding `None`: `use geode.std.nothing.none`, then `sorted(xs, key=none)`. | An interpreter assumption, replaced by D12.20. |
| D12.25 | A variable is made absent by assigning `geode.std.nothing.none`; there's no `clear` statement. | An interpreter assumption, replaced by D12.21. |
| D12.26 | The default and the accept-the-error forms are functions, not syntax: `or_else(value, fallback)` and `expect(value, "message")` in `geode.std.nothing`. There's no `??` or `.expect()` method yet. | An interpreter assumption, replaced by D12.14 to D12.18. |
| D14.23 | The patterns are: wildcard `_`, capture `name`, literals (numbers, negative numbers, strings, `True`, `False`), `Nothing`, and class patterns `Circle(r)`, `Point(x, y)`, `Point(x=0.0, y=py)` and `Circle()`. Positional sub-patterns follow the field order (D15.6). Literal patterns follow D10.15: `1` doesn't match `True`. | An interpreter assumption, replaced by D14.4 to D14.7. |
| D14.24 | A bare name in a pattern is always a capture, except `_` and `Nothing`. A bare struct or type name (`Circle =>`) is an error that suggests `Circle()`, which avoids Python's silent-capture trap. | An interpreter assumption, replaced by D14.4, D14.5, D14.8. |
| D14.25 | A builtin type in a class pattern matches the type and binds the whole value, as in Python: `int(n)`. Following D8.10, `int()` doesn't match `True`. | An interpreter assumption, replaced by D14.7, D14.9. |
| D14.19 | Until the type checker exists, a `match` counts as exhaustive for D5.9 when an arm is a capture or `_`, or when the subject is a variable whose written type is a union of structs or classes (also through a `type` alias, and including a `catch` binding, D16.9), `bool`, or `T or Nothing`, and the arms cover every case with sub-patterns that are all captures or `_`. | An interpreter assumption, replaced by D14.10 to D14.13. |
| D14.20 | A value that no arm matches is a runtime error; Python would silently do nothing. | An interpreter assumption, replaced by D14.14. |
| D5.38 | Until the type checker exists, the flow analysis (D5.9) recognizes a call to a `NoReturn` function only when it's a statement that calls, by plain name, a module-level `fn` declared `-> NoReturn` (with or without `raises`) or the builtin `assert_never`. Imported functions aren't recognized yet. | An interpreter assumption, replaced by D5.22, D5.23. |
| D5.41 | `MISSING` and its type `Missing` are part of the language, like `Nothing`: they need no `use`. At runtime `MISSING` is a single poisoned object (D5.19). | An interpreter assumption, replaced by D5.20. |
| D5.42 | `MISSING` is only allowed as a parameter default. Struct fields don't need it, because a field default is evaluated again for every struct (D15.17). | An interpreter assumption, replaced by D5.20. |
| D5.43 | A default is a literal: a number (also negative), a string, `True`, `False`, a `Tuple` literal of these (`= [0, 0]` for a `Tuple` parameter) or `MISSING`. A name, even of a `const`, isn't allowed (D5.13). | An interpreter assumption, replaced by D5.20, D5.21. |
| D5.44 | Before the type checker exists, the D5.15 check knows that a parameter is replaced after `if p is Missing { p = ... }`, inside `if p is not Missing { ... }`, and after `if p is Missing { return }` (or `raise`). Any other read of the parameter while it may still be `MISSING` is an error. | An interpreter assumption, replaced by D5.20. |
| D15.15 | There are no `const` fields and no frozen structs for now: all fields are mutable (D15.5), and structs aren't hashable, so they can't go in a `Set` or be mapping keys (see O21). | An interpreter assumption, replaced by D15.23 to D15.30. |
| D15.17 | A field default is evaluated again for every new struct, so `tags: List[str] = []` never shares one list between structs. Defaults may only use module-level names. | An interpreter assumption, replaced by D5.20. |
| D16.30 | An error raised inside a `catch` block keeps the caught error as its context, as Python does automatically. There's no `raise ... from` form yet. | An interpreter assumption, replaced by D16.21. |
| D14.21 | An absent subject matches only `Nothing`, `_` and `let` captures. Against a value or literal pattern it doesn't match, instead of being an error under D10.15 and D10.30, so arms for values and for `Nothing` can come in any order. | An interpreter assumption, replaced by D14.15. |

---

## Open questions

| ID | Question | Notes |
|---|---|---|
| O37 | A const struct can't define `__eq__` (D15.27) only because of how Python ties `__eq__` to `__hash__`. That exposes the implementation to the user and is considered bad design. Find a rule that doesn't depend on it, for example deriving the hash from the same fields `__eq__` compares, or letting a struct declare its equality fields instead of writing `__eq__`. | Noted as a design problem; D15.27 holds until it's solved. |
| O38 | A better name for `geode.std.replace` (D15.28). | `replace` is used for now. |
| O23 | What structs compile into: a Python `@dataclass` (with `kw_only=True` and `__match_args__` for patterns), a plain class, or something else. | Left open for now. Assumed for the interpreter: D15.16. |
| O36 | Relative imports (Python's `from . import x`). Geode's `super` already means the base class (D15.13), so Rust's `super::` doesn't fit. | Left for later. Assumed for the interpreter: D18.21. |
| O16 | Module exports: how a module exposes functionality to other modules, and whether module-level names may be shadowed inside functions (D13.6). | Assumed for the interpreter: D18.17. |
| O41 | Structs as context managers: D15.22 forbids `__enter__` and `__exit__`, so a struct can't own a resource's setup and cleanup. Allow them next? | Found by the game on the `interpreter` branch. The workaround, `ExitStack` with `callback`, works but is clumsy. |
| O47 | Whether to add tuple unpacking, and if so where (`for`, `let`, function results) and in what form, given that every binding has a written type (D8.1). | Found by the game on the `interpreter` branch: `for i, x in enumerate(xs)` currently needs indexing. Assumed for the interpreter: D6.15. |
| O52 | String formatting: f-strings (`f"radius {r}"`) or another form of interpolation, format specs (`{x:.2f}`), escaping braces, and how they combine with the reduced escape set (D17.3, D17.4). | The spec has no string formatting yet; examples would otherwise need `+` and `str(...)`. Assumed for the interpreter: D17.8. |
| O53 | A warning before the program runs for known `typing` classes that always need `unchecked` (D8.19), such as `typing.TextIO`, `typing.BinaryIO` and `typing.IO`, used as a struct field or loop variable type. | Suggested while deciding O44. |
| O54 | Python `Enum` classes as finite types for exhaustiveness (D14.11): covering every member would count as exhaustive. | Suggested while deciding O51. |
| O55 | `object` gets around D8.22: as a declared type it accepts every value that isn't absent, so at runtime it works like `Any` until the type checker exists. Forbid it as a declared type, warn about it, or accept it? | Found by the interpreter on the `interpreter` branch. |
| O58 | D12.20 allows `geode.std.py.none` only as an argument to a Python function, but for method calls (`obj.method(none)`) it can't always be known before running whether the method is Geode or Python. How should this be decided? | Found by the interpreter on the `interpreter` branch. The interpreter assumed every call that isn't to a Geode function or struct known by name counts as a Python call (D12.28 there). Assumed for the interpreter: D12.28. |
| O59 | The hint for a failed `typing` check (D8.19) suggests `io.TextIOBase`, which only fits text files; `open(path, "rb")` returns a binary stream. The hint should depend on the type (`BinaryIO` suggests `io.BufferedIOBase`), or be phrased more generally. | Found by the interpreter on the `interpreter` branch. |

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
- [x] `raise X from err` with an error-typed cause; `from x import y` is an error with a hint (D16.21, D16.22)
- [x] `unset` is a keyword, and `del` is reserved with a hint (D12.23)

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
- [x] No `*args`; methods take `self` first; return statements are checked against the return type (D5.35 to D5.37)
- [x] The flow analysis knows that endless `loop`s, `try` and `with` end a path (D5.39)
- [x] `fn`, `struct`, `type` and `use` only at module level, with hoisting (D5.40, D18.23)
- [x] Calls to known Geode functions and structs are checked before running (D5.45)
- [x] Assignment targets, no tuple unpacking, no reassigning module-level variables in functions, `const` needs a value (D6.14 to D6.17)
- [x] Builtin type names, lowercase collection types rejected, any type in `type` aliases, parentheses in types (D8.8, D8.9, D8.14, D8.15)
- [x] Operator precedence, no unary `+`, `is` with a single type, slices, `x is y` hint (D10.19, D10.22, D10.24, D10.27, D10.33)
- [x] `==` is checked before running where both kinds are known (D10.32)
- [x] Top-level blocks follow D13.4, and names are resolved by position (D13.12, D13.13)
- [x] No guards or or-patterns (D14.18)
- [x] A struct's own `__eq__` signature is checked (D15.31)
- [x] The type of every `raise` is known, subclasses are covered, locally caught raises need no listing, and `try` needs a typed `catch` (D16.24 to D16.27)
- [x] Words from other languages and Python builtins outside D19.1 give an error with a hint (D11.10, D19.9)
- [x] Type-only names as values are an error (D19.8)
- [x] `unchecked` only as the value of a binding; D8.21 before running where types are written; generic Python classes taken apart (D8.23, D8.24)
- [x] Calls to Python for `none`, the `??` warning and `unset` checks before the type checker (D12.28 to D12.30)
- [x] Defaults are checked in module scope (D5.46)
- [x] Builtin types in unions, struct calls as subjects and base-class patterns for exhaustiveness (D14.26 to D14.28)
- [x] A default that refers to another parameter or field is an error (D5.21)
- [x] Keywords are accepted as names after `.`, as keyword-argument names and in `use` paths (D17.5)
- [x] The path check handles `if`/`else`, exhaustive `match` and calls to `NoReturn` functions, known from types only (D5.9, D5.22, D5.23)
- [x] Patterns: `let` captures, value patterns, `_` and class patterns by name; a bare type name and an unknown field are errors (D14.4 to D14.8)
- [x] `match <expr> as <name>: <type>` binds the subject for the whole `match`, with its type checked (D14.9)
- [x] A `match` that isn't exhaustive is an error, using the subject's known type and the simple coverage rule; an unknown subject without a catch-all needs `as name: T` (D14.10 to D14.13)
- [x] A value no arm matches raises an error (D14.14)
- [x] An absent subject skips value patterns instead of comparing them (D14.15)
- [x] `??` and `!!` parse at one precedence level, below arithmetic and above comparisons, grouping from the right (D12.16, D12.19)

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
- [x] Calling a partial with a keyword it already bound is an error (D9.8)
- [x] Each loop element is checked against the loop variable's type (D8.7)
- [x] `raise` raises a Python exception, `catch` clauses run in order, and uncaught errors propagate (D16.1, D16.7)
- [x] `with` calls `__exit__` when the block ends, also on errors (D16.15)
- [x] `geo file.geo` runs a program (D1.3)
- [x] Every program in `examples/` runs, with its output checked by tests
- [x] Literals get their collection type wherever a declared type is known, and are `list`/`dict` elsewhere; ambiguous unions and `[]` for a `Dict` are errors (D7.7 to D7.10)
- [x] Every binding is checked against its type, deeply for collections; `bool` isn't `int` or `float`, `int` is accepted for `float`; function types and Python classes (D8.10, D8.12, D8.13, D8.16)
- [x] Partials enforce D9.8 for Python callers too (D9.11)
- [x] Absence compares only with absence, and the compatibility rules of D10.31 (D10.30, D10.31)
- [x] The absence error names the fix (D12.27)
- [x] Structs are kw-only dataclasses with checked fields, inheritance and Python bases (D15.16, D15.18)
- [x] `with` binds the value of `__enter__()` (D16.28); interpreter errors and the Geode traceback (D16.23)
- [x] A program runs its top-level statements; `sys.argv` holds the arguments (D18.20)
- [x] Structs get the default `__eq__` only without their own or an inherited one (D15.32)
- [x] Unknown fields of Python classes in class patterns are reported when the arm runs (D14.22)
- [x] Const structs freeze after creation and hash by type and fields (D15.33)
- [x] `const struct`: assigning a field is an error, and instances hash by their fields (D15.23)
- [x] A const struct field with an unhashable Geode type is an error (D15.29)
- [x] `const` on a field, a const struct extending a non-const base or an exception, an ordinary struct extending a const struct, and `__eq__` in a const struct are errors (D15.24 to D15.27)
- [x] Parameter and field defaults are evaluated again on every call and for every new struct (D5.20)
- [x] Runtime type checks follow D8.18: `isinstance` where possible, generics and unions taken apart, absence only for types `isinstance` refuses; a failed `typing` check explains why (D8.18, D8.19)
- [x] `unchecked` skips the type check but not the absence check, and is an error on Geode types (D8.20, D8.21)
- [x] `Any` as a type is an error with a hint (D8.22)
- [x] A `NoReturn` function that returns raises an error, also when called through a `NoReturn` function type (D12.13, D5.24)
- [x] `??` replaces only absence and evaluates its fallback lazily; `!!` raises `AbsentError` with its message (D12.14, D12.17)
- [x] `geode.std.py.none` used anywhere but as an argument to a Python function is an error (D12.20)
- [x] `unset` makes a variable, field or mapping value absent; the key stays (D12.21)
- [x] Structs are created with keyword arguments and have mutable fields (D15.3, D15.5)
- [x] Value patterns compare with strict `==`; class patterns match fields by name, with `let field` and `let field as name` (D14.5, D14.7)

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
- [ ] A test that filters a pandas DataFrame with a boolean mask (D10.2)
- [x] `same`, `replace`, `AbsentError`, `geode.std.py` and the other `geode.std.ops` and `geode.std.func` functions (D10.29)
- [x] `geode.std.replace` for a copy of a struct with changed fields (D15.28)
- [x] `AbsentError` in `geode.std`, extending `ValueError`, `geode.std.py.none` and `geode.std.py.unchecked` (D12.18, D12.20, D8.20)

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
- [x] Warning that a Python class used as a const struct field type may not be hashable (D15.30)

### Phase 7: type checker

- [ ] Checks that annotations are consistent (D8.3)
- [ ] Infers collection literal types from context: parameters, returns and enclosing literals (D7.2)
- [ ] A function with extra defaulted parameters fits a function type that leaves them out (D5.18)
- [ ] Type unions (D8.4)
- [ ] `Never` and `NoReturn`, including the error when a `NoReturn` function can return (D12.10 to D12.13)
- [ ] Python calls that may return `None` must be bound to an `or Nothing` type or handled (D12.5)
- [ ] The result types of `??` and `!!`, and the warning for a `??` whose left side can't be absent (D12.15, D12.16)
- [ ] `unset` on a target whose type doesn't include `Nothing` is an error (D12.22)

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
