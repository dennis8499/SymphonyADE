"""Independent rule records, deterministic question grouping and a non-executable expression language."""

from __future__ import annotations

import ast
import operator
import re
from decimal import Decimal
from pathlib import Path

from catalog import local, require, signature, strict
from flow import TEMPLATES
from invariants import OPTIONS, infer_from_docs, layer_conflicts, oracle, proposals
from ledger import same

OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
MATH_ERRORS = (TypeError, ValueError, KeyError, IndexError, ArithmeticError, SyntaxError, RecursionError)


def evaluate(expr, values, z=None):
    """No eval, reflection, user callable or arbitrary attribute access."""

    def walk(n):
        t = type(n)
        if t is ast.Name:
            return values[n.id]
        if t is ast.Constant and type(n.value) in (int, str, bool, type(None)):
            return n.value
        if t is ast.UnaryOp:
            a = walk(n.operand)
            if isinstance(n.op, ast.Not):
                return z.Not(a) if z else not a
            if isinstance(n.op, ast.USub):
                return -a
        if t is ast.BinOp and type(n.op) in OPS:
            a, b = walk(n.left), walk(n.right)
            if not z and isinstance(n.op, ast.Mult):
                require(
                    not isinstance(a, (str, list)) and not isinstance(b, (str, list)),
                    "invalid multiplication",
                )
            return OPS[type(n.op)](a, b)
        if t is ast.Compare and len(n.ops) == 1 and type(n.ops[0]) in OPS:
            return OPS[type(n.ops[0])](walk(n.left), walk(n.comparators[0]))
        if t is ast.BoolOp:
            if z:
                return (z.And if isinstance(n.op, ast.And) else z.Or)(*[walk(a) for a in n.values])
            return (all if isinstance(n.op, ast.And) else any)(walk(a) for a in n.values)
        if t is ast.IfExp:
            cond = walk(n.test)
            return z.If(cond, walk(n.body), walk(n.orelse)) if z else walk(n.body if cond else n.orelse)
        if t is ast.Subscript and not z:
            return walk(n.value)[walk(n.slice)]
        if t in (ast.List, ast.Tuple) and not z:
            return [walk(e) for e in n.elts]
        if t is ast.Dict and not z:
            return {walk(k): walk(v) for k, v in zip(n.keys, n.values)}
        if t is ast.Call and isinstance(n.func, ast.Name) and not n.keywords:
            args = [walk(a) for a in n.args]
            if n.func.id == "len" and len(args) == 1:
                return z.Length(args[0]) if z else len(args[0])
            if not z and n.func.id == "decimal" and len(args) == 1:
                return Decimal(str(args[0]))
        raise ValueError("unsupported expression")

    require(isinstance(expr, str) and 0 < len(expr) <= 2048, "expression too long")
    return walk(ast.parse(expr.strip(), mode="eval").body)


def validate(rule, fn):
    require(
        isinstance(rule, dict) and isinstance(rule.get("text"), str) and rule["text"].strip(),
        "缺少規則文字",
    )
    require(
        rule.get("cases") or rule.get("expect") or rule.get("assert") or rule.get("template") in OPTIONS,
        "缺少預期",
    )
    require(sum(key in rule for key in ("assert", "expect", "template")) <= 1, "規則只能使用一種預期定義")
    template = rule.get("template")
    arity = {"transfer": 2, "transition": 2, "before": 2, "idempotent": 4, "rollback": 4}
    if template in arity:
        require(len(fn["p"]) == arity[template], f"{template} 參數數量不符")
    if template == "transfer":
        require(
            all(isinstance(rule.get(k), str) and rule[k] for k in ("unit", "from", "to"))
            and rule["from"] != rule["to"],
            "移轉單位或帳戶無效",
        )
    if template == "transition":
        mapping = rule.get("transitions")
        require(
            isinstance(mapping, dict)
            and mapping
            and all(isinstance(v, dict) for v in mapping.values())
            and "otherwise" in rule,
            "狀態轉換表或預設值無效",
        )
    if template in ("length", "permission", "amount"):
        require(type(rule.get("arg")) is int and 0 <= rule["arg"] < len(fn["p"]), "參數索引無效")
    if template == "amount":
        require(rule.get("rounding") in ("half_up", "half_even"), "未指定有效的進位方式")
    require(
        all(isinstance(p, list) and len(p) == len(fn["p"]) for p in rule.get("probes", [])),
        "probes 參數錯誤",
    )
    for field in ("expect", "when", "assert"):
        if field not in rule:
            continue
        expr = rule[field]
        require(isinstance(expr, str) and 0 < len(expr) <= 2048, "規則格式無效")
        for n in ast.walk(ast.parse(expr, mode="eval")):
            require(
                isinstance(
                    n,
                    (
                        ast.Expression,
                        ast.Name,
                        ast.Constant,
                        ast.UnaryOp,
                        ast.Not,
                        ast.USub,
                        ast.BinOp,
                        ast.Compare,
                        ast.BoolOp,
                        ast.And,
                        ast.Or,
                        ast.IfExp,
                        ast.Subscript,
                        ast.List,
                        ast.Tuple,
                        ast.Dict,
                        ast.Call,
                        ast.Load,
                        *OPS.keys(),
                    ),
                ),
                "規則包含不支援的語法",
            )
            if isinstance(n, ast.Name):
                require(
                    n.id in fn["inputs"] + ["len", "decimal"] + (["actual"] if field == "assert" else []),
                    "未知規則參數 " + n.id,
                )
            if isinstance(n, ast.Call):
                require(isinstance(n.func, ast.Name) and n.func.id in ("len", "decimal"), "不允許呼叫程式")
    for case in rule.get("cases", []):
        require(
            isinstance(case["args"], list) and len(case["args"]) == len(fn["p"]) and "expect" in case,
            "固定案例無效",
        )
    return rule


def assess(rule, fn, args, actual):
    values = dict(zip(fn["inputs"], args))
    if "when" in rule and not evaluate(rule["when"], values):
        return None
    if rule.get("template"):
        return oracle(rule, args, actual)
    fixed = next((c for c in rule.get("cases", []) if same(c["args"], args)), None)
    if "expect" in rule or fixed:
        expected = evaluate(rule["expect"], values) if "expect" in rule else fixed["expect"]
        if fixed:
            require(same(expected, fixed["expect"]), "規則與獨立算例矛盾")
        if isinstance(expected, Decimal):
            return dict(expected=str(expected), match=Decimal(str(actual)) == expected)
        return dict(expected=expected, match=same(expected, actual))
    if "assert" in rule:
        return dict(
            expected=rule["assert"], match=evaluate(rule["assert"], dict(values, actual=actual)) is True
        )
    return None


def discover(root, index, funcs, decisions):
    gaps = []
    hints = []
    approved = []
    limits = []
    documents = []
    for path, info in index["files"].items():
        if info["role"] == "product" and Path(path).suffix.lower() not in (
            ".html",
            ".sql",
            ".ts",
            ".cs",
            ".java",
            ".py",
            ".js",
            ".jsx",
            ".tsx",
        ):
            continue
        src = local(root, path).read_text("utf-8-sig")
        if Path(path).name == "verify-logic.json":
            try:
                for rule in strict(src)["rules"]:
                    approved.append((path, rule))
            except (ValueError, KeyError, TypeError):
                gaps.append([path, "invalid rule manifest"])
        for line, s in enumerate(src.splitlines(), 1):
            if info["role"] == "doc" and re.search(
                r"(?i)回滾|轉到|編號|交易|roll\s*back|from .* to|same (?:request|transaction|reference)", s
            ):
                documents.append((path, line, s[:240]))
            if info["role"] == "doc" and s.strip().startswith("@verify "):
                try:
                    approved.append((f"{path}#{line}", strict(s.strip()[8:])))
                except ValueError:
                    gaps.append([path, f"invalid @verify L{line}"])
            if info["role"] in ("doc", "test", "config"):
                for kind, pattern in TEMPLATES.items():
                    if re.search(pattern, s) and (info["role"] != "test" or line in info["assertions"]):
                        hints.append(dict(source=path, line=line, template=kind, role=info["role"]))
            for m in re.finditer(
                r"""(?i)(?:maxlength["']?|max_length|stringlength|varchar|\.length\s*>|between\s+\d+\s+and)\s*[:=(]?\s*["']?(\d+)""",
                s,
            ):
                field = re.search(
                    r"""(?i)(?:name|id)\s*=\s*["']([\w.-]+)|(\w+)\.length|(\w+)\s+(?:varchar|text)""", s
                )
                limits.append(
                    dict(
                        path=path,
                        line=line,
                        limit=int(m[1]),
                        field=next((x for x in field.groups() if x), "") if field else "",
                    )
                )
    for f in funcs.values():
        f["rules"] = []
        f["suggestions"] = list(infer_from_docs(f, documents))
        f["basis"] = signature(
            [
                f["id"],
                index["files"][f["path"]]["sha256"],
                f["p"],
                [
                    (x["source"], index["files"][x["source"]]["sha256"])
                    for x in hints
                    if x["template"] in f["templates"] and x["role"] != "test"
                ],
            ]
        )
        f["question"] = "Q-" + f["basis"][:14]
    for source, rule in approved:
        try:
            hits = [
                f
                for f in funcs.values()
                if rule["target"]
                in (f["id"], f["path"] + "::" + f["name"], f["path"] + "::" + f["owner"] + "." + f["name"])
            ]
            require(len(hits) == 1, "找不到唯一函式 " + str(rule["target"]))
            f = hits[0]
            f["rules"].append(dict(validate(rule, f), source=source))
        except MATH_ERRORS as e:
            gaps.append([source, str(e)])
    for f in funcs.values():
        q = f["question"]
        if q in decisions:
            f["rules"] = [dict(validate(d, f), source=q) for d in decisions[q]]
        f["limits"] = [l["limit"] for l in limits if l["path"] == f["path"] or l["field"] in f["inputs"]]
    conflicts = layer_conflicts(limits)
    for conflict in conflicts:
        for f in funcs.values():
            if any(
                v["path"] == f["path"] and f["line"] <= v["line"] <= f["last_line"]
                for v in conflict["sources"]
            ):
                f.setdefault("contracts", []).append(conflict)
    return dict(hints=hints, limits=limits, conflicts=conflicts, gaps=gaps)


def follow_up(funcs, info, results):
    questions = []
    for f in funcs.values():
        row = results.get(f["id"], {})
        if "QUESTION" in row["states"]:
            questions.append(
                dict(
                    id=f["question"],
                    target=f["path"] + "::" + f["name"],
                    line=f["line"],
                    inputs=f["inputs"],
                    templates=f["templates"],
                    effects=f["effects"],
                    missing_basis=row["missing_basis"],
                    proposals=proposals(f),
                    suggestions=f["suggestions"],
                    contracts=f.get("contracts", []),
                    references=[x for x in info["hints"] if x["template"] in f["templates"]][:8],
                    observations=[
                        {k: o[k] for k in ("args", "actual", "error", "hypotheses") if k in o}
                        for o in sorted(
                            row.get("samples", []),
                            key=lambda s: (
                                not any(not h["match"] for h in s.get("hypotheses", [])),
                                not any(
                                    isinstance(x, str) and len(x) in c["probes"]
                                    for c in f.get("contracts", [])
                                    for x in s["args"]
                                ),
                            ),
                        )[:5]
                    ],
                    conflict=row.get("conflict", False),
                )
            )
    return questions
