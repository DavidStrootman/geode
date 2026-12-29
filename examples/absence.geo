// Absence: `Nothing`, bare `return`, `is Nothing`, `??`, `!!` and `unset` (D12).

use geode.std.AbsentError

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
    // `??` replaces only absence (D12.14).
    return name + ": " + (user.email ?? "no email")
}

print(describe("ada"))
print(describe("linus"))
print(describe("grace"))

// A declaration without a value starts absent (D6.8), and `unset` makes it absent again (D12.21).
let cached: str or Nothing
print(cached is Nothing)
cached = "filled"
print(cached is not Nothing)
unset cached
print(cached ?? "empty again")

// `!!` accepts the error: it raises `AbsentError` when the value is absent (D12.17).
try {
    print(find_user("grace") !! "grace must exist")
} catch err: AbsentError {
    print("error: " + str(err))
}

// `loop` runs until `break` (D5.8).
let queue: List[int] = [3, 1, 2]
loop {
    if len(queue) == 0 { break }
    print(queue.pop())
}
