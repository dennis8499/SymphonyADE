"""Shared, source-anchored control flow and lazy enumeration of ordered paths."""

from __future__ import annotations

import re
import subprocess
from collections import defaultdict
from pathlib import Path

from catalog import digest, local, require, signature
from frontends import EXT, native, python_tree, unicode_offsets

DECISIONS = {"if", "and", "or", "loop", "do", "each", "switch", "try", "coalesce"}
LOOPS = {"loop", "do", "each"}
END = {"break", "continue", "throw", "return"}
FAILURES = (
    OSError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    RecursionError,
    SyntaxError,
    subprocess.SubprocessError,
)
EFFECTS = {
    "storage": r"(?i)\b(?:insert|update|delete|write|savechanges|commit|rollback|save|execute|exec|persist|flush|remove|add|query|prepare)\w*$|\bdb\..*\.(?:run|get|all)$|\bdb\.close$",
    "event": r"(?i)(?:notify|publish|dispatch|send|emit|enqueue)\w*$",
    "http": r"(?i)(?:fetch|requests\.\w+|axios(?:\.\w+)?|http\w*\.\w+|client\.\w+)$",
}
TEMPLATES = {
    "數量守恆": r"(?i)stock|units|quantity|balance|transfer|amount|debit|credit|庫存|調撥",
    "冪等性": r"(?i)retry|idempoten|duplicate|reference|重送|冪等",
    "狀態機": r"(?i)state|status|transition|cancel|狀態",
    "交易一致性": r"(?i)rollback|commit|transaction|failure|回滾",
    "權限與身分": r"(?i)owner|role|user_?id|permission|authorized|allowed|權限",
    "計算正確性": r"(?i)discount|tax|price|round|decimal|折扣|[+\-*/%]",
    "跨層契約": r"(?i)length|len\(|required|max_length|nullable|必填",
    "資料完整性": r"(?i)unique|foreign|distinct|exists|nullable|重複",
    "時間規則": r"(?i)date|time|expire|deadline|validuntil|到期",
    "副作用": r"(?i)write|insert|delete|publish|notify|send|emit|save|寫入",
}


def inside(span, outer):
    return bool(span and outer and outer[0] <= span[0] and span[1] <= outer[1])


def part(text, span):
    return text[slice(*span)] if span else ""


def describe(fn, src, items):
    a, b = fn["r"]
    ftext = src[a:b]
    start = src.rfind("\n\n", 0, a)
    start = max(start, src.rfind("}", 0, a))
    head = src[max(0, start + 1 if start >= 0 else 0, a - 400) : fn["body"][0]]
    routes = re.findall(
        r"""(?i)(?:@(?:app|router|bp)\.(?:get|post|put|delete|patch|route)|@(?:Get|Post|Put|Patch|Delete|Request)Mapping|\[(?:Http\w+|Route)|(?:app|router)\.(?:map)?(?:get|post|put|delete|patch))\s*\(\s*(?:value\s*=\s*)?["']([^"']+)""",
        head,
    )
    events = re.findall(
        r"""(?i)(?:@(?:KafkaListener|RabbitListener|EventListener)|\.on|addEventListener)\s*\(\s*(?:topics\s*=\s*)?['"]([^'"]+)""",
        head,
    )
    fn.update(
        line=src.count("\n", 0, a) + 1,
        last_line=src.count("\n", 0, b) + 1,
        steps=items,
        routes=routes,
        events=events,
        effects=[],
        unsafe_semantics=bool(re.search(r"\+\+|--|\b(?:unchecked|checked|ref|out|yield|await)\b", ftext)),
        attributes=[],
        gaps=[],
        templates=[k for k, p in TEMPLATES.items() if re.search(p, ftext)],
    )
    if re.search(
        r"(?i)(@Scheduled|BackgroundService|ExecuteAsync|IHostedService|setInterval|@.*task\b|@.*cron)",
        head,
    ):
        fn["attributes"].append("background")
    if re.search(r"(?i)on\w+\s*=|addEventListener", head):
        fn["attributes"].append("ui")
    if fn["name"].lower() == "main":
        fn["attributes"].append("cli")
    fn["inputs"] = [name for name, _ in fn["p"]]
    if fn["lang"] == "py" and (
        re.search(r"(^|\n)\s*@\w", head) or re.search(r"\b(?:global|nonlocal|del)\b", ftext)
    ):
        fn["unsafe_semantics"] = True
    fn["assignments"] = [
        dict(
            name=m[1], expression=m[2][:200], depends_on=sorted(set(re.findall(r"\b[A-Za-z_]\w*\b", m[2])))
        )
        for m in re.finditer(r"(\b\w+(?:\.\w+)*)\s*[+\-*/]?=(?!=|>)\s*([^;\n]+)", ftext)
    ]
    for n in items:
        n["line"] = src.count("\n", 0, n["r"][0]) + 1
        n["id"] = signature([fn["id"], n["k"], n["r"]])[:16]
        k = n["k"]
        if k in DECISIONS:
            n["expr"] = part(src, n.get("test"))
            if k == "switch":
                n["choices"] = list(range(len(n["arms"]) + (not n["fallback"])))
            elif k == "try":
                n["choices"] = list(range(1 + len(n["arms"])))
            else:
                n["choices"] = [0, 1]
            if k in LOOPS:
                length = (
                    re.fullmatch(r"\(\s*([\w, ]+)\s*\)", n["expr"])
                    if k == "each" and fn["lang"] == "py"
                    else None
                )
                if length and "," in length[1]:
                    n["fixed"] = len([x for x in length[1].split(",") if x.strip()])
                numeric = re.fullmatch(r"range\(\s*(\d+)\s*\)", n["expr"]) if k == "each" else None
                if numeric:
                    n["fixed"] = int(numeric[1])
            if k == "coalesce" or (k in LOOPS and not n.get("test")):
                fn["gaps"].append(f"L{n['line']} conditional trace unsupported")
        if k == "opaque":
            fn["gaps"].append(f"L{n['line']} dynamic control")
        if k == "return":
            n["expr"] = part(src, n.get("value"))
        if k == "call":
            n["targets"] = []
            name = n["name"]
            n["effect"] = next((label for label, p in EFFECTS.items() if re.search(p, name)), "")
            if n["effect"]:
                fn["effects"].append(dict(kind=n["effect"], call=name, line=n["line"], id=n["id"]))
            raw = part(src, n["r"])
            n["endpoint"] = next(iter(re.findall(r"""['"]([^'"]+)['"]""", raw)), "")
            if name in (
                "eval",
                "exec",
                "getattr",
                "Invoke",
                "getDeclaredMethod",
                "__import__",
            ) or re.search(r"Reflection|\.Invoke$|\.invoke$|\[.+\]$", name):
                fn["gaps"].append(f"L{n['line']} dynamic dispatch")
    if not fn["block"]:
        fn["expression"] = part(src, fn["body"])
    if fn["lang"] == "java":
        ns = re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", src)
        fn["package"] = ns[1] if ns else ""
    return fn


def parse_files(index, root):
    files = defaultdict(dict)
    gaps = []
    for path, info in index["files"].items():
        if info["role"] != "product":
            continue
        ext = Path(path).suffix.lower()
        if ext not in EXT:
            gaps.append(
                [
                    path,
                    "contract only"
                    if ext in (".sql", ".html", ".graphql", ".proto", ".prisma")
                    else "unsupported language",
                ]
            )
            continue
        raw = local(root, path).read_bytes()
        require(digest(raw) == info["sha256"], "source changed")
        files[EXT[ext]][path] = raw.decode("utf-8-sig")
    funcs = {}
    for lang, batch in files.items():
        if lang != "py":
            try:
                output = native(lang, batch)
            except FAILURES as e:
                gaps.extend([p, str(e)[:300]] for p in batch)
                continue
        for path, src in batch.items():
            try:
                result = python_tree(src) if lang == "py" else output[path]
                nodes = result["nodes"]
                if result["errors"]:
                    gaps.append([path, "parse: " + str(result["errors"])])
                if lang != "py":
                    unicode_offsets(src, nodes)
                definitions = sorted(
                    [n for n in nodes if n["k"] == "fn"], key=lambda n: n["r"][1] - n["r"][0]
                )
                assigned = defaultdict(list)
                for n in nodes:
                    if n["k"] == "fn":
                        continue
                    f = next((d for d in definitions if inside(n["r"], d["body"])), None)
                    if f is not None:
                        assigned[id(f)].append(n)
                    elif n["k"] in DECISIONS | {"call", "throw", "opaque"}:
                        gaps.append(
                            [path, f"module-level {n['k']} L{src.count(chr(10), 0, n['r'][0]) + 1}"]
                        )
                for fn in definitions:
                    key = signature([lang, path, fn["owner"], fn["name"], fn["r"][0], fn["p"]])[:16]
                    fn.update(id=key, path=path, lang=lang)
                    require(key not in funcs, "duplicate function")
                    funcs[key] = describe(fn, src, assigned[id(fn)])
                if not definitions:
                    gaps.append([path, "no executable function identified"])
            except FAILURES as e:
                gaps.append([path, f"{type(e).__name__} {str(e)[:200]}"])
    link(funcs)
    return funcs, gaps


def link(funcs):
    by_name = defaultdict(list)
    endpoints = defaultdict(list)
    for f in funcs.values():
        by_name[f["lang"], f["name"], len(f["p"])].append(f)
        for r in f["routes"] + f["events"]:
            endpoints[r].append(f["id"])
    for f in funcs.values():
        for n in f["steps"]:
            if n["k"] != "call":
                continue
            short = n["name"].split(".")[-1]
            targets = by_name[f["lang"], short, n["arity"]]
            same = [g for g in targets if g["path"] == f["path"] and g["owner"] == f["owner"]]
            if same and "." not in n["name"]:
                targets = same
            n["targets"] = [g["id"] for g in targets]
            if n["effect"] in ("http", "event"):
                n["remote"] = endpoints[n["endpoint"]]
                if not n["remote"]:
                    f["gaps"].append(f"L{n['line']} external boundary")
            if len(n["targets"]) > 1:
                f["gaps"].append(f"L{n['line']} ambiguous dispatch")
            elif (
                not targets
                and not n["effect"]
                and n["name"]
                not in {
                    "int",
                    "str",
                    "bool",
                    "len",
                    "abs",
                    "range",
                    "float",
                    "min",
                    "max",
                    "dict",
                    "list",
                    "tuple",
                    "set",
                    "sum",
                    "sorted",
                    "enumerate",
                    "zip",
                    "Number",
                    "Boolean",
                    "String",
                    "Object",
                    "Math.max",
                    "Math.min",
                    "JSON.stringify",
                    "JSON.parse",
                    "readFileSync",
                    "console.log",
                    "print",
                }
            ):
                f["gaps"].append(f"L{n['line']} unresolved call {n['name'][:80]}")


def region(items, span):
    return [n for n in items if inside(n["r"], span)]


def block(items):
    """Materialize structured basic blocks; child lists are never copied across paths."""
    todo = sorted(items, key=lambda n: (n["r"][0], -n["r"][1], n["k"] == "opaque"))
    out = []
    while todo:
        n = todo.pop(0)
        children = []
        while todo and inside(todo[0]["r"], n["r"]):
            children.append(todo.pop(0))
        k = n["k"]
        if k in DECISIONS:
            row = {**n}
            for key in ("test", "yes", "no", "fin"):
                row[key] = block(region(children, n.get(key)))
            row["arms"] = [block(region(children, s)) for s in n.get("arms", [])]
            out.append(row)
        else:
            out.extend(block(children))
            if k != "opaque":
                out.append(n)
    return out


def walks(nodes, bound):
    """Yield a stream of (ordered events, exit kind, expression). Calls are expanded separately."""

    def seq(code, i=0):
        if i == len(code):
            yield (), "", ""
            return
        for path, stop, expr in one(code[i]):
            if stop:
                yield path, stop, expr
            else:
                for rest, end, val in seq(code, i + 1):
                    yield path + rest, end, val

    def event(n, i):
        return (n["id"] + "." + str(i),)

    def loop(n, count=0):
        k = n["k"]
        limit = max(bound, min(n.get("fixed", 0), 256))
        for pre, _, _ in seq(n["test"]):
            if k == "do" and count == 0:
                pre = ()
            elif "fixed" not in n or n["fixed"] == count:
                for path, s, v in seq(n["no"]):
                    yield pre + event(n, 0) + path, s, v
            if count >= limit or count >= n.get("fixed", limit):
                continue
            enter = () if k == "do" and count == 0 else pre + event(n, 1)
            for path, stop, value in seq(n["yes"]):
                if stop in ("return", "throw", "break"):
                    yield enter + path, "" if stop == "break" else stop, value
                else:
                    for more, s, v in loop(n, count + 1):
                        yield enter + path + more, s, v

    def one(n):
        k = n["k"]
        if k in END:
            yield (), k, n.get("expr", "")
        elif k == "call":
            yield ("@" + n["id"],), "", ""
        elif k in LOOPS:
            yield from loop(n)
        elif k == "try":
            for i, arm in enumerate([n["yes"], *n["arms"]]):
                for p, s, v in seq(arm):
                    if not i and s == "throw" and n["arms"]:
                        continue
                    rest = n["no"] if not i and not s else []
                    for q, t, w in seq(rest):
                        for z, u, y in seq(n["fin"]):
                            yield event(n, i) + p + q + z, u or t or s, y if u else w if t else v
        else:
            for pre, _, _ in seq(n["test"]):
                for choice in n["choices"]:
                    if k == "switch":
                        arm = n["arms"][choice] if choice < len(n["arms"]) else []
                    elif k in ("or", "coalesce"):
                        arm = n["yes"] if choice == 0 else []
                    else:
                        arm = n["yes"] if choice else n["no"]
                    for p, stop, value in seq(arm):
                        yield (
                            pre + event(n, choice) + p,
                            "" if k == "switch" and stop == "break" else stop,
                            value,
                        )

    yield from seq(nodes)


def local_trace(path):
    return [x for x in path if not x.startswith("@")]


def expand(root, graphs, funcs, bound, depth, stack=()):
    """Interprocedural traces are matched as a nested sequence, never by joining hit counts."""
    calls = {n["id"]: n for n in funcs[root]["steps"] if n["k"] == "call"}

    def splice(path):
        for i, token in enumerate(path):
            if not token.startswith("@"):
                continue
            call = calls[token[1:]]
            targets = call.get("remote") or call["targets"]
            if not targets:
                yield from (path[:i] + p for p in splice(path[i + 1 :]))
            for target in targets:
                if (stack + (root,)).count(target) > depth:
                    funcs[root]["recursive"] = True
                    continue
                for child in expand(target, graphs, funcs, bound, depth, stack + (root,)):
                    for rest in splice(path[i + 1 :]):
                        yield path[:i] + child + rest
            return
        yield path

    for path, _, _ in walks(graphs[root], bound):
        for sequence in splice(path):
            yield (">" + root,) + sequence + ("<" + root,)
