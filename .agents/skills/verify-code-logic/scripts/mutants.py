"""Challenge real test suites in separate copies, never infer detection from a build failure."""

from __future__ import annotations

import re
import tempfile
from collections import defaultdict
from pathlib import Path

from catalog import digest, local, require, save, strict
from executor import JAVA_TRACE, driver_java, invoke, run_cases, stage
from flow import FAILURES, part
from frontends import EXT, native
from ledger import same
from paths import save_task

TEST_PY = """
import sys,json,unittest
sys.path.insert(0,".")
suite=unittest.TestSuite()
for name in json.load(open("vlc_tests.json",encoding="utf8")):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromName(name))
r=unittest.TestResult()
suite.run(r)
print(json.dumps(dict(ran=r.testsRun,errors=len(r.errors),skipped=len(r.skipped),
    failures=[t.id() for t,e in r.failures if "AssertionError" in e],failed=len(r.failures))))
"""
FLIP = {
    ">=": ">",
    "<=": "<",
    ">": ">=",
    "<": "<=",
    "==": "!=",
    "!=": "==",
    "===": "!==",
    "!==": "===",
    "+": "-",
    "-": "+",
}


def change(f, src):
    for n in f["steps"]:
        span = n.get("test") or n.get("value")
        if not span:
            continue
        value = part(src, span)
        for m in re.finditer(r"===|!==|<=|>=|==|!=|>|<|(?<=\w)\s*[+-](?=\s*\w)", value):
            if any(x in value[: m.start()] for x in ("'", '"')):
                continue
            old = m[0].strip()
            b = span[0] + m.end()
            return (f["path"], b - len(old), b, FLIP[old])
    return None


def suite(ctx, lang, tests, edit=None):
    root, index, funcs, opts = ctx
    with tempfile.TemporaryDirectory(prefix="vlc-tests-") as tmp:
        folder = Path(tmp).resolve()
        stage(folder, root, index, funcs, {}, lang, False, edit)
        if lang == "py":
            save(folder / "vlc_tests.py", TEST_PY)
            save(folder / "vlc_tests.json", [p[:-3].replace("/", ".") for p in tests])
            for p, src in tests.items():
                save(local(folder, p), src)
        elif lang == "js":
            for i, src in enumerate(native(lang, tests, emit=True).values()):
                p = list(tests)[i]
                text = re.sub(
                    r"""require\((['"])(\.[^'"]+)\.(?:ts|mts|cts|mjs|cjs|tsx|jsx)\1\)""",
                    r"require(\1\2.js\1)",
                    src,
                )
                save(local(folder, Path(p).with_suffix(".js").as_posix()), text)
        elif lang in ("cs", "java"):
            cases = []
            for path, data in native(lang, tests).items():
                save(local(folder, path), tests[path])
                for n in data["nodes"]:
                    if n["k"] != "fn" or not n["direct"] or n["p"] or not re.match("(?i)test", n["name"]):
                        continue
                    name = n["owner"] + "." + n["name"]
                    if lang == "cs":
                        cases.append([n["owner"], n["name"], name, [], []])
                    else:
                        ns = re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", tests[path])
                        n["package"] = ns[1] if ns else ""
                        cases.append(driver_java(n, name, []))
            if not cases:
                return "UNVERIFIED", []
            if lang == "cs":
                save(folder / "vlc_cases.json", cases)
            else:
                save(
                    folder / "vlctrace/VLogic.java",
                    "package vlctrace;\n" + JAVA_TRACE.replace("/*CASES*/", "\n".join(cases)),
                )
                files = [p.relative_to(folder).as_posix() for p in folder.rglob("*.java")]
                require(all(not any(c in path for c in '"\r\n') for path in files), "Java 檔名無效")
                save(folder / "vlc_sources", "\n".join('"./' + path + '"' for path in files))
        else:
            return "UNVERIFIED", []
        code, out, err = invoke(lang, folder, opts["executor"], opts["timeout"], test=True)
        if lang in ("cs", "java") and not code:
            observed = [strict(line[7:]) for line in out.splitlines() if line.startswith("__VLC__")]
            if len(observed) == len(cases):
                if all("actual" in r for _, _, r in observed):
                    return "PASS", []
                failures = [
                    name
                    for name, _, r in observed
                    if r.get("error")
                    in ("AssertionError", "AssertionException", "AssertFailedException", "XunitException")
                ]
                if failures:
                    return "FAIL", failures
        if lang == "py" and code == 0:
            r = strict(out.strip().splitlines()[-1])
            if r["ran"] > r["skipped"] and not r["errors"] and not r["failed"]:
                return "PASS", []
            if not r["errors"] and r["failures"]:
                return "FAIL", r["failures"]
        if lang == "js":
            if code == 0 and re.search(r"(?m)^# pass [1-9]", out):
                return "PASS", []
            if code == 1 and "ERR_ASSERTION" in out:
                return "FAIL", re.findall(r"(?m)^not ok \d+ - (.*)$", out)
        return "UNVERIFIED", []


def measure(ctx, db):
    root, index, funcs, opts = ctx
    tests = defaultdict(dict)
    for path, info in index["files"].items():
        if info["role"] != "test":
            continue
        raw = local(root, path).read_bytes()
        require(digest(raw) == info["sha256"], "測試已變動")
        tests[EXT.get(Path(path).suffix.lower())][path] = raw.decode("utf-8-sig")
    baseline = {}
    for key, f in funcs.items():
        lang = f["lang"]
        if "mutation" in f:
            continue
        relevant = [
            p for p, src in tests[lang].items() if re.search(r"\b" + re.escape(f["name"]) + r"\b", src)
        ]
        f["test_sources"] = relevant
        edit = change(f, local(root, f["path"]).read_text("utf-8-sig"))
        if not relevant or not edit:
            f["mutation"] = dict(state="NO_TEST" if not relevant else "NO_OPERATOR")
            save_task(db, f, True)
            continue
        f["mutation"] = dict(state="UNVERIFIED", edit=edit)
        try:
            require(f["rules"], "缺少獨立預期，無法判斷變異是否有效")
            if lang not in baseline:
                baseline[lang] = suite(ctx, lang, tests[lang])[0]
            require(baseline[lang] == "PASS", "沒有可用的綠燈原生測試")
            samples = {
                k: strict(row)
                for k, row in db.execute(
                    "select key,record from sample where fn=? and record is not null", (key,)
                )
            }
            candidates = {
                k: v["args"]
                for k, v in samples.items()
                if "actual" in v
                and not v.get("unverified")
                and any(check["match"] for check in v.get("checks", []))
            }
            require(candidates, "無可核對的正確基準")
            mutant = run_cases(
                root, index, funcs, candidates, lang, opts["executor"], opts["timeout"], False, edit
            )
            witness = next(
                (
                    k
                    for k, v in mutant.items()
                    if "actual" in v and not same(v["actual"], samples[k]["actual"])
                ),
                None,
            )
            require(witness, "未觀測到有效變異")
            result, failures = suite(ctx, lang, tests[lang], edit)
            require(result == "PASS" or bool(failures), "非指定斷言失敗")
            f["mutation"].update(
                state="GAP" if result == "PASS" else "DETECTED", witness=witness, tests=failures
            )
        except FAILURES as e:
            f["mutation"]["reason"] = str(e)[:160]
        save_task(db, f, True)
        db.commit()
