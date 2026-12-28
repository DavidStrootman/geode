// A Geode module that Python code imports (D3.2).

struct Vector {
    x: float
    y: float

    fn length(self) -> float {
        return (self.x ** 2 + self.y ** 2) ** 0.5
    }
}

fn add(a: Vector, b: Vector) -> Vector {
    return Vector(x=a.x + b.x, y=a.y + b.y)
}

fn scale(factor: float, v: Vector) -> Vector {
    return Vector(x=factor * v.x, y=factor * v.y)
}
