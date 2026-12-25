"""Drive the actual application and compare with independently sourced expectations."""

from __future__ import annotations

from collections import defaultdict

from catalog import require, strict
from contracts import MATH_ERRORS, assess
from executor import run_cases
from flow import FAILURES
from invariants import oracle
from ledger import same
from paths import hits, pack, save_task, seed, traces


def compare(f, row):
    if "actual" not in row:
        return []
    results = []
    for i, rule in enumerate(f["rules"]):
        try:
            compared = assess(rule, f, row["args"], row["actual"])
            if compared:
                results.append(dict(rule=i, **compared))
        except MATH_ERRORS as err:
            row["unverified"] = "expected: " + str(err)[:140]
    expected = {pack(o["expected"]) for o in results if "assert" not in f["rules"][o["rule"]]}
    if len(expected) > 1:
        row["conflict"] = True
    return results


def run_batch(ctx, cases, lang):
    root, index, funcs, opts = ctx

    def run(candidates, trace):
        return run_cases(root, index, funcs, candidates, lang, opts["executor"], opts["timeout"], trace)

    try:
        rows = run(cases, True)
    except FAILURES as e:
        return {k: dict(args=v, unverified=str(e)[:350]) for k, v in cases.items()}
    repeat = {}
    for key, row in rows.items():
        fid = key.split("/")[0]
        try:
            frames = traces(row["trace"], funcs)
            require(frames and frames[-1][0] == fid, "missing entry trace")
            row["path"] = frames[-1][1]
            if "error" in row:
                row["exception"] = row["error"]
                # A thrown exception is a structural observation, never a passing expectation.
                continue
            row["checks"] = compare(funcs[fid], row)
            for suggestion in funcs[fid]["suggestions"]:
                try:
                    assumption = oracle(suggestion, row["args"], row["actual"])
                    row.setdefault("hypotheses", []).append(
                        dict(reference=suggestion["reference"], **assumption)
                    )
                except MATH_ERRORS:
                    pass
            if (
                any(not v["match"] for v in row["checks"])
                and not row.get("conflict")
                and not row.get("unverified")
            ):
                repeat[key] = cases[key]
        except FAILURES as err:
            row["unverified"] = str(err)
    if repeat:
        try:
            # Two independent original (unprobed) replicas protect against probe-induced results.
            a, b = run(repeat, False), run(repeat, False)
            for key in repeat:
                r = rows[key]
                if (
                    "actual" in a[key]
                    and "actual" in b[key]
                    and same(r["actual"], a[key]["actual"])
                    and same(r["actual"], b[key]["actual"])
                ):
                    r.update(repeat=b[key]["actual"], confirmed=True)
                else:
                    r["unverified"] = "原版副本重現結果不同"
        except FAILURES as e:
            for key in repeat:
                rows[key]["unverified"] = "replay: " + str(e)[:280]
    return rows


def refine(db, funcs, opts):
    """Use actual path prefixes to target unobserved edges. Never change the path denominator."""
    changed = False
    for key, f in funcs.items():
        if not f["direct"] or f.get("refined", 0) >= 3:
            continue
        missing = [
            strict(row[0])
            for row in db.execute(
                "select trace from path where fn=? and grouping='path' and state='OPEN' limit 16", (key,)
            )
        ]
        if not missing:
            continue
        samples = []
        for (record,) in db.execute(
            "select record from sample where fn=? and record is not null order by rowid limit 512", (key,)
        ):
            row = strict(record)
            if "actual" in row and not row.get("unverified"):
                samples.append(row)
        if not samples:
            continue
        round_no = f.get("refined", 0)
        f["refined"] = round_no + 1
        save_task(db, f, True)
        start = db.total_changes
        for target in missing:

            def common(row):
                trace = [t for t in row["trace"] if t in f["edges"]]
                return next(
                    (i for i, (a, b) in enumerate(zip(trace, target)) if a != b),
                    min(len(trace), len(target)),
                )

            closest = sorted(samples, key=common, reverse=True)[:3]
            for s in closest:
                for i, v in enumerate(s["args"]):
                    changes = []
                    if type(v) == bool:
                        changes = [not v]
                    if type(v) == int and abs(v) < 10**7:
                        step = 1 << (2 * round_no)
                        changes = [v - step, v + step, -v, v * 2]
                    if isinstance(v, str) and len(v) < 10000:
                        changes = [v.strip(), v + " ", v[: len(v) // 2], v.upper()]
                    changes.extend(t["args"][i] for t in samples[:6])
                    for replacement in changes:
                        seed(db, f, [*s["args"][:i], replacement, *s["args"][i + 1 :]])
                        if db.total_changes - start >= opts["examples"]:
                            break
                    if db.total_changes - start >= opts["examples"]:
                        break
                if db.total_changes - start >= opts["examples"]:
                    break
            if db.total_changes - start >= opts["examples"]:
                break
        changed |= db.total_changes > start
    db.commit()
    return changed


def dispatch(ctx, db, remaining):
    root, index, funcs, opts = ctx
    groups = defaultdict(list)
    for k, f in funcs.items():
        groups[f["lang"]].append(k)
    while True:
        active = False
        for lang, ids in groups.items():
            pending = []
            for key in ids:
                pending.extend(
                    db.execute(
                        "select key,args from sample where fn=? and record is null order by rowid limit ?",
                        (key, opts["batch_size"]),
                    ).fetchall()
                )
            if not pending:
                continue
            if remaining == 0:
                return False
            active = True
            # Interleave by function, even when one function has thousands of solver witnesses.
            offsets = defaultdict(int)

            def offset(item):
                key = item[0].split("/")[0]
                offsets[key] += 1
                return offsets[key]

            batch = sorted(pending, key=offset)[: opts["batch_size"]]
            cases = {}
            rows = {}
            for key, args in batch:
                f = funcs[key.split("/")[0]]
                values = strict(args)
                if not f["direct"]:
                    rows[key] = dict(args=values, indirect=True)
                elif lang == "java" and any(
                    t
                    not in (
                        "int",
                        "long",
                        "String",
                        "Integer",
                        "boolean",
                        "Boolean",
                        "double",
                        "Double",
                        "Long",
                    )
                    for _, t in f["p"]
                ):
                    rows[key] = dict(args=values, unverified="Java 參數需要轉接程式")
                else:
                    cases[key] = values
            if cases:
                rows.update(run_batch(ctx, cases, lang))
            db.executemany(
                "update sample set record=? where key=?", [(pack(row), key) for key, row in rows.items()]
            )
            db.commit()
            remaining -= 1
        if not active:
            hits(db, funcs)
            if not refine(db, funcs, opts):
                return True


def results(db, funcs):
    out = {}
    for key, f in funcs.items():
        samples = [
            strict(r)
            for (r,) in db.execute(
                "select record from sample where fn=? and record is not null order by rowid", (key,)
            )
        ]
        samples = [s for s in samples if not s.get("indirect")]
        confirmed = [s for s in samples if s.get("confirmed")]
        conflict = any(s.get("conflict") for s in samples)
        checked_paths = set()
        reached = set()
        for s in samples:
            if s.get("unverified") or s.get("conflict"):
                continue
            for test in s.get("checks", []):
                if test["match"] or s.get("confirmed"):
                    reached.add(test["rule"])
                    checked_paths.add(pack(s.get("path", [])))
        counts = defaultdict(dict)
        for group, state, total in db.execute(
            "select grouping,state,count(*) from path where fn=? group by grouping,state", (key,)
        ):
            counts[group][state] = total
        errors = sorted({s["unverified"] for s in samples if s.get("unverified")})
        if any(s.get("exception") for s in samples):
            errors.append("輸入觸發例外，尚無獨立例外預期")
        proofs = 0
        covered = set()
        missing_basis = []
        basis_hits = 0
        for trace, detail, state in db.execute(
            "select trace,detail,state from path where fn=? and grouping='path'", (key,)
        ):
            if state == "UNREACHABLE":
                continue
            if trace not in checked_paths and state == "HIT":
                missing_basis.append(strict(trace))
            if trace in checked_paths and state == "HIT" and not conflict:
                basis_hits += 1
            proofs += len(strict(detail).get("proofs", []))
            covered.update(strict(trace))
        states = []
        if f["rules"] and missing_basis:
            errors.append(f"{len(missing_basis)} 條已觀測路徑沒有可核對的商業預期")
        if f["effects"] and not any(
            r.get("template") in ("effects", "transfer", "rollback", "idempotent") or "assert" in r
            for r in f["rules"]
        ):
            errors.append("副作用缺少獨立觀測規則")
        if f["rules"] and not conflict and any("actual" in s and not s.get("checks") for s in samples):
            errors.append("部分觀測沒有適用規則")
        if confirmed:
            states.append("CONFIRMED")
        if (
            not f["rules"]
            or conflict
            or missing_basis
            or f.get("contracts")
            and not any(r.get("template") == "length" for r in f["rules"])
        ):
            states.append("QUESTION")
        if (
            not f.get("observed")
            or f["gaps"]
            or errors
            or len(reached) < len(f["rules"])
            or any(group.get("OPEN") for group in counts.values())
            or not counts["path"]
        ):
            states.append("UNVERIFIED")
        mutation = f.get("mutation", {})
        if mutation.get("state") in ("GAP", "NO_TEST"):
            states.append("GAP")
        if mutation.get("state") == "UNVERIFIED":
            if "UNVERIFIED" not in states:
                states.append("UNVERIFIED")
            errors.append(mutation.get("reason", "mutation"))
        out[key] = dict(
            states=states or ["MATCH"],
            samples=samples,
            confirmed=confirmed,
            counts=dict(counts),
            missing_basis=missing_basis,
            basis_hits=basis_hits,
            conflict=conflict,
            rule_hits=sorted(reached),
            proofs=proofs,
            diagnostics=errors,
            feasible_edges=sorted(covered),
        )
    return out
