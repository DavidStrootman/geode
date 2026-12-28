// Single inheritance with `extends`, overriding and `super()` (D15.9 to D15.13).

struct Account {
    owner: str
    balance: float = 0.0

    fn describe(self) -> str {
        return self.owner + ": " + str(self.balance)
    }
}

struct Savings extends Account {
    rate: float

    fn describe(self) -> str {
        return super().describe() + " at " + str(self.rate * 100) + "%"
    }
}

// A struct can extend a Python class, such as an exception.
struct Overdrawn extends Exception {
    missing: float
}

fn withdraw(account: Account, amount: float) -> Nothing or raises Overdrawn {
    if amount > account.balance {
        raise Overdrawn(missing=amount - account.balance)
    }
    account.balance -= amount
    return
}

let savings: Savings = Savings(owner="ada", balance=100.0, rate=0.02)
print(savings.describe())
print(savings is Account)

withdraw(savings, 30.0)
print(savings.balance)

// Structs are strict about types (D15.11): an int is accepted for a float (D15.12),
// and the struct's annotations are real Python types (D15.14).
savings.balance = 50
print(savings.balance)
print(Savings.__annotations__)

try {
    withdraw(savings, 80.0)
} catch err: Overdrawn {
    print("missing " + str(err.missing))
}
