"""Run engines independently. A successful process alone is never a receipt."""
from __future__ import annotations

import ast
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import layout
from reconcile import require

WORKER = Path(__file__).with_name("check_model.py").resolve()


def contract_result(fn, messages, *, candidate=True):
    """Match each declared postcondition to one confirmation on the same source line."""
    doc = ast.get_docstring(fn, clean=False) or ""
    posts = [fn.body[0].lineno + offset for offset, line in enumerate(doc.splitlines())
             if re.match(r"\s*:?post(?:\[[^]]*\])?::?", line)]
    lines = [(n, level, msg) for n, level, msg in messages if fn.lineno <= n <= fn.end_lineno]
    has_pre = any(re.match(r"\s*:?pre(?:\[[^]]*\])?::?", line) for line in doc.splitlines())
    if not posts and not has_pre and not lines:
        return None
    detail = [f"{fn.name} L{n} {msg}" for n, _, msg in lines]
    if any(level == "error" for _, level, _ in lines):
        return "FAILED", " / ".join(detail)
    confirmed = sorted(n for n, level, msg in lines
                       if level == "info" and msg == "Confirmed over all paths.")
    # CrossHair inserts an implicit postcondition at the definition for a pre-only function.
    if not posts and candidate:
        detail.append(f"{fn.name} 缺少明確的 post 契約")
        return "UNVERIFIED", " / ".join(detail)
    expected = posts or ([fn.lineno] if has_pre else [])
    if expected and confirmed == expected and len(lines) == len(expected):
        return "PASS", " / ".join(detail)
    detail.append(f"{fn.name} 預期確認行號 {expected}，確認行號 {confirmed}")
    return "UNVERIFIED", " / ".join(detail)


def crosshair_rows(cases, path, proc):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    messages = []
    for line in proc.stdout.splitlines():
        match = re.fullmatch(r"(.+):(\d+): (info|error|warning): (.*)", line)
        if match and Path(match[1]).resolve() == path.resolve():
            messages.append((int(match[2]), match[3], match[4]))
    require(proc.returncode in (0, 1), proc.stderr or proc.stdout or "CrossHair 執行錯誤")
    if proc.returncode == 1:
        require(any(level == "error" for _, level, _ in messages), "CrossHair 錯誤未能定位")
    functions = defaultdict(list)
    for fn in tree.body:
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[fn.name].append(fn)
    candidates = {ac["check"] for ac in cases}
    contracts = {}
    for name, nodes in functions.items():
        if len(nodes) > 1:
            contracts[name] = "UNVERIFIED", f"{name} 有多個頂層定義"
        else:
            result = contract_result(nodes[0], messages, candidate=name in candidates)
            if result:
                contracts[name] = result

    rows = []
    for ac in cases:
        name = ac["check"]
        status, detail = contracts.pop(name, ("UNVERIFIED", f"{name} 缺少頂層函式或 post 契約"))
        baseline = "old_" + name
        if baseline in contracts and baseline not in candidates:
            old_status, old_detail = contracts.pop(baseline)
            status = max(status, old_status, key=("PASS", "UNVERIFIED", "FAILED").index)
            detail += " / " + old_detail
        rows.append(dict(id=ac["id"], engine="crosshair", status=status, detail=detail))
    # Unrelated helpers cannot be assigned to an individual acceptance case.
    for status, detail in contracts.values():
        if status != "PASS":
            rows.append(dict(id="model.py", engine="crosshair", status=status, detail=detail))
    for n, level, msg in messages:
        if level == "error" and not any(fn.lineno <= n <= fn.end_lineno
                                        for group in functions.values() for fn in group):
            rows.append(dict(id="model.py", engine="crosshair", status="FAILED", detail=f"L{n} {msg}"))
    return rows


def run_engine(engine, directory, cases, timeout):
    model = directory / "model.py"
    if engine == "crosshair":
        args = ["-m", "crosshair", "check", "--report_all", "--analysis_kind=PEP316",
                "--per_condition_timeout=3", str(model)]
    else:
        args = [str(WORKER), engine, str(directory)]
    try:
        # Keep executable scratch files outside the workspace and isolate each property run.
        cache = None
        project = layout.project_root(directory.parent)
        if engine == "hypothesis" and project is not None:
            cache = project / layout.CACHE
            require(cache.resolve() == cache, f"快取位置不可經由連結 {cache}")
            cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="verify-req-") as cwd, \
                tempfile.TemporaryDirectory(dir=cache or cwd, prefix="hypothesis-") as storage:
            # -B alone still permits loading a stale timestamp-based .pyc.
            python = [sys.executable, "-I", "-B", "-X", "utf8", "-X", f"pycache_prefix={cwd}"]
            proc = subprocess.run(python + args, cwd=cwd, encoding="utf-8", errors="replace",
                                  capture_output=True, timeout=timeout,
                                  env=dict(os.environ, HYPOTHESIS_STORAGE_DIRECTORY=storage))
        if engine == "crosshair":
            return crosshair_rows(cases, model, proc)
        require(proc.returncode == 0, proc.stderr.strip() or f"程序結束碼 {proc.returncode}")
        reports = json.loads(proc.stdout)
        require([r["id"] for r in reports] == [ac["id"] for ac in cases]
                and all(r["engine"] == engine and r["status"] in ("PASS", "FAILED", "UNVERIFIED")
                        and r["detail"] for r in reports), "缺少有效檢查紀錄")
        return reports
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, subprocess.TimeoutExpired) as error:
        reason = f"{type(error).__name__} {error}"
        return [dict(id=ac["id"], engine=engine, status="UNVERIFIED", detail=reason) for ac in cases]
