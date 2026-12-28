// One literal syntax for every collection; the declared type decides (D7).

let scores: List[int] = [90, 72, 85]
let tags: Set[str] = ["fast", "small"]
let point: Tuple[int, int] = [3, 4]
let ages: Dict[str, int] = ["ada": 36, "linus": 28]
let empty: Dict[str, int] = [:]

print(scores)
print(sorted(tags))
print(point)
print(ages)
print(len(empty))

// The type also reaches function arguments and return values (D7.7).
fn unique(words: Set[str]) -> int {
    return len(words)
}

fn origin() -> Tuple[int, int] {
    return [0, 0]
}

print(unique(["a", "b", "c"]))
print(origin())

// Nested literals follow the nested type.
let groups: Dict[str, Set[int]] = ["even": [2, 4], "odd": [1, 3]]
print(sorted(groups["even"]))

// Loop variables have a type, and are checked for every element (D8.5, D8.7).
let total: int = 0
for age: int in ages.values() {
    total += age
}
print(total)

// Indexing and slices.
print(scores[0])
print(scores[1:])
ages["grace"] = 85
print(ages["grace"])

// Line breaks inside [ ] are ignored (D4.7).
let matrix: List[List[int]] = [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1]
]
print(matrix[1][1])
