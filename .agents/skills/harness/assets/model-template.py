"""Copy into a case as model.py and replace the example with that case's pure functions."""


def transfer(a: int, b: int, n: int) -> list[int]:
    """
    pre: a >= 0 and b >= 0 and n > 0
    post: __return__[0] + __return__[1] == a + b
    post: __return__ == ([a - n, b + n] if n <= a else [a, b])
    """
    if n > a:
        return [a, b]
    return [a - n, b + n]
