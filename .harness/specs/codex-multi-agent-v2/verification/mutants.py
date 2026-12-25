from model import (
    delegation as candidate_delegation,
    encode_ui_limit,
    event_route as candidate_event_route,
    settings as candidate_settings,
    ui_limit as candidate_ui_limit,
)


def ui_candidate(raw, parsed):
    return candidate_ui_limit(*encode_ui_limit(raw, parsed))


def default_on(v2, limit, agents_enabled=None):
    return candidate_settings(True if v2 is None else v2, limit, agents_enabled)


def reject_positive(v2, limit, agents_enabled=None):
    if type(limit) is int and limit > 0:
        return ["reject", False, None, agents_enabled]
    return candidate_settings(v2, limit, agents_enabled)


def zero_as_unset(v2, limit, agents_enabled=None):
    return candidate_settings(v2, None if limit == 0 else limit, agents_enabled)


def accept_numeric_text(v2, limit, agents_enabled=None):
    if isinstance(limit, str) and limit.isdigit():
        return candidate_settings(v2, int(limit), agents_enabled)
    return candidate_settings(v2, limit, agents_enabled)


def allow_disabled_agent_tools(v2, limit, agents_enabled=None):
    if v2 is True and agents_enabled is False:
        return candidate_settings(v2, limit, None)
    return candidate_settings(v2, limit, agents_enabled)


def enable_agent_tools_before_reject(v2, limit, agents_enabled=None):
    if v2 is True and agents_enabled is False:
        return ["reject", False, None, True]
    return candidate_settings(v2, limit, agents_enabled)


def allow_shared_writes(v2, independent, bounded, shared_write, dependent, small, explicit_request):
    return candidate_delegation(v2, independent, bounded, False, dependent, small, explicit_request)


def allow_dependencies(v2, independent, bounded, shared_write, dependent, small, explicit_request):
    return candidate_delegation(v2, independent, bounded, shared_write, False, small, explicit_request)


def dispatch_when_disabled(v2, independent, bounded, shared_write, dependent, small, explicit_request):
    return candidate_delegation(True, independent, bounded, shared_write, dependent, small, explicit_request)


def dispatch_small(v2, independent, bounded, shared_write, dependent, small, explicit_request):
    return candidate_delegation(v2, independent, bounded, shared_write, dependent, False, explicit_request)


def drop_child_events(kind, child_thread):
    if child_thread:
        return ["ignore"]
    return candidate_event_route(kind, child_thread)


def label_every_child_event(kind, child_thread):
    if child_thread:
        return ["agent", kind]
    return candidate_event_route(kind, child_thread)


def reject_ui_integer_text(raw, normalized):
    if raw == "":
        return ui_candidate(raw, normalized)
    return ["reject", None]


def blank_ui_as_one(raw, normalized):
    if raw == "":
        return ["valid", 1]
    return ui_candidate(raw, normalized)


def truncate_ui_fraction(raw, normalized):
    if raw == "0.5":
        return ["valid", 0]
    return ui_candidate(raw, normalized)


def trust_ui_parsed_value(raw, parsed):
    if raw == "":
        return ui_candidate(raw, parsed)
    if type(parsed) in (int, float) and parsed >= 1:
        return ["valid", int(parsed)]
    return ui_candidate(raw, parsed)


def accept_unsafe_ui_integer(raw, parsed):
    if raw == "9007199254740992" and parsed == 9007199254740992:
        return ["valid", parsed]
    return ui_candidate(raw, parsed)


def reject_integral_decimal_ui(raw, parsed):
    if raw.endswith(".0"):
        return ["reject", None]
    return ui_candidate(raw, parsed)


def accept_rounded_ui_fraction(raw, parsed):
    if raw == "2.0000000000000001" and parsed == 2.0:
        return ["valid", 2]
    return ui_candidate(raw, parsed)
