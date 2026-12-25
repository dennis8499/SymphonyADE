from z3 import And, Bool, If, Int, Not, Or, Real, String, ToInt


def settings():
    enabled, present, cap = Bool("v2_enabled"), Bool("limit_present"), Int("limit")
    agent_tools_explicitly_disabled = Bool("agent_tools_explicitly_disabled")
    valid_limit = Or(Not(present), cap >= 1)
    compatible = Not(And(enabled, agent_tools_explicitly_disabled))
    valid = And(valid_limit, compatible)
    effective = And(valid, enabled)
    result_cap = If(And(valid, present), cap, 0)
    return {
        "blank_inherits_cli_default": (Not(present), result_cap == 0),
        "positive_integer_is_written": (And(present, cap >= 1, compatible), And(valid, result_cap == cap)),
        "zero_is_rejected": (And(present, cap == 0), Not(valid)),
        "negative_is_rejected": (And(present, cap < 0), Not(valid)),
        "default_v2_stays_off": (And(Not(enabled), Not(present)), Not(effective)),
        "v2_with_explicitly_disabled_agent_tools_is_rejected":
            (And(enabled, agent_tools_explicitly_disabled), Not(valid)),
    }


def delegation():
    v2, independent, bounded = Bool("v2"), Bool("independent"), Bool("bounded")
    shared, dependent, small, explicit = (Bool("shared_write"), Bool("dependent"),
                                           Bool("small"), Bool("explicit_request"))
    eligible = And(independent, bounded, Not(shared), Not(dependent), Not(small))
    dispatch = And(eligible, Or(v2, explicit))
    return {
        "v2_enabled_safe_work_can_dispatch": (And(v2, eligible, Not(explicit)), dispatch),
        "v2_disabled_without_request_stays_single": (And(Not(v2), Not(explicit), eligible), Not(dispatch)),
        "shared_write_never_dispatches": (And(shared, independent, bounded, Or(v2, explicit)), Not(dispatch)),
        "dependent_work_never_dispatches": (And(dependent, independent, bounded, Or(v2, explicit)), Not(dispatch)),
        "small_work_never_dispatches": (And(small, independent, bounded, Or(v2, explicit)), Not(dispatch)),
        "unbounded_work_never_dispatches": (And(Not(bounded), independent, Or(v2, explicit)), Not(dispatch)),
    }


def event_route():
    kind, child = String("event_kind"), Bool("child_thread")
    recognized = Or(kind == "collabAgentToolCall", kind == "subAgentActivity")
    routed = Or(recognized, Not(child))
    return {
        "recognized_child_event_survives_filter": (And(child, recognized), routed),
        "unknown_child_event_is_not_promoted": (And(child, Not(recognized)), Not(routed)),
        "primary_event_keeps_existing_route": (Not(child), routed),
    }


def ui_limit():
    blank, safe, value = Bool("ui_blank"), Bool("ui_safe_integer"), Real("ui_number_value")
    valid = Or(blank, And(Not(blank), safe, value == ToInt(value), value >= 1, value <= 9007199254740991))
    result = If(And(Not(blank), valid), ToInt(value), 0)
    return {
        "blank_removes_scope_override": (blank, And(valid, result == 0)),
        "positive_ui_integer_is_written": (And(Not(blank), safe, value == ToInt(value), value >= 1, value <= 9007199254740991),
                                          And(valid, result == ToInt(value))),
        "zero_ui_value_is_rejected": (And(Not(blank), safe, value == 0), Not(valid)),
        "negative_ui_value_is_rejected": (And(Not(blank), safe, value < 0), Not(valid)),
        "fractional_or_unparseable_ui_value_is_rejected": (And(Not(blank), Not(safe)), Not(valid)),
    }
