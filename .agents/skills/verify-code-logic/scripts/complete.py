"""Standalone full-project coordinator. Legacy runs have separate receipts and inputs."""

from __future__ import annotations

import os
import platform
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from catalog import inspect_tree, local, read, require, save, signature
from contracts import discover, validate
from coverage_report import publish
from executor import IMAGES, run_cases
from flow import FAILURES, parse_files
from ledger import same
from measure import dispatch
from mutants import measure
from paths import SCHEMA, get, hits, meta, pack, round_robin, tasks
from report import inputs
from setup_env import HOME
from symbolic import load_solver

CODES = {"MATCH": 0, "CONFIRMED": 1, "UNVERIFIED": 2, "PAUSED": 2, "QUESTION": 3, "GAP": 3}


def toolchain():
    # Query metadata without starting SDKs, test commands or the product during status.
    versions = {"python": platform.python_version()}
    for name in ("dotnet", "node", "javac", "java"):
        exe = shutil.which(name)
        if exe and Path(exe).is_absolute():
            p = Path(exe).resolve()
            versions[name] = [str(p), p.stat().st_size, p.stat().st_mtime_ns]
        else:
            versions[name] = None
    return versions


def identity(root, index, folder):
    return signature([inputs(root, index, folder), toolchain(), index.get("skipped", {})])


def hash_file(path):
    import hashlib

    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def current(work, subject=None, decisions=None):
    marker = read(local(work, "latest-full.json"))
    target = local(work, "full/" + marker["id"])
    for name, h in marker["files"].items():
        require(hash_file(local(target, name)) == h, f"全案證據已變更 {name}")
    if subject is not None:
        require(
            marker["subject"] == subject and marker["answers"] == signature(decisions),
            "原始碼、規則、工具或決議已變更，請重新 full",
        )
    return target, read(target / "coverage.json")


def view(c, target):
    return dict(
        state=c["state"],
        counts=c["counts"],
        revision=c["revision"],
        metrics=c["metrics"],
        report=str(target / "REPORT.md"),
        coverage=str(target / "coverage.json"),
        pending=c["pending"],
        waiting=c["waiting"],
        questions=c["questions"],
        reused=c["reused"],
        complete=c["complete"],
    ), CODES[c["state"]]


def replay(args, root, index, target, c):
    funcs = read(target / "functions.json")
    saved = read(target / "results.json")
    wanted = [k for k, f in funcs.items() if not args.check or args.check in (k, f["name"])]
    require(wanted and (not args.check or len(wanted) == 1), "請指定唯一函式或識別碼")
    result = {}
    for lang in sorted({funcs[k]["lang"] for k in wanted}):
        orig = {
            k + "/" + str(i): row
            for k in wanted
            if funcs[k]["lang"] == lang
            for i, row in enumerate(saved[k]["samples"])
            if "actual" in row and "unverified" not in row
        }
        if not orig:
            continue
        new = run_cases(
            root, index, funcs, {k: s["args"] for k, s in orig.items()}, lang, args.executor, args.timeout
        )
        for k, s in orig.items():
            result[k] = (
                same(new[k].get("actual"), s["actual"])
                and "actual" in new[k]
                and same(new[k]["trace"], s["trace"])
            )
    require(result and all(result.values()), "無可重放證據，或產品結果／路徑不一致")
    require(index == inspect_tree(root), "重放期間來源異動")
    return dict(state="REPRODUCED", count=len(result), report=str(target / "REPORT.md")), 0


def apply_answers(args, decisions, target):
    answers = read(args.file)
    questions = {q["id"]: q for q in read(target / "questions.json")}
    funcs = {f["question"]: f for f in read(target / "functions.json").values()}
    require(isinstance(answers, dict) and answers and set(answers) <= questions.keys(), "決議編號不符")
    for q, rules in answers.items():
        require(isinstance(rules, list) and rules, "每個問題需提供核定規則陣列")
        decisions[q] = [validate(rule, funcs[q]) for rule in rules]


def fingerprint(index, funcs, f, opts, tools):
    deps = set()
    visited = set()
    queue = [f["id"]]
    while queue:
        key = queue.pop()
        if key in visited:
            continue
        visited.add(key)
        fn = funcs[key]
        deps.add(fn["path"])
        for n in fn["steps"]:
            queue.extend(n.get("targets", []) + n.get("remote", []))
    # If resolution is uncertain, reuse only with a completely unchanged product.
    if any(funcs[k]["gaps"] for k in visited):
        deps.update(index["files"])
    deps.update(
        p
        for p, entry in index["files"].items()
        if entry["role"] != "product" or p.endswith((".sql", ".html"))
    )
    return signature(
        [
            tools,
            opts,
            [(p, index["files"][p]["sha256"]) for p in sorted(deps)],
            [(k, funcs[k]["rules"], funcs[k]["steps"]) for k in sorted(visited)],
        ]
    )


def init_db(root, index, db, opts, decisions, old, tools):
    funcs, gaps = parse_files(index, root)
    info = discover(root, index, funcs, decisions)
    for f in funcs.values():
        f["edges"] = [n["id"] + "." + str(i) for n in f["steps"] for i in n.get("choices", [])]
    gaps.extend([k, str(v)] for k, v in index["skipped"].items() if k != "其他檔案")
    if old:
        db.execute("attach database ? as prior", (str(old / "paths.sqlite3"),))
    cached = 0
    for key, f in funcs.items():
        fp = fingerprint(index, funcs, f, opts, tools)
        if old:
            hit = db.execute(
                "select doc from prior.task where id=? and fingerprint=? and done=1", (key, fp)
            ).fetchone()
            if (
                hit
                and not db.execute(
                    "select 1 from prior.sample where fn=? and (record is null or record like '%\"unverified\":%') limit 1",
                    (key,),
                ).fetchone()
            ):
                db.execute("insert into task values(?,?,?,1)", (key, fp, hit[0]))
                db.execute("insert into path select * from prior.path where fn=?", (key,))
                db.execute("insert into sample select * from prior.sample where fn=?", (key,))
                cached += 1
                continue
        db.execute("insert into task(id,fingerprint,doc) values(?,?,?)", (key, fp, pack(f)))
    meta(db, "gaps", gaps)
    meta(db, "contracts", info)
    meta(db, "options", opts)
    meta(db, "revision", index["revision"])
    meta(db, "reused", cached)
    db.commit()
    if old:
        db.execute("detach database prior")


def full_command(args, root, work, folder, index):
    answer_path = local(work, "decisions.json")
    decisions = read(answer_path) if answer_path.exists() else {}
    subject = identity(root, index, folder)
    pending = local(work, "in-progress.json")
    if args.command in ("coverage", "status") and pending.exists():
        active = read(pending)
        require(
            active["subject"] == subject and active["answers"] == signature(decisions),
            "執行中的工作版本已變更",
        )
        path = local(work, "full/" + active["id"] + "/paths.sqlite3")
        ledger = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            return dict(
                state="IN_PROGRESS",
                complete=False,
                revision=index["revision"],
                pending=ledger.execute("select count(*) from task where done=0").fetchone()[0],
                waiting=ledger.execute("select count(*) from sample where record is null").fetchone()[0],
                database=str(path),
            ), 2
        finally:
            ledger.close()
    if args.command in ("coverage", "status", "replay", "resolve"):
        prior, summary = current(work, subject, decisions)
        if args.command in ("coverage", "status"):
            return view(summary, prior)
        if args.command == "replay":
            return replay(args, root, index, prior, summary)
        require(summary["complete"], "先續跑已暫停的全案")
        apply_answers(args, decisions, prior)
        opts = dict(summary["options"], executor=args.executor, timeout=args.timeout)
        resume = False
    else:
        require(
            0 <= args.loop_bound <= 256
            and 0 <= args.recursion_bound <= 64
            and 1 <= args.batch_size <= 10000,
            "bound or batch size out of range",
        )
        require(args.max_batches is None or args.max_batches >= 1, "max-batches must be positive")
        opts = {
            key: getattr(args, key)
            for key in ("loop_bound", "recursion_bound", "batch_size", "examples", "timeout", "executor")
        }
        prior = None
        resume = args.resume
        if resume:
            if pending.exists():
                active = read(pending)
                require(
                    active["subject"] == subject and active["answers"] == signature(decisions),
                    "中斷後輸入已變更，請重新 full",
                )
                prior = local(work, "full/" + active["id"])
                c = dict(options=active["options"], complete=False)
            else:
                prior, c = current(work, subject, decisions)
            require(opts == c["options"], "續跑請使用相同選項")
            if c["complete"]:
                return view(c, prior)
        elif args.incremental and (work / "latest-full.json").is_file():
            prior, _ = current(work)
    work.mkdir(parents=True, exist_ok=True)
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = local(work, "full/" + token)
    target.mkdir(parents=True)
    save(target / "inventory.json", index)
    budget = getattr(args, "max_batches", None) or -1
    os.environ["HYPOTHESIS_STORAGE_DIRECTORY"] = str(HOME / "hypothesis")
    db = sqlite3.connect(target / "paths.sqlite3")
    try:
        if resume:
            src = sqlite3.connect(prior / "paths.sqlite3")
            try:
                src.backup(db)
            finally:
                src.close()
        else:
            db.executescript(SCHEMA)
            init_db(root, index, db, opts, decisions, prior, identity(root, {"revision": ""}, folder))
        save(pending, dict(id=token, subject=subject, answers=signature(decisions), options=opts))
        save(
            target / "environment.json",
            dict(sdk=toolchain(), images=IMAGES if opts["executor"] == "docker" else {}),
        )
        try:
            z = load_solver()
        except (*FAILURES, RuntimeError, ImportError) as err:
            z = None
            meta(db, "gaps", get(db, "gaps") + [["model", str(err)[:180]]])
        funcs = tasks(db)
        try:
            complete, budget = round_robin(db, funcs, z, opts, budget)
            if complete:
                complete = dispatch((root, index, funcs, opts), db, budget)
                if not complete:
                    hits(db, funcs)
                if complete:
                    measure((root, index, funcs, opts), db)
                    db.commit()
        except KeyboardInterrupt:
            db.rollback()
            complete = False
        require(subject == identity(root, inspect_tree(root), folder), "執行期間來源變更，請重新驗證")
        coverage = publish(db, target, complete, get(db, "reused"))
    finally:
        db.close()
    if args.command == "resolve":
        save(answer_path, decisions)
    save(
        work / "latest-full.json",
        dict(
            id=token,
            subject=subject,
            answers=signature(decisions),
            files={p.name: hash_file(p) for p in target.iterdir() if p.is_file()},
        ),
    )
    if read(pending)["id"] == token:
        pending.unlink()
    return view(coverage, target)
