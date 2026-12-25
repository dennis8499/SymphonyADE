"""Human and machine evidence from one immutable run."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from ledger import same
from catalog import digest, local, overview, read, require, save, signature

LABELS = {"CONFIRMED": "已確認邏輯錯誤", "QUESTION": "待確認行為", "GAP": "測試缺口",
          "UNVERIFIED": "未驗證", "MATCH": "驗證範圍內未見差異"}


def inputs(root, index, folder):
    def manifest(base):
        files = {}
        for p in base.rglob("*"):
            if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
                continue
            require(p.resolve() == p, f"輸入含連結 {p}")
            if p.is_file():
                files[p.relative_to(base).as_posix()] = digest(p.read_bytes())
        return files
    return signature(dict(root=str(root), product=index["revision"], checks=manifest(folder),
                          scripts=manifest(Path(__file__).resolve().parent)))


def counts(rows):
    return dict(Counter(s for row in rows for s in row["states"]))


def case_counts(row):
    values = row["samples"]
    return (sum("actual" in s for s in values), sum(s.get("reproduced", False) for s in values))


def engine_text(key, result):
    if result.get("reason"):
        return result["reason"]
    if key == "mutation":
        effect = "偵測到變異" if result["status"] == "DETECTED" else "漏驗變異"
        return f"{result['test']} {effect}"
    if key == "hypothesis":
        return f"執行 {result['count']} 次，模型差異 {len(result['counterexamples'])} 組"
    if key == "layers":
        return "分層限制相符" if not result["conflicts"] else "限制不同 " + "、".join(result["conflicts"])
    if key == "z3":
        return "、".join(f"{label}（{state}）" for label, state, _ in result["details"])
    return "、".join(f"L{line} {msg}" for line, _, msg in result["details"])


def markdown(report):
    counts = report["counts"]
    lines = ["# 現行程式邏輯診斷", "", f"執行時間 {report['time']}　產品版本 {report['revision'][:16]}",
             "", "　".join(f"**{LABELS[k]} {counts[k]}**" for k in LABELS if k in counts),
             "", f"盤點產品檔 {report['inventory']['product']} 個，測試檔 {report['inventory']['test']} 個。"
             "各狀態按檢查項計算，同一項可能同時有產品差異和測試缺口。", "",
             "| 檢查 | 結論 | 產品觀測 | 穩定重現差異 |", "|---|---|---:|---:|"]
    for row in report["checks"]:
        n, repeated = case_counts(row)
        labels = "、".join(LABELS[s] for s in row["states"])
        lines.append(f"| {row['check']['id']} | {labels} | {n} | {repeated} |")
    lines.extend(["", "重現次數按不同輸入計算。模型反例需另外比對實際產品。", ""])
    for row in report["checks"]:
        check, rule = row["check"], row["rule"]
        lines += [f"## {rule['id']}　{check['id']}", "", rule["text"], ""]
        for note in row["notes"]:
            lines.append("- " + note)
        for key, refs in (("依據", [rule.get("basis")]), ("產品", check["sources"]),
                          ("測試", check["tests"]), ("分層", check.get("layers", []))):
            for ref in refs:
                if ref:
                    lines.append(f"- {key}　{ref['path']} L{ref['line']}　{ref['quote']}")
        lines.append("")
        for key, result in row["engines"].items():
            lines.append(f"- {key}　{engine_text(key, result)}")
        witnesses = [s for s in row["samples"] if "reason" in s]
        if witnesses:
            example = next((s for s in witnesses if s.get("reproduced")), witnesses[0])
            reason = example["reason"]
            result = "再次重現" if example.get("reproduced") else "未穩定重現"
            lines += ["", f"**{reason}**　{result}", "", "~~~json"]
            view = {label: example[key] for key, label in (("args", "原始輸入"), ("expected", "預期"),
                    ("actual", "實測"), ("repeat", "重跑")) if key in example}
            lines.append("{\n" + ",\n".join(f'  "{k}": {json.dumps(v, ensure_ascii=False)}'
                                            for k, v in view.items()) + "\n}")
            lines.extend(["~~~", "", f"同版重放可指定 replay --check {check['id']}。"])
        lines.append("")
    lines += ["## 覆蓋範圍", "", "已引用的檔案僅驗列出的行為。完整盤點及略過統計見 inventory.json。", ""]
    if report["unselected"]:
        lines.extend(["以下產品與測試檔尚未列為驗證來源。", ""])
        lines.extend("- " + path for path in report["unselected"][:100])
        if len(report["unselected"]) > 100:
            lines.append(f"- 其餘 {len(report['unselected']) - 100} 個檔案見 results.json。")
    lines += ["", "　".join(f"{k} {v}" for k, v in report["versions"].items()),
              "", "[完整觀測](results.json) · [反例](counterexamples.json) · [檔案盤點](inventory.json)"]
    return "\n".join(lines) + "\n"


def publish(work, index, subject, rows, versions, options):
    selected = {loc["path"] for row in rows for key in ("sources", "tests", "layers")
                for loc in row["check"].get(key, [])}
    unselected = sorted(p for p, f in index["files"].items() if
                        f["role"] in ("product", "test") and p not in selected)
    time = datetime.now(timezone.utc)
    report = dict(time=time.isoformat(), subject=subject, revision=index["revision"], checks=rows,
                  versions=versions, options=options, counts=counts(rows), inventory=overview(index),
                  unselected=unselected)
    run_id = time.strftime("%Y%m%dT%H%M%S%fZ")
    target = local(work, "runs/" + run_id)
    target.mkdir(parents=True)
    save(target/"inventory.json", index)
    save(target/"results.json", report)
    save(target/"REPORT.md", markdown(report))
    save(target/"counterexamples.json",
         [{"check": row["check"]["id"], **s} for row in rows for s in row["samples"]
          if "reason" in s or "model_error" in s or not same(s.get("model"), s["expected"])])
    save(work/"latest.json", dict(run=run_id, files={p.name: digest(p.read_bytes()) for p in target.iterdir()}))
    return target, report


def previous(work, subject):
    pointer = read(local(work, "latest.json"))
    target = local(work, "runs/" + pointer["run"])
    for name in ("results.json", "inventory.json", "counterexamples.json", "REPORT.md"):
        require(digest(local(target, name).read_bytes()) == pointer["files"][name], f"{name} 已變動，請重新 run")
    report = read(target/"results.json")
    require(report["subject"] == subject, "專案、測試、規則或工具已變更，請重新 run")
    return target, report
