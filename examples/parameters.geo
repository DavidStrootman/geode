// Parameters: defaults, `/` and `*`, and the `MISSING` sentinel (D5.10 to D5.19).

fn greet(name: str, greeting: str = "Hello") -> str {
    return greeting + ", " + name + "!"
}

// Before `/`: positional-only. After `*`: keyword-only (D5.11).
fn clamp(value: float, /, low: float, high: float, *, strict: bool = False) -> float or raises ValueError {
    if strict and low > high { raise ValueError("low is above high") }
    if value < low { return low }
    if value > high { return high }
    return value
}

// A mutable default uses `MISSING` and a guard (D5.13, D5.14).
fn add(item: int, items: List[int] or Missing = MISSING) -> List[int] {
    if items is Missing { items = [] }
    items.append(item)
    return items
}

print(greet("Ada"))
print(greet("Linus", greeting="Hi"))
print(clamp(12.5, 0.0, 10.0))
print(clamp(-1.0, low=0.0, high=10.0, strict=True))
print(add(1))
print(add(1))
print(add(3, [1, 2]))

// A function type names every parameter; `= ...` marks a default (D5.12, D5.17).
let greeter: fn(name: str, greeting: str = ...) -> str = greet
print(greeter("Grace"))

// Equality is strict (D10.15, D10.16, D15.19).
struct Version {
    major: int
    minor: int
    label: str

    // Its own comparison ignores the label (D15.20).
    fn __eq__(self, other: Version) -> bool {
        return self.major == other.major and self.minor == other.minor
    }
}

print(1 == 1.0)
print([1, 2] == [1, 2])
print(Version(major=1, minor=2, label="a") == Version(major=1, minor=2, label="b"))
