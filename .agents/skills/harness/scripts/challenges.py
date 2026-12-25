"""Bind test assertions to a candidate and exercise reviewed changes in disposable trees."""
from __future__ import annotations

from pathlib import Path, PureWindowsPath
import tempfile

from layout import SPECS
from changes import sensitive
from delivery import run_product
from reconcile import require
from report import digest, file_hash
from workspace import child, hash_object, rows


def anchors(check, root):
    result = []
    for a in check["assertions"]:
        path = child(root,a["path"])
        require(path.is_file(),f"缺少 {a['claims']} 的測試檔 {a['path']}")
        raw = path.read_bytes()
        source = raw.decode("utf-8-sig").replace("\r\n","\n")
        count = source.count(a["quote"])
        require(count == 1,f"{a['claims']} {a['path']} 找到 {count} 處斷言，請指定唯一引文")
        line = source[:source.index(a["quote"])].count("\n")+1
        result.append(dict(path=a["path"],line=line,sha256=digest(raw),quote_hash=digest(a["quote"].encode()),
                           tests=a["tests"],claims=a["claims"]))
    return result


def _attempt(work,plan,roots,after,check,fault):
    with tempfile.TemporaryDirectory(prefix="harness-product-") as folder:
        base = Path(folder).resolve()
        repos = rows(plan,"repos")
        copied = {}
        for repo,files in after.items():
            output = child(base,repos[repo]["path"],dot=True)
            output.mkdir(parents=True,exist_ok=True)
            for name,sha in files.items():
                src = child(roots[repo],name)
                raw = src.read_bytes()
                require(digest(raw)==sha, f"{name} 反例執行前輸入改變")
                if sensitive(name,raw):
                    continue
                dest = child(output,name)
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(raw)
                copied[dest] = sha
        # BDD tests may read the reviewed, typed scenario file outside the product directory.
        scenarios = child(base, f"{SPECS}/{work.name}/scenarios.json")
        scenarios.parent.mkdir(parents=True,exist_ok=True)
        scenarios.write_bytes(child(work,"scenarios.json").read_bytes())
        copied[scenarios] = file_hash(scenarios)
        root = child(base,repos[check["repo"]]["path"],dot=True)
        if fault:
            file = child(root,fault["path"])
            require(file in copied,f"{fault['id']} 缺少可隔離的產品檔")
            raw = file.read_bytes()
            nl = "\r\n" if b"\r\n" in raw else "\n"
            old,new = [fault[k].replace("\r\n","\n").replace("\n",nl).encode() for k in ("old","new")]
            require(raw.count(old)==1 and old != new,f"{fault['id']} 必須精確命中一處產品程式")
            file.write_bytes(raw.replace(old,new,1))
            copied[file] = file_hash(file)
        info = run_product(check,root,fault=fault)
        require(all(p.is_file() and file_hash(p)==h for p,h in copied.items()),"反例測試期間受測檔案有變動")
        return info


def measure(work, plan, roots, after, check, info):
    if info["result"] != "PASS":
        return
    try:
        info["assertions"] = anchors(check,roots[check["repo"]])
        info["fault_results"] = {}
        if not check.get("faults"):
            return
        for arg in check["argv"][1:]:
            path = arg.split("=", 1)[-1]
            require(not Path(path).is_absolute() and not PureWindowsPath(path).is_absolute(),
                    "反例參數請使用副本內的相對路徑")
        control = _attempt(work,plan,roots,after,check,None)
        require(control["result"]=="PASS" and control["case_results"]==info["case_results"]
                and control["count"] == info["count"],"隔離環境的正確版本未通過相同測試")
        info["control_sha256"] = control["report_sha256"]
        for f in check["faults"]:
            run = _attempt(work,plan,roots,after,check,f)
            detected = run.get("detected") is True and run["count"] == info["count"]
            info["fault_results"][f["id"]] = dict(claim=f["claim"],test=f["test"],fault=hash_object(f),
                result="PASS" if detected else "FAILED", report_sha256=run.get("report_sha256"),
                output_sha256=run.get("output_sha256"),exit=run.get("exit"))
        missed = [k for k,v in info["fault_results"].items() if v["result"] != "PASS"]
        if missed:
            info.update(result="FAILED",reason=f"指定斷言未辨認產品反例 {missed}")
    except (ValueError,OSError,KeyError,TypeError) as exc:
        info.update(result="UNVERIFIED",reason=str(exc))


def confirm(check, proof, root):
    require(proof.get("assertions") == anchors(check,root),"斷言或測試檔案與本版不符")
    results = proof.get("fault_results",{})
    require(set(results) == {f["id"] for f in check.get("faults",[])}, "反例證據不完整")
    for f in check.get("faults",[]):
        record = results[f["id"]]
        require(record["result"]=="PASS" and record["claim"]==f["claim"] and record["test"]==f["test"]
                and record["exit"]==1 and record["fault"]==hash_object(f) and record["report_sha256"]
                and record["output_sha256"] and proof.get("control_sha256"),f"{f['id']} 反例證據不符")
