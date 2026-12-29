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
// 2. Functions and `if`               (D5.3, D5.10 to D5.12, D5.17, D5.18, D5.20)
// ==========================================================================

// Default parameter values work as in Python (D5.10)
fn greet(name: str, greeting: str = "Hello") -> Nothing {
    print(greeting + ", " + name)
    return
}

// `= ...` marks a default in a function type; the shorter type fits too (D5.17, D5.18)
let full: fn(name: str, greeting: str = ...) -> Nothing = greet
let short: fn(name: str) -> Nothing = greet

let ok: bool = True                       // booleans are True and False (D17.1)
let quote: str = "She said \"hi\"\n"       // escapes (D17.3)

// `/` and `*` mark positional-only and keyword-only parameters (D5.11)
fn clamp(value: float, /, low: float, high: float, *, strict: bool = False) -> float {
    if value < low { return low }
    if value > high { return high }
    return value
}

// Defaults are evaluated on every call, so `[]` is a new list each time (D5.20)
fn add(item: int, items: List[int] = []) -> List[int] {
    items.append(item)
    return items
}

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
// 4. Partials                          (D9)
// ==========================================================================

// A `-> Nothing` function ends with a bare `return` too (D5.7)
fn log(level: str, message: str) -> Nothing {
    print("[" + level + "] " + message)
    return
}

// A partial has a function type: the parameters still open, then the result (D9.9)
let warn: fn(message: str) -> Nothing = log|"warn"|
warn("disk almost full")                  // log("warn", "disk almost full")

let report: fn() -> Nothing = log|"info", "done"|
report()                                  // deferred call: log("info", "done")

// Arguments are evaluated now, the call happens later (D9.5)
let stamp: fn() -> Nothing = log|"info", now()|   // now() runs here, log runs later

// Partials work after any expression, like a call
let shout: fn(text: str) -> Nothing = logger.write|"ERROR"|

// Nested partials: allowed only in parentheses, and they warn (D9.3, D9.4)
let twice: fn() -> Nothing = repeat|(log|"warn"|), 2|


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
// 6. Python interop and `|` replacements    (D3, D10, D18)
// ==========================================================================

use pandas as pd                             // `use` binds the last part (D18.1, D18.3)
use operator.attrgetter
use geode.std.ops.(any_of, mul, bit_or as bool_mask)    // a group (D18.4)
use geode.std.ops.(
    all_of,
    floor_div
)                                            // groups may span lines (D4.7)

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
// 8. Structs                           (D15; open: O21, O23)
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
// p.x = "6"                              error: fields are strict about types (D15.11)
// Point(x="3.0")                         error: values are never converted (D15.11)
let distance: float = p.length()

// Structs compare their fields by default (D15.19)
let same_point: bool = Point(x=1.0, y=2.0) == Point(x=1.0, y=2.0)   // True

// A struct may replace the default with its own `__eq__` (D15.20 to D15.22)
struct Version {
    major: int
    minor: int
    label: str

    fn __eq__(self, other: Version) -> bool {      // ignores `label`
        return self.major == other.major and self.minor == other.minor
    }
}

// Partials with keyword arguments work on structs too (D9.7)
let on_x_axis: fn(*, x: float) -> Point = Point|y=0.0|   // `*`: x is keyword-only (D5.11)
let q: Point = on_x_axis(x=2.0)

struct Circle {
    r: float
}

struct Rect {
    w: float
    h: float
}

// Single inheritance from a struct or a Python class (D15.9, D15.10)
struct Point3D extends Point {
    z: float = 0.0

    fn length(self) -> float {             // overrides Point.length (D15.13)
        let flat: float = super().length()
        return (flat ** 2 + self.z ** 2) ** 0.5
    }
}

struct NotFound extends Exception {       // a Python base class
    name: str
}

// A type with variants is a union of structs (D15.7)
type Shape = Circle or Rect
// Unions have no methods; shared behaviour is a function with `match` (D15.8)


// ==========================================================================
// 9. Pattern matching                  (D14)
// ==========================================================================

// Rust-style arms; each arm is a block, because `match` is a statement (D5.2).
// Captures are written `let field` and match fields by name (D14.4, D14.7);
// they get their types from the pattern (D8.6).
// Every arm returns, so every path returns and no final `return` is needed (D5.7).
fn area(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 3.14 * r * r }
        Rect(let w, let h) => { return w * h }
    }
}

// With a catch-all arm, `Never` proves the match covers every variant
// (D12.10). If a new variant is added to `Shape`, the type checker reports it.
fn perimeter(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 2 * 3.14 * r }
        Rect(let w, let h) => { return 2 * (w + h) }
        let other => { assert_never(other) }     // assert_never(value: Never) -> NoReturn
    }
}

// `as` names the subject; each arm narrows it to the type it tests (D14.9)
fn describe(value: int or str) -> str {
    match parse(value) as parsed: int or str {
        int() => { return "number " + str(parsed) }
        str() => { return "text " + parsed }
    }
}


// ==========================================================================
// 10. Errors and cleanup               (D16)
// ==========================================================================

struct ParseError extends Exception {
    text: str
}

// A function lists only the errors it raises itself, after `raises` (D16.3, D16.4)
fn parse_age(text: str) -> int or raises ParseError {
    if not text.isdigit() { raise ParseError(text=text) }
    return int(text)
}

// Errors from calls propagate without being listed (D16.1, D16.3)
fn load_age(raw: str) -> int {
    return parse_age(raw)
}

// Several errors after one `raises`; everything after it is an error type (D16.4)
fn read_config(path: str) -> Config or Nothing or raises ParseError or OSError {
    if not exists(path) { return }
    let text: str = read_text(path)
    if text == "" { raise ParseError(text=text) }
    return parse_config(text)
}

// Typed `catch` clauses, tried in order; uncaught errors keep propagating (D16.7)
fn safe_age(raw: str) -> int {
    try {
        return parse_age(raw)
    } catch err: ParseError {
        print("bad age: " + err.text)
        return 0
    } catch _: ValueError or TypeError {        // `_`: the error isn't used (D16.10)
        return -1
    }
}

// A long list of error types goes in a union alias (D15.7, D16.8)
type InputError = ParseError or ValueError or TypeError

// Taking an error apart is an explicit `match` inside the block (D16.9)
fn describe_error(raw: str) -> int {
    try {
        return parse_age(raw)
    } catch err: InputError {
        match err {
            ParseError(let text) => { print("bad age: " + text) }
            ValueError() => { print("bad value") }
            TypeError() => { print("wrong type") }
        }
        return 0
    }
}

// Wrapping an error keeps the original as its direct cause (D16.21)
fn read_port(text: str) -> int or raises ParseError {
    try {
        return int(text)
    } catch err: ValueError {
        raise ParseError(text=text) from err
    }
}

// Re-raising must be listed too (D16.11)
fn logged_parse(raw: str) -> int or raises ParseError {
    try {
        return parse_age(raw)
    } catch err: ParseError {
        print("failed: " + err.text)
        raise err
    }
}

// Cleanup uses `with`; there's no `finally` (D16.15, D16.17)
use typing.TextIO

fn first_line(path: str) -> str {
    with f: TextIO = open(path) {           // the file closes when the block ends
        return f.readline()
    }
}

// Several resources in one `with`, separated by commas (D16.16)
fn copy_file(a: str, b: str) -> Nothing {
    with src: TextIO = open(a), dst: TextIO = open(b, "w") {
        dst.write(src.read())
    }
    return
}

// Over several lines, the list goes in parentheses (D4.7, D16.16)
fn count_rows(path: str) -> int {
    with (
        conn: Connection = sqlite3.connect(path),
        cur: Cursor = conn.cursor()             // a later resource may use an earlier one
    ) {
        cur.execute("SELECT COUNT(*) FROM rows")
        return cur.fetchone()[0]
    }
}

// A function may hand a resource to its caller without `with`: it returns it
fn open_log(path: str) -> TextIO {
    return open(path, "a")
}

// A one-off cleanup step goes on an ExitStack (D16.17)
fn with_connection(conn: Connection) -> Nothing {
    with stack: ExitStack = ExitStack() {
        stack.callback(conn.close)          // a bound method: no closure needed
        conn.send("hello")
    }
    return
}

// `NoReturn` functions may raise: they never finish normally (D12.11, D16.5)
fn fail(message: str) -> NoReturn or raises RuntimeError {
    raise RuntimeError(message)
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
fn logged_call(func: fn(x: int) -> int, x: int) -> int {
    print("calling with " + str(x))
    return func(x)
}

fn logged(func: fn(x: int) -> int) -> fn(x: int) -> int {
    return logged_call|func|
}


// ==========================================================================
// 12. Not allowed (each line is an error)
// ==========================================================================

// a = b = 0                   chained assignment (D6.2)
// if x = 5 { ... }            assignment in a condition; did you mean ==? (D6.3, D6.4)
// let y: int = (x = 5)        assignment inside an expression (D6.1)
// print(x = 5)                keyword argument `x`, which `print` doesn't take (D6.12, D6.13)
// if a < b < c { }            chained comparison; write `a < b and b < c` (D10.11)
// if items { }                not a `bool`; write `if bool(items) { }` (D10.12)
// let q: int = a // b         `//` starts a comment; use `floor_div(a, b)` (D10.10)
// let s: str = 'text'         single quotes; use "text" (D17.2)
// import pandas               use `use`: it binds the last part of the path (D18.8)
// from pandas import DataFrame   use `use pandas.DataFrame` (D16.22)
// del cached                  use `unset cached`, or `.pop()` to remove a key (D12.23)
// if count == "1" { }          comparing incompatible types (D10.15)
// if True == 1 { }            `bool` doesn't compare with `int` (D10.15)
// if a is b { }               `is` needs a type on the right; use `geode.std.same(a, b)` for identity (D10.13, D10.14)
// Point(x=1.0) == Point3D(x=1.0)   different struct types (D15.19)
// fn __add__(self, other: Point) -> Point { ... }   only `__eq__` is supported for now (D15.22)
// origin.x = 1.0              `Point` is a const struct; use `replace(origin, x=1.0)` (D15.23, D15.28)
// const struct E extends Exception { }   error structs can't be const (D15.26)
// const struct Bag { items: List[int] }   `List` isn't hashable (D15.29)
// use geode.std.ops.*         no glob imports (D18.7)
// fn f() -> int or raises KeyError { return 1 }   `KeyError` is never raised (D16.20)
// } 
//   else { }                 `else` must be on the same line as `}` (D4.14)
// let n = 5                   missing type (D8.1)
// let label: str               no value, and the type has no `or Nothing` (D6.9)
// fn grade(...) twice          two functions with the same name (D13.8)
// let p: Point = Point(3.0, 4.0)   positional construction (D15.3)
// let f: fn(x: int) -> int = fn(x: int) -> int { return x }   no anonymous functions (D5.4)
// let f: fn(int) -> int = double        function types name every parameter (D5.12)
// fn f(a: int, b: int = a) -> ...      a default can't refer to another parameter (D5.21)
// let s: str = "\d+"                    unknown escape `\d` (D17.4)
// fn f() -> int { raise ValueError("x") }   `ValueError` isn't listed after `raises` (D16.3)
// fn f() -> int or raises ParseError or int   only error types after `raises` (D16.4)
// let x: int or raises ValueError       `raises` only in return types (D16.4)
// try { ... } finally { ... }          no `finally`: use `with`, or an ExitStack for one-off cleanup (D16.17)
// fn outer() -> Nothing { fn inner() -> Nothing { return } }   no nested functions (D5.6)
// let g: str = if a { "A" } else { "B" }   `if` doesn't produce a value (D5.2)
// while running { ... }       there's no `while`; use `for` or `loop` (D5.8)
// let flags: int = a | b      `|` is not an operator (D10.1)
// (`&`, `^`, `~`, `<<` and `>>` are operators: let low: int = flags & 0xFF)
// let f: fn(level: str, message: str) -> Nothing = log||   same as `log` (D9.2)
// fn g() -> int { if a { return 1 } }  can end without `return` (D5.7)
// fn h() -> Nothing { print("x") }      needs a final bare `return` (D5.7)
// fn f() -> int
// {                           `{` must be on the same line (D4.6)
//     return 1
// }
// let x: str or Nothing = Nothing      `Nothing` is not a value (D12.1)
// fn stop() -> Never { ... }           use `-> NoReturn` (D12.12)
// Circle(let r: float) => { ... }      pattern bindings have no type (D8.6)
// match shape_at(p) as shape { ... }   the subject's name needs a type: `as shape: Shape` (D14.9)
// let n: int = unchecked(count)        `unchecked` is only for Python types (D8.21)
// let keys: Any = pygame.key.get_pressed()   no `Any`: write the real type (D8.22)
// Circle(r) => { ... }                 no positional parts; write `let r` to bind the field (D14.4, D14.7)
// Circle => { ... }                    a bare type name; write `Circle()` (D14.8)
// Circle(let radius) => { ... }        `Circle` has no field `radius`; use `let r as radius` (D14.7)
// on_x_axis(x=2.0, y=5.0)              `y` is already bound by the partial (D9.8)
// /* outer /* inner */ ... end of file  unclosed `/*`, reported at the outer `/*` (D4.13)


// ==========================================================================
// 13. Warnings
// ==========================================================================

// let tags: Set[str] = ["a", "a"]      duplicate element in a Set literal (D11.1)
// repeat|(log|"warn"|), 2|             nested partial (D9.4)
// catch e: Exception { } catch e: ValueError { }   the second clause can never run (D16.12)
// const struct Row { when: datetime }   `datetime` is a Python class and may not be hashable (D15.30)
// let f: TextIO = open(path)           use `with`: `open()` creates a resource that isn't closed (D16.18)
// return
//     compute_value()                  unreachable code after `return`; the
//                                      bare `return` returns absence (D4.11)
