"""Use exact encodings conservatively. All other formulas can only suggest inputs."""

from __future__ import annotations

import re
import sys
from itertools import islice, product
from pathlib import Path

from contracts import MATH_ERRORS, evaluate
from flow import LOOPS, local_trace
from invariants import signature_kind
from setup_env import prepare


def load_solver():
    binary = Path(prepare())
    site = binary.parents[1] / (
        "Lib/site-packages"
        if sys.platform == "win32"
        else f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
    )
    if str(site) not in sys.path:
        sys.path.append(str(site))
    import z3

    return z3


def kind(t, name, fn):
    t = t.lower().strip()
    if t in ("bool", "boolean"):
        return "bool"
    if t in ("str", "string"):
        return "str"
    if t in ("long", "integer", "int", "int32", "int64"):
        return "int"
    if t in ("double", "decimal", "float", "number"):
        return "number"
    if not t or t == "any":
        if name in (
            "allowed",
            "failure",
            "active",
            "member",
            "ready",
            "valid",
            "paid",
            "enabled",
            "success",
        ) or re.match(r"^(is|has|can)[A-Z_]", name):
            return "bool"
        if name.lower() in ("text", "name", "email", "title", "s", "key") or any(
            re.search(
                r"\b" + re.escape(name) + r"\.(?:length|Length)\b|len\(" + re.escape(name) + r"\)",
                n.get("expr", ""),
            )
            for n in fn["steps"]
        ):
            return "str"
        return "int"
    return "object"


def synthesize(fn, budget):
    """Boundary, one-field control, finite cartesian, then deterministic Hypothesis samples."""
    if signature_kind(fn) == "transfer" or any(r.get("template") == "transfer" for r in fn["rules"]):
        return
    numbers = [0, 1, -1, 2, 3]
    literals = []
    for n in fn["steps"]:
        expr = n.get("expr", "")
        for s in re.findall(r"(?<!\w)-?\d{1,14}\b", expr):
            v = int(s)
            numbers.extend([v, v - 1, v + 1])
        literals.extend(re.findall(r"""["']([^'"]{1,80})["']""", expr))
    levels = []
    kinds = []
    for name, t in fn["p"]:
        k = kind(t, name, fn)
        kinds.append(k)
        if k == "str":
            lengths = [0, 1, 2, 3, 50, 51, 100, 101]
            for x in fn["limits"] + numbers:
                if 0 <= x <= 10000:
                    lengths.extend([max(0, x - 1), x, x + 1])
            choices = ["a" * i for i in dict.fromkeys(lengths)] + [" ", "中", "😀"] + literals
        elif k == "bool":
            choices = [False, True]
        elif k == "object":
            choices = [{}, [], None]
        else:
            choices = list(dict.fromkeys(numbers))
            if k == "number":
                choices.extend([0.01, -0.01, 1.005, 0.1])
            if t.lower() == "int" and fn["lang"] != "py" and not any(n["k"] in LOOPS for n in fn["steps"]):
                choices.extend([-2147483648, 2147483647])
        levels.append(choices)
    if not levels:
        yield []
        return
    base = [s[0] for s in levels]
    yield base
    for i, level in enumerate(levels):
        for value in level[1:]:
            yield base[:i] + [value] + base[i + 1 :]
    if "冪等性" in fn["templates"] and len(levels) >= 2:
        for a, b in ((1, 1), (1, 2), (2, 1)):
            yield [s[1] if len(s) > 1 else s[0] for s in levels[:-2]] + [a, b]
    for args in islice(product(*levels), max(4, budget // 2)):
        yield list(args)
    try:
        from hypothesis import given, settings
        from hypothesis import strategies as st

        samples = []

        @settings(max_examples=max(1, budget // 3), derandomize=True, database=None, deadline=None)
        @given(st.tuples(*(st.sampled_from(s) for s in levels)))
        def collect(a):
            samples.append(list(a))

        collect()
        yield from samples
    except ImportError:
        return


def translate(text, lang):
    if lang == "py":
        return text
    text = re.sub(r"\b(true|false)\b", lambda m: m[0].capitalize(), text)
    text = re.sub(r"\b([a-zA-Z_]\w*)\.(?:Length|length)\b", r"len(\1)", text)
    return re.sub(
        r"!(?!=)",
        " not ",
        text.replace("&&", " and ").replace("||", " or ").replace("===", "==").replace("!==", "!="),
    ).strip()


def can_model(fn):
    if fn["gaps"] or fn["assignments"] or not fn["block"]:
        return False
    if any(
        n["k"] not in ("if", "or", "and", "return") or n["k"] == "if" and not n.get("yes")
        for n in fn["steps"]
    ):
        return False
    if fn.get("unsafe_semantics"):
        return False
    return all(
        t
        in (
            ("bool", "int")
            if fn["lang"] in ("py", "cs")
            else ("boolean", "int")
            if fn["lang"] == "java"
            else ("boolean",)
        )
        for _, t in fn["p"]
    )


class Solver:
    def __init__(self, z, fn):
        self.z = z
        self.fn = fn
        self.nodes = {n["id"]: n for n in fn["steps"]}
        self.exact = can_model(fn)
        self.enc = {}
        if z is None:
            return
        self.solver = z.Solver()
        self.solver.set(timeout=2000)
        for name, t in fn["p"]:
            k = kind(t, name, fn)
            x = {"int": z.Int, "number": z.Int, "str": z.String, "bool": z.Bool}.get(k)
            if x:
                v = self.enc[name] = x(name)
                if k == "int" and fn["lang"] in ("cs", "java") and t == "int":
                    self.solver.add(v >= -(2**31), v < 2**31)
                if k == "str":
                    self.solver.add(z.Length(v) <= 10000)

    def witness(self):
        model = self.solver.model()
        args = []
        for name, _ in self.fn["p"]:
            value = model.eval(self.enc[name], model_completion=True)
            if self.z.is_bool(value):
                args.append(self.z.is_true(value))
            elif self.z.is_string_value(value):
                args.append(value.as_string())
            else:
                args.append(value.as_long())
        return args

    def check(self, path, stop, expr):
        row = dict(trace=local_trace(path), exit=stop, proofs=[], seeds=[], guards=[], state="OPEN")
        if self.z is None or len(self.enc) != len(self.fn["p"]):
            return row
        self.solver.push()
        try:
            self._model(row, expr)
        except (*MATH_ERRORS, self.z.Z3Exception, AttributeError, OverflowError):
            row["state"] = "OPEN"
            row["proofs"] = []
        finally:
            self.solver.pop()
        return row

    def _model(self, row, expr):
        z = self.z
        exact = self.exact
        for step in row["trace"]:
            tag, choice = step.split(".")
            n = self.nodes[tag]
            if n["k"] not in ("if", "or", "and", "loop", "do"):
                return
            converted = translate(n["expr"], self.fn["lang"])
            row["guards"].append([converted, int(choice)])
            if self.fn["lang"] != "py" and re.search(r"[+*/%\-]|['\"]|\bnot\b.*[<>=]", converted):
                exact = False
            value = evaluate(converted, self.enc, z)
            if not z.is_bool(value) and type(value) != bool:
                return
            self.solver.add(value if int(choice) else z.Not(value))
        verdict = self.solver.check()
        if verdict == z.unsat and exact:
            row.update(state="UNREACHABLE", constraint=self.solver.sexpr())
        if verdict != z.sat:
            if verdict == z.unknown:
                row["unknown"] = self.solver.reason_unknown()
            return
        row["seeds"].append(self.witness())
        if not (exact and row["exit"] == "return" and expr):
            return
        if self.fn["lang"] != "py" and re.search(r"[+*/%\-'\"]", expr):
            return
        value = evaluate(translate(expr, self.fn["lang"]), self.enc, z)
        for i, rule in enumerate(self.fn["rules"]):
            if "expect" not in rule:
                continue
            self.solver.push()
            try:
                if "when" in rule:
                    self.solver.add(evaluate(rule["when"], self.enc, z))
                if self.solver.check() != z.sat:
                    continue
                expected = evaluate(rule["expect"], self.enc, z)

                def sort(v):
                    return (
                        "bool"
                        if z.is_bool(v) or type(v) == bool
                        else "int"
                        if z.is_int(v) or type(v) == int
                        else "unsupported"
                    )

                if sort(value) != sort(expected) or sort(value) == "unsupported":
                    continue
                self.solver.add(value != expected)
                outcome = self.solver.check()
                if outcome == z.unsat:
                    row["proofs"].append(dict(rule=i, constraint=self.solver.sexpr(), scope="typed path"))
                elif outcome == z.sat:
                    row["seeds"].append(self.witness())
            finally:
                self.solver.pop()
