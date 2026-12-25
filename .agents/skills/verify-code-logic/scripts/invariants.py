"""Reusable business checks with explicit applicability and independent evidence."""

from __future__ import annotations

import re
from collections import defaultdict

from catalog import require, signature
from ledger import balance, same

# Templates derive *candidates*. Only a rule manifest or a confirmed decision authorizes them.
OPTIONS = {
    "transfer": ("數量守恆", "核對各單位、帳戶的分錄、期末餘額、金額及指定對象。"),
    "idempotent": ("冪等性", "同一編號再次請求，只計入一次或每次都計入？"),
    "transition": ("狀態機", "列出允許的狀態轉換及未定義操作的回應。"),
    "rollback": ("交易一致性", "失敗或拒絕是否必須保留原狀且零寫入？"),
    "permission": ("權限與身分", "授權及未授權時分別允許哪些結果？"),
    "amount": ("計算正確性", "指定金額計算、最小單位及四捨五入規則。"),
    "length": ("跨層契約", "指定欄位長度、單位及超限回應。"),
    "unique": ("資料完整性", "結果中的識別值是否必須唯一？"),
    "before": ("時間規則", "到期時刻本身算有效或失效？"),
    "effects": ("副作用", "列出允許的呼叫對象與次數。"),
}


def proposals(fn):
    return [dict(kind=k, question=q) for k, (category, q) in OPTIONS.items() if category in fn["templates"]]


def signature_kind(fn):
    names = [re.sub(r"[_-]", "", n.lower()) for n in fn["inputs"]]

    def fits(*patterns):
        return len(names) == len(patterns) and all(
            re.fullmatch(pattern, name) for pattern, name in zip(patterns, names)
        )

    if fits(
        "initial|opening|stock|inventory|balance|start|current",
        "units|quantity|qty|amount|delta",
        "first|firstid|id1|request1|transaction1|reference1",
        "second|secondid|id2|request2|transaction2|reference2",
    ):
        return "idempotent"
    if fits(
        "old|before|original|previous|current",
        "value|after|new|newvalue|proposed",
        "allowed|permitted|authorized|canwrite",
        "failure|failed|error|fail|shouldfail",
    ):
        return "rollback"
    if fits("balances|opening|accounts|ledger|positions", "units|amount|qty|quantity"):
        return "transfer"
    return None


def probe_cases(fn):
    """Conventional signatures supply useful controls even in a project without specifications."""
    kinds = {signature_kind(fn), *(r.get("template") for r in fn.get("rules", []))}
    if "idempotent" in kinds:
        yield from ([5, 3, 1, 1], [5, 3, 1, 2], [1, 1, 1, 1], [0, 1, 1, 2])
    if "rollback" in kinds:
        yield from ([5, 8, True, False], [5, 8, True, True], [5, 8, False, False])
    if "transfer" in kinds:
        spec = next(
            (r for r in fn["rules"] + fn.get("suggestions", []) if r.get("template") == "transfer"), {}
        )
        unit, src, dest = spec.get("unit", "pcs"), spec.get("from", "a"), spec.get("to", "b")
        accounts = {"a": 0, "b": 0, "c": 0, src: 5, dest: 1}
        for amount in (2, 5, 6):
            yield [{unit: accounts}, amount]
    for rule in fn["rules"]:
        if rule.get("template") == "transition":
            for state, events in rule.get("transitions", {}).items():
                for event in events:
                    yield [state, event]
                yield [state, "__unknown__"]
        yield from rule.get("probes", [])


def oracle(rule, args, actual):
    """Compare only what is explicitly specified. JSON fields are direct observations."""
    k = rule["template"]
    if k == "transfer":
        opening, n = args
        unit, src, dest = rule["unit"], rule["from"], rule["to"]
        require(type(n) == int and n > 0 and src != dest, "transfer input")
        allowed = opening[unit][src] >= n
        want = {src: -n, dest: n} if allowed else {}
        try:
            balance(opening, actual)
            entries = actual["entries"]
            ok = (
                len(entries) == len(want)
                and all(x[1] == unit for x in entries)
                and same({x[2]: x[3] for x in entries}, want)
            )
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            ok = False
        return dict(expected={"unit": unit, "changes": want}, match=ok)
    if k == "idempotent":
        initial, n, a, b = args
        times = 1 if same(a, b) else 2
        expected = [initial + times * n, times]
    elif k == "rollback":
        old, new, allowed, failure = args
        expected = [new, 1] if allowed and not failure else [old, 0]
    elif k == "transition":
        state, event = args
        expected = rule["transitions"].get(state, {}).get(event, rule["otherwise"])
    elif k == "permission":
        expected = rule["allow" if args[rule["arg"]] else "deny"]
    elif k == "length":
        value = args[rule["arg"]]
        size = len(value.encode("utf-16-le")) // 2 if rule.get("unit") == "utf16" else len(value)
        expected = rule["allow" if rule.get("min", 0) <= size <= rule["max"] else "deny"]
    elif k == "before":
        expected = args[0] <= args[1] if rule.get("inclusive") else args[0] < args[1]
    elif k == "effects":
        expected = rule["counts"]
        actual = actual[rule["field"]]
    elif k == "unique":
        values = actual if "field" not in rule else actual[rule["field"]]
        require(isinstance(values, list), "expected list")
        return dict(expected="unique", match=len(set(map(signature, values))) == len(values))
    elif k == "amount":
        from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

        amount = Decimal(str(args[rule["arg"]])) * Decimal(str(rule["factor"]))
        expected = amount.quantize(
            Decimal(rule["step"]),
            rounding=ROUND_HALF_UP if rule["rounding"] == "half_up" else ROUND_HALF_EVEN,
        )
        return dict(expected=str(expected), match=Decimal(str(actual)) == expected)
    else:
        raise ValueError("unknown business template")
    return dict(expected=expected, match=same(expected, actual))


def infer_from_docs(fn, documents):
    """Narrow, literal conventions only. The decision remains open until accepted."""
    convention = signature_kind(fn)
    for path, line, s in documents:
        kind = None
        opts = {}
        if convention == "idempotent" and re.search(
            r"(?i)同一.{0,10}(?:編號|交易).{0,8}(?:一次|重送)|same (?:request|transaction|reference).{0,40}once",
            s,
        ):
            kind = "idempotent"
        if (
            convention == "rollback"
            and re.search(r"(?i)回滾|roll\s*back", s)
            and re.search(r"(?i)寫入|writ", s)
        ):
            kind = "rollback"
        if convention == "transfer":
            targets = re.search(r"(?i)(?:由|\bfrom\s+)\s*(\w+)\s*(?:轉到|\s+to\s+)\s*(\w+)", s)
            if targets:
                kind = "transfer"
                opts = {"unit": "pcs", "from": targets[1], "to": targets[2]}
        if kind:
            yield dict(text=s, template=kind, reference=[path, line], **opts)


def layer_conflicts(limits):
    fields = defaultdict(list)
    for row in limits:
        if row["field"]:
            fields[row["field"].casefold()].append(row)
    return [
        dict(field=name, sources=rows, probes=sorted({x["limit"] + d for x in rows for d in (0, 1)}))
        for name, rows in fields.items()
        if len({x["path"] for x in rows}) > 1 and len({x["limit"] for x in rows}) > 1
    ]
