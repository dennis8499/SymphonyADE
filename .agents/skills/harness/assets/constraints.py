from z3 import And, If, Ints


def transfer():
    a, b, n = Ints("a b n")
    domain = And(a >= 0, b >= 0, n > 0)
    moved = If(n <= a, n, 0)
    left, right = a - moved, b + moved
    return {
        "合規且守恆": (domain, And(left >= 0, right >= 0, left + right == a + b)),
        "足額": (And(domain, n <= a), And(a - left == n, right - b == n)),
        "不足": (And(domain, n > a), And(a == left, b == right)),
    }
