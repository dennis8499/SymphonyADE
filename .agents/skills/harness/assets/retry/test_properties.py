from hypothesis import strategies as st


def inputs_receive():
    return st.tuples(st.integers(0,10000),st.integers(1,500),st.integers(1,5),st.integers(1,5))


def expected_receive(start, units, first, second):
    count = len({first,second})
    return [start + count * units, count]
