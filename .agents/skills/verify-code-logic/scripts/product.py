"""Reviewed local commands in disposable trees. A copy is not a system sandbox."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from catalog import digest, encode, local, require, strict
from ledger import balance, same, text

ERRORS = (KeyError, IndexError, TypeError, AttributeError, OSError, ValueError, subprocess.SubprocessError)


def invoke(argv, root, timeout, payload=None):
    cmd = [sys.executable if a == "{python}" else a for a in argv]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "WINDIR", "TEMP", "TMP", "TMPDIR",
        "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "LANG", "LC_ALL", "DOTNET_ROOT",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "PROGRAMW6432"}}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", DOTNET_NOLOGO="1",
               DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")
    return subprocess.run(cmd, input=encode(payload) if payload is not None else "",
                          capture_output=True, cwd=root, env=env, timeout=timeout, encoding="utf-8")


@contextmanager
def replica(root, index, folder, adapter, timeout, change=None):
    with tempfile.TemporaryDirectory(prefix="logic-replay-") as tmp:
        copy = Path(tmp).resolve()
        frozen = {}
        for name, entry in index["files"].items():
            raw = local(root, name).read_bytes()
            require(digest(raw) == entry["sha256"], f"來源已變更 {name}")
            dest = local(copy, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if change and change["path"] == name:
                old = change["before"].encode()
                require(raw.count(old) == 1, "變異目標需唯一")
                raw = raw.replace(old, change["after"].encode(), 1)
            dest.write_bytes(raw)
            frozen[dest] = digest(raw)
        support = folder / "support"
        if support.is_dir():
            for src in support.rglob("*"):
                if "__pycache__" in src.parts or not src.is_file() or src.suffix == ".pyc":
                    continue
                name = src.relative_to(support).as_posix()
                dest = local(copy, name)
                require(not dest.exists() and src.resolve() == src, f"補測介面與原檔衝突 {name}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(src.read_bytes())
                frozen[dest] = digest(dest.read_bytes())
        if adapter.get("build"):
            result = invoke(adapter["build"], copy, timeout)
            require(result.returncode == 0, f"建置失敗（退出碼 {result.returncode}）")
        yield copy
        require(all(p.is_file() and p.resolve() == p and digest(p.read_bytes()) == h
                    for p, h in frozen.items()), "執行期間副本內原始檔改變")


def call_adapter(adapter, name, samples, copy, timeout):
    requests = [dict(id=n, args=row["args"]) for n, row in enumerate(samples)]
    result = invoke(adapter["argv"], copy, timeout, dict(check=name, cases=requests))
    require(result.returncode == 0, f"產品介面失敗（退出碼 {result.returncode}）")
    actual = strict(result.stdout)
    require(isinstance(actual, list) and len(actual) == len(requests), "產品結果數量不符")
    for n, item in enumerate(actual):
        require(isinstance(item, dict) and same(item.get("id"), n) and "actual" in item,
                "產品結果缺漏、順序或編號錯誤")
    return [item["actual"] for item in actual]


def difference(rule, sample, actual):
    if rule["kind"] == "transfer":
        try:
            balance(sample["args"][0], actual)
        except ERRORS as error:
            return f"移轉核算失敗 {error}"
    if not same(actual, sample["expected"]):
        return "實測值與預期不同"
    return ""


def observe(root, index, folder, adapter, check, samples, timeout, change=None):
    with replica(root, index, folder, adapter, timeout, change) as copy:
        return call_adapter(adapter, check["id"], samples, copy, timeout)


def product_results(root, index, folder, adapter, check, rule, samples, timeout):
    require(adapter and samples, "缺少可執行的產品介面或有效算例")
    actual = observe(root, index, folder, adapter, check, samples, timeout)
    deviations = []
    for row, observed in zip(samples, actual):
        row["actual"] = observed
        reason = difference(rule, row, observed)
        if reason:
            row["reason"] = reason
            deviations.append(row)
    if deviations:
        rerun = observe(root, index, folder, adapter, check, deviations, timeout)
        for row, second in zip(deviations, rerun):
            row["repeat"] = second
            row["reproduced"] = same(row["actual"], second)
    return deviations


def test_result(folder, mutation, timeout):
    result = invoke(mutation["argv"], folder, timeout)
    outcome = strict(result.stdout)
    require(outcome["name"] == mutation["test"], "未取得指定測試的結果")
    if result.returncode == 0 and outcome["outcome"] == "Passed":
        return "passed"
    require(result.returncode == 1 and outcome["outcome"] == "Failed" and
            outcome["failure_kind"] == "assertion" and text(outcome["message"]) and
            mutation["message"] and mutation["message"] in outcome["message"],
            "指定測試未因預期的斷言而失敗")
    return "detected"


def mutation_result(root, index, folder, adapter, check, samples, timeout):
    fault = check["mutation"]
    with replica(root, index, folder, adapter, timeout) as baseline:
        require(test_result(baseline, fault, timeout) == "passed", "原始版本指定測試未通過")
    with replica(root, index, folder, adapter, timeout, fault) as changed:
        values = call_adapter(adapter, check["id"], samples, changed, timeout)
        distinguish = [s for s, actual in zip(samples, values)
                       if same(s["actual"], s["expected"]) and not same(s["actual"], actual)]
        require(distinguish, "無案例辨認此次變異，無法判斷測試有效性")
        outcome = test_result(changed, fault, timeout)
    return dict(status="DETECTED" if outcome == "detected" else "GAP",
                test=fault["test"], witness=distinguish[0]["args"])
