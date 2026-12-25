from hypothesis import strategies as st


def inputs_transfer():
    return st.tuples(st.integers(0), st.integers(0), st.integers(1))


def expected_transfer(a, b, n):
    remaining = a - n
    if remaining < 0:
        remaining = a
    return [remaining, a + b - remaining]


def postings_transfer(args, result):
    a, b, _ = args
    for account, delta in (("A", result[0] - a), ("B", result[1] - b)):
        if delta:
            yield "T1", "件", account, delta
