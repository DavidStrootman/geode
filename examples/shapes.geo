// Structs, a union of structs and pattern matching (D14, D15).
// Patterns match fields by name; `let` binds a field (D14.4, D14.7).

struct Circle {
    r: float
}

struct Rect {
    w: float
    h: float

    fn is_square(self) -> bool {
        return self.w == self.h
    }
}

type Shape = Circle or Rect

// Every arm returns and the match covers every variant of `Shape`,
// so no final `return` is needed (D5.7, D5.9).
fn area(shape: Shape) -> float {
    match shape {
        Circle(let r) => { return 3.14159 * r * r }
        Rect(let w, let h) => { return w * h }
    }
}

fn describe(shape: Shape) -> str {
    match shape {
        Circle(let r) => { return "circle with radius " + str(r) }
        Rect(w=2.0, h=2.0) => { return "the 2 by 2 square" }
        Rect(let w, let h) => { return "rectangle " + str(w) + " by " + str(h) }
    }
}

let shapes: List[Shape] = [
    Circle(r=1.0),
    Rect(w=2.0, h=3.0),
    Rect(w=2.0, h=2.0)
]

let total: float = 0.0
for shape: Shape in shapes {
    print(describe(shape) + ": " + str(round(area(shape), 2)))
    total += area(shape)
}
print("total area: " + str(round(total, 2)))

// Fields are mutable (D15.5), and structs compare by their fields.
let r: Rect = Rect(w=1.0, h=2.0)
print(r.is_square())
r.h = 1.0
print(r.is_square())
print(r == Rect(w=1.0, h=1.0))
print(r)
