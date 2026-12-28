// Python modules are imported directly (D3.1, D17.1).

import math
import json
import collections.Counter
import geode.std.ops.bit_or
import geode.std.ops.any_of
import geode.std.ops.floor_div

print(math.sqrt(16.0))
print(json.dumps(["b": 2, "a": 1]))

// A literal passed to a Python function becomes a list (D3.4).
let counts: Counter = Counter(["a", "b", "a"])
print(counts["a"])

// `|` is not an operator (D10.1): bitwise or and set union use the stdlib (D10.2).
let flags: int = bit_or(0b0101, 0b0010)
print(flags)
print(flags & 0b0011)
let small: Set[int] = [1, 2]
let large: Set[int] = [100]
let seven: Set[int] = [7]
print(sorted(any_of(small, large, seven)))
print(floor_div(7, 2))
