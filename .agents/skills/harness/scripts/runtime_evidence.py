"""Bind bounded, reviewed measurements to named tests in the current run."""
import re

from reconcile import equal, read_json, require, text

ENV = "HARNESS_RUNTIME"
FILE = "runtime.json"


def _value(value):
    # Test adapters must reduce product data to counts, predicates or known codes.
    return (type(value) is bool or type(value) is int and abs(value) < 2**53
            or isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_.-]{0,47}", value))


def specification(check):
    if "runtime" not in check:
        return {}
    rows = check["runtime"]
    require(check.get("kind") == "auto" and isinstance(rows, list) and rows,
            "runtime 僅適用於具名自動檢查，請列出必要觀測")
    tests = {t for names in check["case_tests"].values() for t in names}
    result = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"test", "channel", "expected"}
                and text(row["test"]) and row["test"] in tests and _value(row["expected"]),
                "執行期觀測須指定本項具名測試與預期值")
        channel = row["channel"]
        require(text(channel) and channel == channel.strip() and channel.isprintable() and len(channel) <= 80,
                "執行期觀測名稱必須是簡短單行文字")
        key = row["test"], channel
        require(key not in result, f"執行期觀測重複 {key}")
        result[key] = row["expected"]
    return result


def collect(check, directory, info):
    path = directory / FILE
    require(path.is_file() and not path.is_symlink() and path.resolve().parent == directory.resolve()
            and not directory.is_symlink() and path.stat().st_size <= 1024 * 1024,
            "缺少本次 runtime.json，或檔案無效")
    try:
        rows = read_json(path)
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError("本次 runtime.json 無法讀取") from exc
    required = specification(check)
    require(isinstance(rows, list) and len(rows) == len(required), "執行期觀測筆數不符")
    actual = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"test", "channel", "observed"}
                and text(row["test"]) and text(row["channel"]) and _value(row["observed"]),
                "執行期觀測格式或讀值無效")
        key = row["test"], row["channel"]
        require(key in required and key not in actual, "執行期觀測未宣告或重複")
        actual[key] = row["observed"]
    info["runtime"] = []
    for (test, channel), expected in required.items():
        value = actual[test, channel]
        if not equal(value, expected):
            info.update(result="FAILED", reason=f"執行期觀測不符 {test} {channel}")
            if isinstance(value, str):
                value = None  # Never archive an unapproved string.
        info["runtime"].append(dict(test=test, channel=channel, observed=value))


def confirm(check, proof):
    expected = [dict(test=t, channel=c, observed=v) for (t, c), v in specification(check).items()]
    require(equal(proof.get("runtime", []), expected), "執行期觀測收據與計畫不符")


def measurements(check, proof):
    actual = {(r["test"], r["channel"]): r["observed"] for r in proof.get("runtime", [])}
    tests = {}
    for key, expected in specification(check).items():
        test, channel = key
        result = "UNVERIFIED" if key not in actual else ("PASS" if equal(actual[key], expected) else "FAILED")
        tests.setdefault(test, []).append(dict(channel=channel, expected=expected,
                                               observed=actual.get(key), result=result))
    return tests


def case_result(tests, readings):
    if set(tests.values()) != {"Passed"}:
        return "FAILED"
    results = {row["result"] for test in tests for row in readings.get(test, [])}
    return next((r for r in ("FAILED", "UNVERIFIED") if r in results), "PASS")
