// Absence: `Nothing`, bare `return` and `is Nothing` (D12).

import geode.std.nothing.or_else

struct User {
    name: str
    email: str or Nothing
}

fn no_email() -> str or Nothing {
    return
}

let users: List[User] = [
    User(name="ada", email="ada@example.com"),
    User(name="linus", email=no_email())
]

// A bare `return` returns absence (D12.9).
fn find_user(name: str) -> User or Nothing {
    for user: User in users {
        if user.name == name { return user }
    }
    return
}

fn describe(name: str) -> str {
    let user: User or Nothing = find_user(name)
    if user is Nothing {
        return name + ": not found"
    }
    return name + ": " + or_else(user.email, "no email")
}

print(describe("ada"))
print(describe("linus"))
print(describe("grace"))

// A declaration without a value starts absent (D6.8).
let cached: str or Nothing
print(cached is Nothing)
cached = "filled"
print(cached is not Nothing)

// `loop` runs until `break` (D5.8).
let queue: List[int] = [3, 1, 2]
loop {
    if len(queue) == 0 { break }
    print(queue.pop())
}
