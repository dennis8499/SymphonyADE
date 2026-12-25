"""Pure, bounded hypotheses for the synthetic warehouse."""

def receive(initial: int, units: int, first: int, second: int) -> list[int]:
    """
    pre: initial >= 0 and units > 0 and 1 <= first <= 5 and 1 <= second <= 5
    post: __return__ == [initial + units * (1 if first == second else 2), 1 if first == second else 2]
    """
    import subject
    return subject.receive(initial, units, first, second)


def update(old: int, value: int, allowed: bool, failure: bool) -> list[int]:
    """
    post: __return__ == ([value, 1] if allowed and not failure else [old, 0])
    """
    import subject
    return subject.update(old, value, allowed, failure)


def encode_profile(name):
    return (len(name),)


def profile(size: int) -> list[int]:
    """
    pre: 0 <= size <= 101
    post: __return__ == ([200, 1] if 1 <= size <= 100 else [422, 0])
    """
    if not 1 <= size <= 100:
        return [422, 0]
    return [200, 1] if size <= 50 else [409, 0]


def encode_transfer(opening, units):
    return opening["pcs"]["a"], opening["pcs"]["b"], units


def transfer(a: int, b: int, n: int) -> dict:
    """
    pre: a >= 0 and b >= 0 and n > 0
    post: __return__["balances"]["pcs"]["a"] + __return__["balances"]["pcs"]["b"] == a + b
    post: __return__["balances"]["pcs"]["b"] == b + (n if n <= a else 0)
    """
    entries = []
    if n <= a:
        a, b = a - n, b + n
        entries = [["T1", "pcs", "a", -n], ["T1", "pcs", "b", n]]
    return {"balances": {"pcs": {"a": a, "b": b, "c": 0}}, "entries": entries}
