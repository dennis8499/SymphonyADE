from hypothesis import strategies as st


def inputs_update():
    value = st.one_of(st.none(), st.integers(), st.text("李A1 林　",max_size=120),
                      st.sampled_from([" ", "　", " 林 ", "　 "*30, "名"*100, "名"*101]))
    return st.tuples(st.integers(0, 2), value)


def expected_update(member, name):
    if member == 0:
        return [403, 0, 0, 0]
    if isinstance(name, str) and len(name) in range(1,101) and set(name) - {" ", "　"}:
        return [200, 1, member, len(name)]
    return [422, 0, 0, 0]


def inputs_rollback():
    return st.tuples(st.integers(1, 100), st.integers(1, 100), st.booleans())


def expected_rollback(original, proposed, failed):
    return (proposed, original)[int(failed)]
