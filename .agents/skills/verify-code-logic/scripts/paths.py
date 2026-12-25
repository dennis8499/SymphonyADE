"""Persistent path frontier. Keys include the complete ordered trace, not just edge sets."""

from __future__ import annotations

import json
from collections import defaultdict
from itertools import islice

from catalog import require, signature, strict
from flow import FAILURES, LOOPS, block, expand, walks
from invariants import probe_cases
from symbolic import Solver, synthesize

SCHEMA = """
CREATE TABLE IF NOT EXISTS task(id TEXT PRIMARY KEY, fingerprint TEXT, doc TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS path(fn TEXT,grouping TEXT,trace TEXT,state TEXT,detail TEXT,PRIMARY KEY(fn,grouping,trace));
CREATE TABLE IF NOT EXISTS sample(key TEXT PRIMARY KEY,fn TEXT,args TEXT,record TEXT);
CREATE INDEX IF NOT EXISTS pending ON sample(fn,record IS NULL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,doc TEXT);
"""


def pack(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def seed(db, fn, args):
    key = fn["id"] + "/" + signature(args)[:20]
    db.execute("insert or ignore into sample values(?,?,?,null)", (key, fn["id"], pack(args)))


def meta(db, k, x):
    db.execute("insert or replace into meta values (?,?)", (k, pack(x)))


def get(db, k):
    return strict(db.execute("select doc from meta where key=?", (k,)).fetchone()[0])


def save_task(db, f, done=False):
    db.execute("update task set doc=?, done=? where id=?", (pack(f), int(done), f["id"]))


def tasks(db):
    return {key: strict(doc) for key, doc in db.execute("select id,doc from task order by rowid")}


def traces(events, funcs):
    """Require balanced entry/exit markers with branches owned by the active frame."""
    stack = []
    hits = []
    for i, e in enumerate(events):
        if e.startswith(">"):
            key = e[1:]
            require(key in funcs, "unknown function")
            stack.append((key, i, []))
        elif e.startswith("<"):
            require(stack and stack[-1][0] == e[1:], "unbalanced trace")
            key, start, path = stack.pop()
            hits.append((key, path, events[start : i + 1]))
        else:
            require(stack, "branch without frame")
            key = stack[-1][0]
            require(e in funcs[key]["edges"], "unknown edge")
            stack[-1][-1].append(e)
    require(not stack, "unterminated trace")
    return hits


def put(db, fn, group, trace, detail):
    db.execute(
        "insert or ignore into path values(?,?,?,?,?)",
        (fn["id"], group, pack(trace), detail.get("state", "OPEN"), pack(detail)),
    )


def enumerate_paths(db, funcs, z, opts, fn, graphs):
    key = fn["id"]
    model = Solver(z, fn)
    for n in fn["steps"]:
        if n["k"] in LOOPS and ("fixed" not in n or n["fixed"] > max(256, opts["loop_bound"])):
            fn["gaps"].append(f"L{n['line']} loop boundary {opts['loop_bound']}")
    for probe in probe_cases(fn):
        seed(db, fn, probe)
    for rule in fn["rules"]:
        for case in rule.get("cases", []):
            seed(db, fn, case["args"])
    for args in islice(synthesize(fn, opts["examples"]), opts["examples"]):
        seed(db, fn, args)
    resume = fn.get("frontier", 0)
    for j, (path, stop, value) in enumerate(walks(graphs[key], opts["loop_bound"]), 1):
        if j <= resume:
            continue
        detail = model.check(path, stop, value)
        for args in detail.pop("seeds"):
            seed(db, fn, args)
        put(db, fn, "path", detail.pop("trace"), detail)
        fn["frontier"] = j
        yield
    if any(n["k"] == "call" and (n["targets"] or n.get("remote")) for n in fn["steps"]):
        for j, trace in enumerate(
            expand(key, graphs, funcs, opts["loop_bound"], opts["recursion_bound"]), 1
        ):
            if j <= fn.get("flow_frontier", 0):
                continue
            put(db, fn, "flow", trace, {})
            fn["flow_frontier"] = j
            yield
    if fn.get("recursive"):
        fn["gaps"].append("recursion boundary " + str(opts["recursion_bound"]))
    if db.execute(
        "select 1 from path where fn=? and detail like '%\"unknown\":%' limit 1", (key,)
    ).fetchone():
        fn["gaps"].append("求解器未能判定部分路徑")


def round_robin(db, funcs, z, opts, remaining):
    """Persist after each quantum. A crash can only lose the active batch."""
    pending = {k for (k,) in db.execute("select id from task where done=0")}
    active = {}
    graphs = {k: block(v["steps"]) for k, v in funcs.items()}
    for k, f in funcs.items():
        if k in pending:
            active[k] = enumerate_paths(db, funcs, z, opts, f, graphs)
    while active:
        for k, stream in list(active.items()):
            if remaining == 0:
                return False, 0
            f = funcs[k]
            finished = False
            try:
                for _ in range(opts["batch_size"]):
                    next(stream)
            except StopIteration:
                finished = True
            except (*FAILURES, RuntimeError, ArithmeticError) as err:
                f["gaps"].append("enumeration: " + str(err)[:200])
                finished = True
            if finished:
                del active[k]
            f["gaps"] = list(dict.fromkeys(f["gaps"]))
            save_task(db, f, finished)
            db.commit()
            remaining -= 1
    # A caller cannot traverse a child path proven impossible over the whole typed
    # domain. Keep the child's proof as the witness, even when the child was
    # enumerated in a later batch than its caller.
    for key, trace in db.execute("select fn,trace from path where grouping='flow' and state='OPEN'"):
        for child, steps, _ in traces(strict(trace), funcs):
            proof = db.execute(
                "select detail from path where fn=? and grouping='path' and trace=? and state='UNREACHABLE'",
                (child, pack(steps)),
            ).fetchone()
            if proof:
                db.execute(
                    "update path set state='UNREACHABLE',detail=? where fn=? and grouping='flow' and trace=?",
                    (pack(dict(child=child, proof=strict(proof[0]))), key, trace),
                )
                break
    # Descendant boundary values give entrypoints a second chance at uncovered callees.
    for k, f in funcs.items():
        for n in f["steps"]:
            for target in n.get("targets", []):
                if funcs[target]["inputs"] == f["inputs"]:
                    for (args,) in db.execute(
                        "select args from sample where fn=? limit ?", (target, opts["examples"])
                    ).fetchall():
                        seed(db, f, strict(args))
    db.commit()
    return True, remaining


def hits(db, funcs):
    """Recompute all hits, including nested calls from changed callers, from product traces."""
    db.execute("update path set state='OPEN' where state='HIT'")
    seen = defaultdict(set)
    for (doc,) in db.execute("select record from sample where record is not null"):
        row = strict(doc)
        if "unverified" in row or not row.get("trace"):
            continue
        try:
            observed = traces(row["trace"], funcs)
        except ValueError:
            continue
        for key, path, frame in observed:
            seen[key].update(["entry", *path])
            for group, trace in (("path", path), ("flow", frame)):
                prior = db.execute(
                    "select state from path where fn=? and grouping=? and trace=?",
                    (key, group, pack(trace)),
                ).fetchone()
                if prior is not None and prior[0] == "UNREACHABLE":
                    funcs[key]["gaps"].append("實測推翻不可達判定")
                if prior is None and group == "path":
                    funcs[key]["gaps"].append("實測路徑超出已列舉範圍")
                db.execute(
                    "update path set state='HIT' where fn=? and grouping=? and trace=?",
                    (key, group, pack(trace)),
                )
    for k, f in funcs.items():
        f["observed"] = sorted(seen[k])
        f["gaps"] = sorted(set(f["gaps"]))
        save_task(db, f, True)
    db.commit()
