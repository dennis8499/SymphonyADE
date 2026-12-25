"""Collect engine evidence separately. Solver results never count as product results."""
from __future__ import annotations

import ast
from contextlib import contextmanager
import copy
import os
from pathlib import Path
import re
import subprocess
import tempfile

from catalog import digest, local, strict, encode, require, signature
from ledger import DOMAINS
from setup_env import FLAGS

WORKER = Path(__file__).resolve().with_name("probe.py")


@contextmanager
def model_inputs(root, index, folder, check):
    """Make one explicitly reviewed, standalone pure module reachable by both Python engines."""
    if "python_source" not in check:
        yield folder
        return
    name = check["python_source"]
    code = local(root, name).read_bytes()
    require(digest(code) == index["files"][name]["sha256"], "Python 來源已改變")
    with tempfile.TemporaryDirectory(prefix="logic-source-") as tmp:
        copied = Path(tmp).resolve()
        for module in folder.glob("*.py"):
            (copied/module.name).write_bytes(module.read_bytes())
        (copied/"subject.py").write_bytes(code)
        yield copied


def crosshair_target(path, name):
    tree = ast.parse(path.read_text("utf-8-sig"))
    defs = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    require(len(defs) == 1, f"{name} 需要唯一頂層函式")
    fn = defs[0]
    doc = ast.get_docstring(fn, clean=False) or ""
    posts = [fn.body[0].lineno+i for i, line in enumerate(doc.splitlines())
             if re.match(r"\s*:?post(?:\[[^]]*\])?::?", line)]
    require(posts, f"{name} 缺少 post 契約")
    return fn, posts


def crosshair_result(proc, path, fn, posts):
    rows, seeds = [], []
    for line in proc.stdout.splitlines():
        match = re.fullmatch(r"(.+):(\d+): (info|error|warning): (.*)", line)
        if not match or Path(match[1]).resolve() != path or not fn.lineno <= int(match[2]) <= fn.end_lineno:
            continue
        level, msg = match[3], match[4]
        rows.append([int(match[2]), level, msg])
        # The CLI's textual witness can only be replayed for literal positional args.
        marker = "when calling " + fn.name + "("
        if level == "error" and marker in msg:
            suffix = msg.split(marker, 1)[1].split(" (which returns", 1)[0]
            try:
                call = ast.parse("f(" + suffix, mode="eval").body
                if isinstance(call, ast.Call) and not call.keywords:
                    args = [ast.literal_eval(arg) for arg in call.args]
                    if all(type(x) in (str, int, bool, type(None)) for x in args):
                        seeds.append(args)
            except (ValueError, SyntaxError):
                pass
    confirmed = sorted(n for n, level, msg in rows if level == "info" and msg == "Confirmed over all paths.")
    if any("ModuleNotFoundError:" in msg or "ImportError:" in msg for _, _, msg in rows):
        status = "UNVERIFIED"
        seeds = []
    elif proc.returncode == 0 and confirmed == posts and len(rows) == len(posts):
        status = "PASS"
    elif proc.returncode == 1 and any(level == "error" for _, level, _ in rows):
        status = "DIFFERENCE"
    else:
        status = "UNVERIFIED"
    return dict(status=status, details=rows, seeds=seeds, required=posts,
                reason=(proc.stderr[-500:] or "契約未完整確認") if status == "UNVERIFIED" else "")


def execute(python, folder, engine, request, timeout):
    try:
        with tempfile.TemporaryDirectory(prefix="logic-model-") as cwd:
            args = [python, *FLAGS, "-X", f"pycache_prefix={cwd}"]
            if engine == "crosshair":
                path = folder / "model.py"
                fn, posts = crosshair_target(path, request["name"])
                # Keep reviewed helpers reachable during symbolic calls after CrossHair loads the file.
                entry = ("import runpy,sys; sys.path.append(sys.argv.pop(1)); "
                         "runpy.run_module('crosshair',run_name='__main__',alter_sys=True)")
                args.extend(["-c", entry, str(folder), "check", "--report_all", "--analysis_kind=PEP316",
                             "--per_condition_timeout=3", f"{path}:{fn.lineno}"])
            else:
                args.extend([WORKER, folder])
            result = subprocess.run(args, input=encode(dict(request, engine=engine)), cwd=cwd,
                                    env=dict(os.environ, HYPOTHESIS_STORAGE_DIRECTORY=cwd),
                                    encoding="utf-8", capture_output=True, errors="replace", timeout=timeout)
            if engine == "crosshair":
                return crosshair_result(result, path, fn, posts)
            require(result.returncode == 0, result.stderr[-500:] or "引擎未正常結束")
            data = strict(result.stdout)
            require(data["status"] in ("UNVERIFIED", "DIFFERENCE", "PASS"), "引擎回報無效")
            return data
    except (ValueError, KeyError, TypeError, OSError, SyntaxError, subprocess.SubprocessError) as error:
        return dict(status="UNVERIFIED", reason=f"{engine} {type(error).__name__} {error}"[:800])


def layer_differences(layers):
    conflicts = []
    for key in sorted(DOMAINS.intersection(layers[0])):
        values = [layer[key] for layer in layers]
        if key == "enum":
            values = [sorted(signature(item) for item in v) for v in values]
        if len({signature(v) for v in values}) > 1:
            conflicts.append(key)
    return dict(status="DIFFERENCE" if conflicts else "PASS", conflicts=conflicts)


def analyze(python, folder, rule, check, timeout, examples):
    request = dict(name=check["id"])
    results, seeds = {}, []
    for engine in ("z3", "crosshair"):
        row = execute(python, folder, engine, request, timeout)
        results[engine] = row
        # Projected inputs belong to the model only. Preserve raw inputs for the product.
        if engine == "crosshair" and (folder / "model.py").is_file():
            src = (folder / "model.py").read_text("utf-8-sig")
            if re.search(r"\bencode_" + check["id"] + r"\b", src):
                continue
        seeds.extend([engine, args] for args in row.get("seeds", []))
    seeds.extend(["probe", args] for args in check.get("probes", []))
    if check.get("layers"):
        results["layers"] = layer_differences(check["layers"])
    if "length_arg" in check and "max_length" in check["layers"][0]:
        limits = sorted({layer["max_length"] for layer in check["layers"]})
        for length in sorted({n+d for n in limits for d in (0, 1)}):
            args = copy.deepcopy(check["cases"][0]["args"])
            args[check["length_arg"]] = "A" * length
            seeds.append(["layers", args])
    request.update(cases=check["cases"], seeds=seeds, examples=examples, kind=rule["kind"])
    output = execute(python, folder, "hypothesis", request, timeout)
    results["hypothesis"] = output
    return results, output.pop("samples", [])
