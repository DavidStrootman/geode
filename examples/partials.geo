// Partials instead of closures (D5.4, D5.5, D9).

use geode.std.ops.(mul, attrgetter)

fn log(level: str, message: str) -> Nothing {
    print("[" + level + "] " + message)
    return
}

fn above(threshold: int, x: int) -> bool {
    return x > threshold
}

// A partial has a function type (D9.9).
let warn: fn(message: str) -> Nothing = log|"warn"|
warn("disk almost full")

let report: fn() -> Nothing = log|"info", "done"|
report()

let scores: List[int] = [90, 72, 85, 64]
let threshold: int = 80
print(list(filter(above|threshold|, scores)))
print(list(map(mul|2|, scores)))

// Arguments are evaluated when the partial is created (D9.5).
let callbacks: List[fn() -> Nothing] = []
for i: int in range(3) {
    callbacks.append(print|"callback", i|)
}
for callback: fn() -> Nothing in callbacks {
    callback()
}

// Keyword partials of a struct; a struct takes keyword-only arguments (D9.7, D5.11, D5.12).
struct Point {
    x: float
    y: float
}

let on_x_axis: fn(*, x: float) -> Point = Point|y=0.0|
print(on_x_axis(x=2.0))

struct Person {
    name: str
    age: int
}

let people: List[Person] = [Person(name="Ada", age=36), Person(name="Linus", age=28)]
for person: Person in sorted(people, key=attrgetter("age")) {
    print(person.name)
}
