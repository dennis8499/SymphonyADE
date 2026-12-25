"""Two requests, one item and a single ledger. No real external systems."""


def receive(start: int, units: int, first: int, second: int) -> list[int]:
    """
    pre: start >= 0 and units > 0
    post: __return__[0] == start + units * (1 if first == second else 2)
    post: __return__[1] == (2 if second != first else 1)
    """
    balance = start + units
    if second == first:
        return [balance, 1]
    return [balance + units, 2]
