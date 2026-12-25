"""Small pure models for the reviewed settings, delegation, and event contracts."""


def settings(v2: bool | None, limit: int | float | str | None, agents_enabled: bool | None = None) -> list:
    """
    pre: v2 is None or type(v2) is bool
    pre: limit is None or type(limit) in (int, float, str)
    pre: agents_enabled is None or type(agents_enabled) is bool
    post: len(__return__) == 4 and __return__[3] == agents_enabled
    """
    accepted = not (v2 is True and agents_enabled is False) and (
        limit is None or type(limit) is int and limit > 0)
    return [
        "valid" if accepted else "reject",
        v2 is True if accepted else False,
        limit if accepted and type(limit) is int else None,
        agents_enabled,
    ]


def delegation(
    v2: bool,
    independent: bool,
    bounded: bool,
    shared_write: bool,
    dependent: bool,
    small: bool,
    explicit_request: bool,
) -> bool:
    """
    post: __return__ == (independent and bounded and not shared_write and not dependent and not small and (v2 or explicit_request))
    """
    return independent and bounded and not shared_write and not dependent and not small and (v2 or explicit_request)


def event_route(kind: str, child_thread: bool) -> list[str]:
    """
    post: __return__ == (["agent", kind] if kind in ("collabAgentToolCall", "subAgentActivity") else (["ignore"] if child_thread else ["primary", kind]))
    """
    if kind in ("collabAgentToolCall", "subAgentActivity"):
        return ["agent", kind]
    if child_thread:
        return ["ignore"]
    return ["primary", kind]


def encode_ui_limit(raw: str, parsed: int | float | None) -> tuple:
    """Normalize the browser text/valueAsNumber pair to an optional safe integer."""
    if raw == "":
        return True, None, True
    if len(raw) > 32 or type(parsed) not in (int, float):
        return False, None, False
    from fractions import Fraction
    try:
        exact_raw = Fraction(raw)
        exact_parsed = Fraction(str(parsed))
    except (ValueError, ZeroDivisionError):
        return False, None, False
    matches = exact_raw == exact_parsed
    if (not matches or exact_parsed.denominator != 1 or
            exact_parsed < 1 or exact_parsed > 9007199254740991):
        return False, None, matches
    return False, int(exact_parsed), True


def ui_limit(blank: bool, normalized: int | None, matches: bool) -> list:
    """
    pre: type(blank) is bool
    pre: normalized is None or type(normalized) is int
    pre: type(matches) is bool
    post: __return__ == (["valid", None] if blank else (["valid", normalized] if matches and normalized is not None and 1 <= normalized <= 9007199254740991 else ["reject", None]))
    """
    if blank:
        return ["valid", None]
    if not matches or normalized is None or normalized < 1 or normalized > 9007199254740991:
        return ["reject", None]
    return ["valid", normalized]
