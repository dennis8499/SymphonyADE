"""Expectations from the demo rules. profile is an unconfirmed hypothesis."""
from hypothesis import strategies as st
from z3 import And, Bool, If, Ints, Length, Not, String, StringVal

amount = st.integers(1, 50)
balance = st.integers(0, 100)


def expected_receive(initial, units, first, second):
    distinct = len({first, second})
    return [initial + distinct * units, distinct]


def inputs_receive():
    identifier = st.integers(1, 5)
    return st.tuples(balance, amount, identifier, identifier)


def constraints_receive():
    initial, units, first, second = args = Ints("initial units first second")
    total = initial + units + If(first == second, 0, units)
    valid = And(initial >= 0, units > 0)
    return {"重送": (And(valid, first == second), total == initial + units, args),
            "不同交易": (And(valid, first != second), total == initial + 2*units, args)}


def expected_update(old, value, allowed, failure):
    return [value, 1] if (allowed, failure) == (True, False) else [old, 0]


def inputs_update():
    return st.tuples(balance, balance, st.booleans(), st.booleans())


def constraints_update():
    old, value = Ints("old value")
    allowed, failure = Bool("allowed"), Bool("failure")
    writes = If(And(allowed, Not(failure)), 1, 0)
    stored = If(writes == 1, value, old)
    args = [old, value, allowed, failure]
    return {"失敗回滾": (And(failure, value != old), stored == old, args),
            "拒絕不寫入": (Not(allowed), writes == 0, args),
            "成功寫入": (And(allowed, Not(failure)), stored == value, args)}


def expected_profile(name):
    return [200, 1] if 1 <= len(name) <= 100 else [422, 0]


def inputs_profile():
    return st.tuples(st.integers(0, 101).map(lambda n: "A" * n))


def constraints_profile():
    name = String("name")
    return {"表單可接受的 51 字可儲存": (name == StringVal("A"*51), Length(name) <= 50, [name])}


def expected_transfer(opening, units):
    stock = opening["pcs"]
    movement = units if stock["a"] >= units else 0
    stock["a"] -= movement
    stock["b"] += movement
    entries = [["T1", "pcs", "a", -units], ["T1", "pcs", "b", units]] if movement else []
    return {"balances": opening, "entries": entries}


def inputs_transfer():
    opening = st.fixed_dictionaries({"a": balance, "b": balance, "c": st.just(0)})
    return st.tuples(st.fixed_dictionaries({"pcs": opening}), amount)


def constraints_transfer():
    a, b, units = Ints("a b units")
    moved = If(a >= units, units, 0)
    return {"餘額守恆": (And(a >= 0, b >= 0, units > 0),
                     And(a-moved >= 0, (a-moved)+(b+moved) == a+b), [])}
