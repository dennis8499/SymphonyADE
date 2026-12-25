"""Short-lived workers for the case's reviewed, side-effect-free Python modules."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import importlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys


def _load_reconcile():
    # Do not expose the verifier's scripts or occupy the case's "reconcile" module name.
    path = Path(__file__).resolve().with_name("reconcile.py")
    spec = spec_from_file_location("_verify_requirements_reconcile", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"無法載入 {path}")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_rules = _load_reconcile()
balance, equal, read_json, require = _rules.balance, _rules.equal, _rules.read_json, _rules.require


class PropertyFailure(AssertionError):
    """A comparison or conservation check failed for a concrete input."""


class ModelFailure(Exception):
    """Only exceptions raised by a call to the candidate or baseline are counterexamples."""

    def __init__(self, function, inputs, cause):
        kind = type(cause).__name__
        super().__init__(f"{function} {inputs!r} {kind} {cause}")
        try:
            json.dumps(inputs, allow_nan=False)
        except (TypeError, ValueError):
            inputs = repr(inputs)
        self.example = dict(function=function, args=inputs, exception_type=kind, message=str(cause))
        for note in getattr(cause, "__notes__", []):
            self.add_note(note)


def call_model(function, args):
    inputs = deepcopy(args)
    try:
        return function(*inputs)
    except Exception as error:
        raise ModelFailure(function.__name__, args, error) from error


def solve(ac, module):
    import z3

    obligations = getattr(module, ac["check"])()
    require(isinstance(obligations, dict) and obligations, "沒有 Z3 檢查項目")
    findings = []
    for label, (domain, claim) in obligations.items():
        require(isinstance(label, str) and label and z3.is_bool(domain) and z3.is_bool(claim),
                "每個 Z3 查詢都需要名稱、布林前提和布林性質")
        solver = z3.Solver()
        solver.set(timeout=5000)
        solver.add(domain)
        result = solver.check()
        if result == z3.unsat:
            findings.append(("FAILED", f"{label} 前提矛盾或必要分支不可達"))
            continue
        if result == z3.unknown:
            findings.append(("UNVERIFIED", f"{label} 前提未知 {solver.reason_unknown()}"))
            continue
        solver.add(z3.Not(claim))
        result = solver.check()
        if result == z3.sat:
            findings.append(("FAILED", f"{label} 反例 {solver.model()}"))
        elif result == z3.unknown:
            findings.append(("UNVERIFIED", f"{label} 未知 {solver.reason_unknown()}"))
        else:
            findings.append(("PASS", f"{label} 前提可滿足，否定性質無解"))
    status = max((r[0] for r in findings), key=("PASS", "UNVERIFIED", "FAILED").index)
    return status, "。".join(detail for _, detail in findings)


def exercise(ac, module):
    from hypothesis import given, settings
    import model

    name = ac["check"]
    target = getattr(model, name)
    project = getattr(model, "encode_" + name, None)
    fixed = {}
    oracle = getattr(module, "expected_" + name)
    require(oracle is not target, "驗收函式直接引用受測函式")
    old = getattr(model, "old_" + name) if ac["role"] != "target" else None
    require(old is not target, "既有行為直接引用受測函式，缺少比較基準")
    entries = getattr(module, "postings_" + name) if ac["transfer"] else None

    def compare(args, source, actual, wanted):
        if not equal(actual, wanted):
            error = PropertyFailure(f"{source} {args!r} 實際 {actual!r}，預期 {wanted!r}")
            values = dict(function=name, comparison=source, args=args, actual=actual, expected=wanted)
            try:
                error.example = json.loads(json.dumps(values, allow_nan=False))
            except (TypeError, ValueError):
                error.example = {k: repr(v) for k, v in values.items()}
            raise error

    def check(args, case=None):
        require(isinstance(args, (tuple, list)), "輸入策略應產生引數 tuple 或 list")
        expected = oracle(*deepcopy(args))
        if case is not None:
            compare(args, "獨立算例與驗收函式不符", expected, case["expect"])
            if ac["role"] == "reproduce":
                compare(args, "舊版錯誤未重現", call_model(old, args), case["before"])
        inputs = call_model(project, args) if project else args
        require(isinstance(inputs,(tuple,list)), "模型轉換須產生引數 tuple 或 list")
        actual = call_model(target, inputs)
        if case is not None:
            fixed[case["id"]] = dict(args=list(inputs),actual=actual)
        compare(args, "目標模型", actual, expected)
        if ac["role"] == "preserve":
            compare(args, "新舊行為不同", actual, call_model(old, args))
        if entries is not None:
            try:
                return balance(entries(deepcopy(args), actual))
            except AssertionError as error:
                raise PropertyFailure(f"{args!r} {error}") from error
        return False

    movements = [check(case["args"], case) for case in ac["examples"]]
    require(not ac["transfer"] or any(movements), "移轉須有至少一組實際產生分錄的固定算例")
    count = 0

    @settings(max_examples=100, derandomize=True, database=None, deadline=None,
              report_multiple_bugs=False)
    @given(getattr(module, "inputs_" + name)())
    def property_test(args):
        nonlocal count
        check(args)
        count += 1

    property_test()
    require(count > 0, "沒有有效的性質測試")
    return "PASS", f"{ac['role']} 固定算例 {len(movements)} 組，性質測試 {count} 次", fixed


def challenge(ac, item, module):
    """A raised exception or invalid output is never a successful discrimination."""
    row = dict(id=item["id"], engine="mutation", ac=ac["id"], killed_by=[])
    try:
        fn = getattr(module, item["function"])
        observations = []
        for case in ac["examples"]:
            actual = fn(*deepcopy(case["args"]))
            # Disallow accidental non-JSON results, including tuples that round-trip as lists.
            require(equal(actual, json.loads(json.dumps(actual, allow_nan=False))),
                    "錯誤版本的回傳值必須為 JSON 資料")
            if not equal(actual, case["expect"]):
                observations.append(dict(case=case["id"], actual=actual))
        ids = [o["case"] for o in observations]
        row.update(killed_by=ids, observations=observations, status="PASS" if ids else "FAILED",
                   detail=item["risk"] + ("，辨認案例 " + ", ".join(ids) if ids else "，所有固定案例皆未辨認"))
    except Exception as error:
        row.update(status="UNVERIFIED", detail=f"{item['function']} {type(error).__name__} {error}")
    return row


def run(engine, directory):
    ledger = read_json(directory / "ledger.json")
    cases = ledger["acceptance"]
    sys.path.insert(0, str(directory))
    if engine == "mutation":
        module = importlib.import_module("mutants")
        return [challenge(ac, item, module) for ac, item in _rules.mutations(ledger)]
    if engine == "z3":
        checker, module = solve, importlib.import_module("constraints")
    else:
        checker, module = exercise, importlib.import_module("test_properties")
    rows = []
    for ac in cases:
        if "check" not in ac:
            continue
        row = dict(id=ac["id"], engine=engine)
        try:
            status, detail, *observed = checker(ac, module)
            if observed:
                row["fixed"]=observed[0]
        except Exception as error:
            notes = getattr(error, "__notes__", [])
            if isinstance(error, (ModelFailure, PropertyFailure)):
                status, detail = "FAILED", str(error)
            else:
                status, detail = "UNVERIFIED", f"{type(error).__name__} {error}"
            if isinstance(error, (ModelFailure, PropertyFailure)) and hasattr(error, "example"):
                row["counterexample"] = dict(error.example, notes=notes)
            detail = "\n".join([detail, *notes])
        rows.append(dict(row, status=status, detail=detail))
    return rows


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        results = run(sys.argv[1], Path(sys.argv[2]))
    print(json.dumps(results, ensure_ascii=True))
