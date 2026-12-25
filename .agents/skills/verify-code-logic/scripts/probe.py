"""Short-lived worker. Import only reviewed, deterministic model and property modules."""
from __future__ import annotations

import contextlib
import copy
import ctypes
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import require, strict, signature
from ledger import balance, same


def z3_string(value):
    # as_string() escapes Unicode and conflates U+3000 with a literal escape sequence.
    import z3
    ctx, ast = value.ctx_ref(), value.as_ast()
    n = z3.Z3_get_string_length(ctx, ast)
    buf = (ctypes.c_uint * n)()
    z3.Z3_get_string_contents(ctx, ast, n, buf)
    result = "".join(map(chr, buf))
    result.encode("utf-8")
    return result


def symbolic(properties, name):
    import z3

    obligations = getattr(properties, "constraints_" + name)()
    require(isinstance(obligations, dict) and obligations, "缺少 Z3 性質")
    details, seeds = [], []
    for label, (domain, invariant, params) in obligations.items():
        require(z3.is_bool(domain) and z3.is_bool(invariant), "Z3 需要布林條件")
        solver = z3.Solver()
        solver.set(timeout=5000)
        solver.add(domain)
        first = solver.check()
        if first == z3.unknown:
            details.append([label, "UNVERIFIED", solver.reason_unknown()])
        elif first == z3.unsat:
            details.append([label, "UNVERIFIED", "前提不可達"])
        else:
            solver.add(z3.Not(invariant))
            result = solver.check()
            if result == z3.sat:
                model = solver.model()
                sample = []
                for symbol in params:
                    v = model.eval(symbol, model_completion=True)
                    if z3.is_int_value(v):
                        sample.append(v.as_long())
                    elif z3.is_true(v) or z3.is_false(v):
                        sample.append(z3.is_true(v))
                    elif z3.is_string_value(v):
                        sample.append(z3_string(v))
                    else:
                        raise ValueError(f"{label} 需要可重放的原始 JSON 引數")
                seeds.append(sample)
                details.append([label, "DIFFERENCE", sample])
            elif result == z3.unknown:
                details.append([label, "UNVERIFIED", solver.reason_unknown()])
            else:
                details.append([label, "PASS", "前提可達，否定性質無解"])
    states = {d[1] for d in details}
    status = next(s for s in ("UNVERIFIED", "DIFFERENCE", "PASS") if s in states)
    return dict(status=status, details=details, seeds=seeds)


class Mismatch(Exception):
    pass


def generate(properties, name, request):
    from hypothesis import given, settings
    import model

    oracle = getattr(properties, "expected_" + name)
    target = getattr(model, name)
    require(oracle is not target and oracle.__module__ != target.__module__, "預期值必須獨立推導")
    project = getattr(model, "encode_" + name, None)
    samples, differences = {}, []
    transfer = request["kind"] == "transfer"

    def evaluate(args, origin, fixed=None):
        require(isinstance(args, (list, tuple)), "策略須產生一組引數")
        args = list(args)
        require(same(args, strict(json.dumps(args))), "原始引數必須可無損轉換為 JSON")
        expected = oracle(*copy.deepcopy(args))
        require(same(expected, strict(json.dumps(expected))), "預期結果必須可無損轉換為 JSON")
        if fixed is not None:
            require(same(expected, fixed["expect"]), f"獨立算例與預期函式矛盾 {args!r}")
        if transfer:
            balance(args[0], expected)
        key = signature(args)
        row = dict(args=args, expected=expected, origin=origin)
        try:
            converted = project(*copy.deepcopy(args)) if project else copy.deepcopy(args)
            row["model"] = target(*converted)
            require(same(row["model"], strict(json.dumps(row["model"]))), "模型須回傳 JSON")
            if transfer:
                balance(args[0], row["model"])
        except Exception as error:
            row.pop("model", None)
            row["model_error"] = f"{type(error).__name__} {error}"
        if key in samples:
            old = {k:v for k,v in samples[key].items() if k != "origin"}
            require(same(old, {k:v for k,v in row.items() if k != "origin"}), "模型或預期函式不穩定")
        samples.setdefault(key, row)
        return "model_error" in row or not same(expected, row.get("model"))

    for case in request["cases"]:
        if evaluate(case["args"], "fixed", case):
            differences.append(case["args"])
    for origin, args in request["seeds"]:
        if evaluate(args, origin):
            differences.append(args)
    count = 0

    @settings(max_examples=request["examples"], database=None, derandomize=True, deadline=None,
              report_multiple_bugs=False)
    @given(getattr(properties, "inputs_" + name)())
    def exercise(args):
        nonlocal count
        count += 1
        if evaluate(args, "hypothesis"):
            raise Mismatch(list(args))

    try:
        exercise()
    except Mismatch as mismatch:
        differences.append(mismatch.args[0])
    require(count > 0, "沒有有效性質測試")
    if transfer:
        require(any(r["expected"]["entries"] for r in samples.values() if r["origin"] == "fixed"),
                "至少需要一組實際移轉的固定算例")
    return dict(status="DIFFERENCE" if differences else "PASS", count=count,
                counterexamples=list({signature(v): v for v in differences}.values()), samples=list(samples.values()))


def main():
    request = strict(sys.stdin.read())
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    import properties
    if request["engine"] == "z3":
        return symbolic(properties, request["name"])
    return generate(properties, request["name"], request)


if __name__ == "__main__":
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = main()
    except Exception as exc:
        result = dict(status="UNVERIFIED", reason=f"{type(exc).__name__} {exc}"[:1200])
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
