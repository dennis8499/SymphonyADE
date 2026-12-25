from hypothesis import strategies as st


def inputs_settings():
    flags = st.one_of(st.none(), st.booleans())
    limits = st.one_of(st.none(), st.integers(-3, 8), st.floats(-2, 4, allow_nan=False, allow_infinity=False),
                       st.sampled_from(["2", "", "1.5"]))
    agents_enabled = st.one_of(st.none(), st.booleans())
    return st.tuples(flags, limits, agents_enabled)


def expected_settings(v2, limit, agents_enabled=None):
    if v2 is True and agents_enabled is False:
        result = ["reject", False, None]
    elif limit is None:
        result = ["valid", v2 is True, None]
    elif type(limit) is int and limit > 0:
        result = ["valid", v2 is True, limit]
    else:
        result = ["reject", False, None]
    return [*result, agents_enabled]


def inputs_delegation():
    return st.tuples(*(st.booleans() for _ in range(7)))


def expected_delegation(v2, independent, bounded, shared_write, dependent, small, explicit_request):
    return independent and bounded and not shared_write and not dependent and not small and (v2 or explicit_request)


def inputs_event_route():
    kinds = st.one_of(st.sampled_from(["collabAgentToolCall", "subAgentActivity", "commandExecution"]),
                      st.text(max_size=20))
    return st.tuples(kinds, st.booleans())


def expected_event_route(kind, child_thread):
    if kind in ("collabAgentToolCall", "subAgentActivity"):
        return ["agent", kind]
    if child_thread:
        return ["ignore"]
    return ["primary", kind]


def inputs_ui_limit():
    positive = st.integers(min_value=1, max_value=1000).map(lambda n: (str(n), n))
    mismatched = st.integers(min_value=0, max_value=1000).map(lambda n: (str(n), n + 1))
    boundaries = st.sampled_from([
        ("", None), ("0", 0), ("-1", -1), ("0.5", 0.5),
        ("2", 1), ("2", None), ("1", True), ("invalid", None),
        ("2.0", 2.0), ("2.0000000000000001", 2.0),
        ("9007199254740991", 9007199254740991),
        ("9007199254740992", 9007199254740992),
    ])
    return st.one_of(positive, mismatched, boundaries)


def expected_ui_limit(raw, parsed):
    from decimal import Decimal, InvalidOperation
    if raw == "":
        return ["valid", None]
    try:
        value = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        return ["reject", None]
    if (not value.is_finite() or value != value.to_integral_value() or
            value < 1 or value > 9007199254740991 or
            type(parsed) not in (int, float) or Decimal(str(parsed)) != value):
        return ["reject", None]
    return ["valid", int(value)]
