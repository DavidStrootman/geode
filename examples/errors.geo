// Errors and cleanup: `raises`, `try`/`catch` and `with` (D16).

use os.path.join
use tempfile.TemporaryDirectory
use typing.TextIO

struct ParseError extends Exception {
    text: str
}

type InputError = ParseError or ValueError

// A function lists the errors it raises itself after `raises` (D16.3, D16.4).
fn parse_age(text: str) -> int or raises ParseError {
    if not text.isdigit() { raise ParseError(text=text) }
    return int(text)
}

// Typed `catch` clauses run in order; `_` doesn't bind the error (D16.7, D16.10).
fn safe_age(raw: str) -> int {
    try {
        return parse_age(raw)
    } catch err: ParseError {
        print("bad age: " + err.text)
        return 0
    } catch _: ValueError {
        return -1
    }
}

// A union alias, taken apart with an explicit `match` (D16.8, D16.9).
fn describe(raw: str) -> str {
    try {
        return "age " + str(parse_age(raw))
    } catch err: InputError {
        match err {
            ParseError(text) => { return "not a number: " + text }
            ValueError() => { return "bad value" }
        }
    }
}

// A re-raise has to be listed too (D16.11).
fn logged_parse(raw: str) -> int or raises ParseError {
    try {
        return parse_age(raw)
    } catch err: ParseError {
        print("failed: " + err.text)
        raise err
    }
}

print(safe_age("42"))
print(safe_age("forty"))
print(describe("7"))
print(describe("seven"))
try {
    print(logged_parse("x"))
} catch err: ParseError {
    print("caught again: " + err.text)
}

// `with` closes resources when the block ends; several are separated by commas (D16.15, D16.16).
fn write_and_read(directory: str) -> str {
    let path: str = join(directory, "note.txt")
    with out: TextIO = open(path, "w") {
        out.write("first line\nsecond line\n")
    }
    with (
        first: TextIO = open(path),
        second: TextIO = open(path)
    ) {
        second.readline()
        return first.readline().strip() + " / " + second.readline().strip()
    }
}

with directory: str = TemporaryDirectory() {
    print(write_and_read(directory))
}
