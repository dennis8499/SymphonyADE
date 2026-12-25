"""Inventory, test and replay business behavior without changing the target project."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from catalog import inspect_tree, inventory_md, overview, require, save, signature
from engines import analyze, model_inputs
from ledger import reconcile, same
from product import ERRORS, mutation_result, product_results
from report import inputs, previous, publish
from setup_env import FLAGS, HOME, prepare


def diagnose(root, index, folder, rule, check, adapters, env, args):
    states, notes = [], []
    if not rule.get("basis"):
        states.append("QUESTION")
        notes.append("缺少獨立依據。請確認此規則是否適用於現行版本。")
    if not check["tests"] or check.get("gap"):
        states.append("GAP")
        notes.append(check.get("gap") or "尚未找到對應的既有測試。")
    elif any(ref["line"] not in index["files"][ref["path"]]["assertions"] for ref in check["tests"]):
        states.append("UNVERIFIED")
        notes.append("部分測試引用未辨識到斷言，請核對測試輔助函式及斷言行號。")
    if env.get("python"):
        with model_inputs(root, index, folder, check) as source:
            engines, samples = analyze(env["python"], source, rule, check, args.timeout, args.examples)
    else:
        engines = {n: dict(status="UNVERIFIED", reason=env["error"]) for n in ("z3", "crosshair", "hypothesis")}
        samples = []
    if any(v["status"] == "UNVERIFIED" for v in engines.values()):
        states.append("UNVERIFIED")
    model_difference = any(v["status"] == "DIFFERENCE" for v in engines.values())
    adapter = adapters.get(check.get("adapter"))
    try:
        deviations = product_results(root, index, folder, adapter, check, rule, samples, args.timeout)
        if any(v["reproduced"] for v in deviations):
            states.append("CONFIRMED" if rule.get("basis") else "QUESTION")
        if any(not v["reproduced"] for v in deviations):
            states.append("UNVERIFIED")
            notes.append("相同輸入在新副本得到不同結果。")
        if "mutation" in check:
            mutation = mutation_result(root, index, folder, adapter, check, samples, args.timeout)
            engines["mutation"] = mutation
            if mutation["status"] == "GAP":
                states.append("GAP")
                notes.append("產品變異已改變輸出，指定測試仍通過。")
    except ERRORS as error:
        states.append("UNVERIFIED")
        notes.append(f"產品或測試缺證 {type(error).__name__} {error}")
    if model_difference and "CONFIRMED" not in states:
        notes.append("模型或分層契約有差異，請核對模型範圍與原始輸入。")
        # A model disagreement with a known rule is a technical gap until reproduced.
        if rule.get("basis"):
            states.append("UNVERIFIED")
    return dict(check=check, rule=rule, states=sorted(set(states)) or ["MATCH"], notes=notes,
                samples=samples, engines=engines)


def replay(root, index, folder, report, adapters, args):
    results = {}
    for row in report["checks"]:
        check = row["check"]
        key = check["id"]
        if args.check and args.check != key:
            continue
        samples = [s.copy() for s in row["samples"] if "actual" in s and
                   ("reason" in s or s["origin"] == "fixed" or "model_error" in s
                    or not same(s.get("model"), s["expected"]))]
        original = [s["actual"] for s in samples]
        try:
            deviations = product_results(root, index, folder, adapters.get(check.get("adapter")),
                                         check, row["rule"], samples, args.timeout)
            stable = same(original, [s["actual"] for s in samples]) and all(s["reproduced"] for s in deviations)
            results[key] = dict(status="REPRODUCED" if stable else "UNVERIFIED", count=len(samples),
                                differences=len(deviations), states=row["states"])
        except ERRORS as error:
            results[key] = dict(status="UNVERIFIED", reason=str(error))
    require(results, "找不到指定檢查")
    return results


def environment():
    try:
        python = prepare()
        script = ("import json,platform,importlib.metadata as m; print(json.dumps(dict("
                  "python=platform.python_version(), **{n:m.version(n) for n in "
                  "('hypothesis','z3-solver','crosshair-tool')})))")
        versions = subprocess.check_output([python, *FLAGS, "-c", script], timeout=20)
        return dict(python=python, versions=json.loads(versions))
    except (*ERRORS, RuntimeError) as error:
        return dict(error=str(error)[:800])


def execute(args):
    root = args.root.resolve(strict=True)
    work = (args.work or HOME / "projects" / signature(str(root))[:20]).absolute()
    folder = (args.checks or work / "checks").absolute()
    require(work.resolve() == work and folder.resolve() == folder, "工作目錄不可經由連結")
    require(not work.is_relative_to(root) and not folder.is_relative_to(root)
            and not work.is_relative_to(folder), "請將工作與檢查輸入放在產品目錄外，分開保存")
    index = inspect_tree(root)
    view = dict(work=str(work), checks=str(folder), revision=index["revision"], inventory=overview(index))
    if args.command == "scan":
        work.mkdir(parents=True, exist_ok=True)
        save(work/"inventory.json", index)
        save(work/"INVENTORY.md", inventory_md(index))
        if args.checks is None and not (folder/"ledger.json").exists():
            save(folder/"ledger.json", dict(version=1, rules=[], checks=[], adapters={}))
        return dict(state="SCANNED", **view), 0
    if args.command in ("full", "coverage", "resolve") or (
            args.command in ("status", "replay") and (getattr(args,"full",False) or
              (args.checks is None and (work/"latest-full.json").exists() and not (work/"latest.json").exists()))):
        from complete import full_command
        return full_command(args, root, work, folder, index)
    subject = inputs(root, index, folder)
    if args.command == "status":
        target, report = previous(work, subject)
    else:
        rules, checks, adapters = reconcile(root, index, folder)
        if args.command == "replay":
            target, report = previous(work, subject)
            results = replay(root, index, folder, report, adapters, args)
            require(subject == inputs(root, inspect_tree(root), folder), "重放期間輸入變更")
            good = all(v["status"] == "REPRODUCED" for v in results.values())
            return dict(state="REPRODUCED" if good else "UNVERIFIED", results=results,
                        report=str(target/"REPORT.md")), 0 if good else 2
        env = environment()
        rows = [diagnose(root, index, folder, rules[check["rule"]], check, adapters, env, args)
                for check in checks.values()]
        require(subject == inputs(root, inspect_tree(root), folder), "執行期間輸入變更，請重跑")
        target, report = publish(work, index, subject, rows, env.get("versions", {}),
                                 {"examples": args.examples, "timeout": args.timeout})
    counts = report["counts"]
    state = next(key for key in ("CONFIRMED", "UNVERIFIED", "QUESTION", "GAP", "MATCH") if key in counts)
    code = {"CONFIRMED": 1, "UNVERIFIED": 2, "QUESTION": 3, "GAP": 3, "MATCH": 0}[state]
    return dict(state=state, counts=counts, report=str(target/"REPORT.md"), **view), code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("scan", "盤點程式與測試"), ("run", "依雙帳實測"),
                            ("replay", "重放同版案例"), ("status", "唯讀核對報告版本"),
                            ("full", "有界全案驗證"), ("coverage", "唯讀查詢全案覆蓋"),
                            ("resolve", "核定商業規則並重驗")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--root", type=Path, default=Path.cwd(), help="受測專案")
        p.add_argument("--work", type=Path, help="專案外的診斷工作目錄")
        p.add_argument("--checks", type=Path, help="輸入目錄，預設為工作目錄下的 checks")
        if name in ("status","replay"):
            p.add_argument("--full", action="store_true", help="指定全案驗證的結果")
        if name in ("run", "replay", "full","resolve"):
            p.add_argument("--timeout", type=int, default=90, help="每個引擎及命令的秒數上限")
        if name == "run":
            p.add_argument("--examples", type=int, default=100)
        if name == "replay":
            p.add_argument("--check", help="只重放指定檢查")
        if name in ("full","resolve","replay"):
            p.add_argument("--executor",choices=("docker","local"),default="docker")
        if name=="resolve":
            p.add_argument("--file",type=Path,required=True)
        if name=="full":
            mode=p.add_mutually_exclusive_group()
            mode.add_argument("--resume",action="store_true")
            mode.add_argument("--incremental",action="store_true")
            p.add_argument("--loop-bound",type=int,default=3)
            p.add_argument("--recursion-bound",type=int,default=3)
            p.add_argument("--batch-size",type=int,default=128)
            p.add_argument("--max-batches",type=int)
            p.add_argument("--examples",type=int,default=100)
    args = parser.parse_args()
    try:
        require(1 <= getattr(args, "timeout", 1) <= 3600 and 1 <= getattr(args, "examples", 1) <= 10000,
                "timeout 或 examples 超出範圍")
        data, code = execute(args)
    except (*ERRORS, RuntimeError, sqlite3.Error, SyntaxError, RecursionError) as error:
        data, code = dict(state="UNVERIFIED", reason=f"{type(error).__name__} {error}"), 2
    sys.stdout.buffer.write((json.dumps(data, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
