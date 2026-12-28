// Geode syntax proposals
//
// Every example below follows the decisions in docs/design.md.
// Where the same code is shown more than once, the versions are either
// alternatives for an open question (marked "open") or different valid
// ways to write the same thing.
// This file is a proposal sheet, not a runnable program: it mixes versions
// and redeclares names between them.
// Comments use // or /* ... */ (D4.9, D4.12).


// ==========================================================================
// 1. Variables and collections        (D13)
// ==========================================================================

// Variables are declared with `let` and can be reassigned (D13.1, D13.2)
let name: str = "Geode"
let count: int = 0
count += 1

// `const` variables can't be reassigned, but their objects stay mutable (D13.3)
const LIMITS: List[int] = [10, 20]
LIMITS.append(30)                    // fine: the list itself is mutable
// LIMITS = [1]                      error: `LIMITS` is const

let scores: List[int] = [90, 72, 85]
let tags: Set[str] = ["fast", "small", "fast"]     // tooling warns: duplicate "fast"
let point: Tuple[int, int] = [3, 4]
let ages: Dict[str, int] = ["ada": 36, "linus": 28]
let empty: Dict[str, int] = [:]

// No redeclaration or shadowing inside a function (D13.4) ...
fn total_age(ages: Dict[str, int]) -> int {
    let sum: int = 0
    for age: int in ages.values() { sum += age }
    // let sum: int = 0              error: `sum` is already declared
    // for sum: int in ... { }       error: shadows `sum`
    return sum
}

// ... but sibling blocks may reuse a name (D13.5)
fn describe(big: bool) -> Nothing {
    if big { let word: str = "large"; print(word) } else { let word: str = "small"; print(word) }
    for s: int in scores { print(s) }
    for s: int in scores { print(s * 2) }    // fine: the first loop has ended
    return
}

// Multi-line collections: line breaks inside [ ] are ignored (D4.7)
let matrix: List[List[int]] = [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1]
]


// ==========================================================================
// 2. Functions and `if`               (D5.3)
// ==========================================================================

// Functions are declared with `fn`
fn grade(score: int) -> str {
    if score >= 90 {
        return "A"
    } else if score >= 80 {
        return "B"
    }
    return "C"
}


// ==========================================================================
// 3. Choosing a value with statements  (D6.10, D8.5, D13.11)
// ==========================================================================

// `if`, `match` and blocks don't produce values (D5.2). A value chosen
// with statements comes from a function that returns it.
fn pick_label(big: bool) -> str {
    if big { return "large" }
    return "small"
}

let label: str = pick_label(big)

// Loop variables always have a type, and are const (D8.5, D13.11)
let total: int = 0
for s: int in scores { total += s }
// for s in scores { }             error: loop variable needs a type
// for s: int in scores { s = 0 }  error: loop variables are const

// A declaration without a value is allowed only for `or Nothing` types (D6.8)
let cached: str or Nothing          // starts absent

// A bare `return` returns absence (D12.9)
fn find_user(name: str) -> User or Nothing {
    for user: User in users {
        if user.name == name { return user }
    }
    return
}


// ==========================================================================
// 4. Partials                          (D9; open: O24 partial type)
// ==========================================================================

// A `-> Nothing` function ends with a bare `return` too (D5.7)
fn log(level: str, message: str) -> Nothing {
    print("[" + level + "] " + message)
    return
}

// Variant A for O24: a dedicated `Partial` type
let warn: Partial = log|"warn"|
warn("disk almost full")                  // log("warn", "disk almost full")

let report: Partial = log|"info", "done"|
report()                                  // deferred call: log("info", "done")

// Variant B for O24: typed as a callable, Python style
let warn: Callable[[str], Nothing] = log|"warn"|

// Variant C for O24: typed with a function type, Rust style
let warn: fn(str) -> Nothing = log|"warn"|

// Arguments are evaluated now, the call happens later (D9.5)
let stamp: Partial = log|"info", now()|   // now() runs here, log runs later

// Partials work after any expression, like a call
let shout: Partial = logger.write|"ERROR"|

// Nested partials: allowed only in parentheses, and they warn (D9.3, D9.4)
let twice: Partial = repeat|(log|"warn"|), 2|


// ==========================================================================
// 5. Loops                             (D5.8, D6.3; open: O18 `is`)
// ==========================================================================

// `loop` runs until `break`: the only open-ended loop (D5.8)
loop {
    let line: str or Nothing = read_line()
    if line is Nothing { break }                // `is Nothing` is open (O18)
    process(line)
}

// `for` runs once per element
for line: str in lines(file) {
    process(line)
}


// ==========================================================================
// 6. Python interop and `|` replacements    (D3, D10; open: O27 import syntax)
// ==========================================================================

import pandas as pd
import geode.std.ops.any_of                  // importing one function: open (O27)
import geode.std.ops.bit_or as bool_mask

let people: pd.DataFrame = pd.read_csv("people.csv")

// Version A: variadic helper
let mask: pd.Series = any_of(people["age"] > 65, people["age"] < 18)

// Version B: two-argument operator function under a local name
let mask: pd.Series = bool_mask(people["age"] > 65, people["age"] < 18)

// Version C: build the mask over several lines (line breaks ignored in ( ))
let mask: pd.Series = any_of(
    people["age"] > 65,
    people["age"] < 18,
    people["city"] == "Utrecht"
)

let selected: pd.DataFrame = people[mask]

// A literal handed to Python, with no Geode type, becomes a list (D3.4)
let columns: pd.DataFrame = people[["name", "age"]]


// ==========================================================================
// 7. Compact code with `;`            (D4.3, D4.4)
// ==========================================================================

// Spread out
let a: int = 1
let b: int = 2
a += b

// Compacted onto one line
let a: int = 1; let b: int = 2; a += b

// Several statements in a single-line block
fn bump(done: bool, count: int) -> int {
    if done { count += 1; return count }
    return count
}

// Long expressions continue after an operator at the end of the line (D4.6)
let sum: int = first_value + second_value +
    third_value


// ==========================================================================
// 8. Structs                           (D15; open: O19, O21, O23)
// ==========================================================================

struct Point {
    x: float
    y: float = 0.0

    fn length(self) -> float {
        return (self.x ** 2 + self.y ** 2) ** 0.5
    }
}

let p: Point = Point(x=3.0, y=4.0)       // keyword arguments only (D15.3)
p.x = 6.0                                 // fields are mutable (D15.5)
let distance: float = p.length()

// Partials with keyword arguments work on structs too (D9.7)
let on_x_axis: Partial = Point|y=0.0|
let q: Point = on_x_axis(x=2.0)

struct Circle {
    r: float
}

struct Rect {
    w: float
    h: float
}

// A type with variants is a union of structs (D15.7)
type Shape = Circle or Rect
// Unions have no methods; shared behaviour is a function with `match` (D15.8)


// ==========================================================================
// 9. Pattern matching                  (D14)
// ==========================================================================

// Rust-style arms; each arm is a block, because `match` is a statement (D5.2).
// Pattern bindings (`r`, `w`, `h`) get their types from the pattern (D8.6).
// Every arm returns, so every path returns and no final `return` is needed (D5.7).
fn area(shape: Shape) -> float {
    match shape {
        Circle(r) => { return 3.14 * r * r }
        Rect(w, h) => { return w * h }
    }
}

// With a catch-all arm, `Never` proves the match covers every variant
// (D12.10). If a new variant is added to `Shape`, the type checker reports it.
fn perimeter(shape: Shape) -> float {
    match shape {
        Circle(r) => { return 2 * 3.14 * r }
        Rect(w, h) => { return 2 * (w + h) }
        other => { assert_never(other) }     // assert_never(value: Never) -> NoReturn
    }
}


// ==========================================================================
// 10. Functions that never return      (D12.11 to D12.13; open: O28)
// ==========================================================================

import sys

// `NoReturn` marks a function that never finishes normally (D12.11).
// How Geode raises its own errors is still open (O28); this one calls Python.
fn fail(message: str) -> NoReturn {
    print(message)
    sys.exit(1)
}
// If a `NoReturn` function can return, that's an error (D12.13)


// ==========================================================================
// 11. Callbacks without closures      (D5.4, D5.5, D10.9)
// ==========================================================================

// A named function plus a partial replaces a closure
fn above(threshold: int, x: int) -> bool {
    return x > threshold
}

let threshold: int = 10
let big_scores: List[int] = list(filter(above|threshold|, scores))

// Short lambdas come from the stdlib helpers
let doubled: List[int] = list(map(mul|2|, scores))
let by_age: List[Person] = sorted(people, key=attrgetter("age"))

// Partials store values right away, so each callback keeps its own `i`
for i: int in range(3) {
    callbacks.append(print|i|)                  // prints 0, 1, 2
}

// A decorator: the wrapper is a named function, bound with a partial
fn logged_call(func: fn(int) -> int, x: int) -> int {
    print("calling with " + str(x))
    return func(x)
}

fn logged(func: fn(int) -> int) -> fn(int) -> int {
    return logged_call|func|
}


// ==========================================================================
// 12. Not allowed (each line is an error)
// ==========================================================================

// a = b = 0                   chained assignment (D6.2)
// if x = 5 { ... }            assignment in a condition; did you mean ==? (D6.3, D6.4)
// print(x = 5)                assignment inside an expression (D6.1)
// let n = 5                   missing type (D8.1)
// let label: str               no value, and the type has no `or Nothing` (D6.9)
// fn grade(...) twice          two functions with the same name (D13.8)
// let p: Point = Point(3.0, 4.0)   positional construction (D15.3)
// let f: fn(int) -> int = fn(x: int) -> int { return x }   no anonymous functions (D5.4)
// fn outer() -> Nothing { fn inner() -> Nothing { return } }   no nested functions (D5.6)
// let g: str = if a { "A" } else { "B" }   `if` doesn't produce a value (D5.2)
// while running { ... }       there's no `while`; use `for` or `loop` (D5.8)
// let flags: int = a | b      `|` is not an operator (D10.1)
// (`&`, `^`, `~`, `<<` and `>>` are operators: let low: int = flags & 0xFF)
// let f: Partial = log||      same as `log` (D9.2)
// fn g() -> int { if a { return 1 } }  can end without `return` (D5.7)
// fn h() -> Nothing { print("x") }      needs a final bare `return` (D5.7)
// fn f() -> int
// {                           `{` must be on the same line (D4.6)
//     return 1
// }
// let x: str or Nothing = Nothing      `Nothing` is not a value (D12.1)
// fn stop() -> Never { ... }           use `-> NoReturn` (D12.12)
// Circle(r: float) => { ... }          pattern bindings have no type (D8.6)
// on_x_axis(x=2.0, y=5.0)              `y` is already bound by the partial (D9.8)
// /* outer /* inner */ ... end of file  unclosed `/*`, reported at the outer `/*` (D4.13)


// ==========================================================================
// 13. Warnings
// ==========================================================================

// let tags: Set[str] = ["a", "a"]      duplicate element in a Set literal (D11.1)
// repeat|(log|"warn"|), 2|             nested partial (D9.4)
// return
//     compute_value()                  unreachable code after `return`; the
//                                      bare `return` returns absence (D4.11)
