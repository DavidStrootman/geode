// The smallest Geode program: top-level statements run from top to bottom (D18.20).

fn greet(name: str) -> str {
    return "Hello, " + name + "!"
}

print(greet("Geode"))
