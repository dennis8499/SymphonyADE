"""Version-bound evidence. Incomplete enumeration never produces a final denominator."""

from __future__ import annotations

from collections import Counter

from catalog import save
from contracts import follow_up
from measure import results
from paths import get, pack, tasks
from report import LABELS

METRICS = {
    "functions": "函式",
    "branches": "分支",
    "paths": "函式路徑",
    "flows": "跨函式／跨層流程",
    "rules": "核定規則實測",
    "basis": "已核對商業預期的函式路徑",
    "mutation": "指定測試辨識變異",
}


def summarize(db, complete, reused):
    funcs = tasks(db)
    info = get(db, "contracts")
    evidence = results(db, funcs)
    warnings = get(db, "gaps") + info["gaps"]
    metric = {k: dict(hit=0, total=0) for k in METRICS}

    def count(k, hit, total):
        metric[k]["hit"] += int(hit)
        metric[k]["total"] += total

    counter = Counter()
    catalog = []
    counterexamples = []
    for k, f in funcs.items():
        row = evidence[k]
        states = row["states"]
        counter.update(states)
        hit = set(f.get("observed", []))
        count("functions", "entry" in hit, 1)
        count("rules", len(row["rule_hits"]), len(f["rules"]))
        edges = set(row["feasible_edges"])
        if not c_complete(f, row):
            edges.update(f["edges"])
        count("branches", len(hit.intersection(edges)), len(edges))
        for group in ("path", "flow"):
            obs = row["counts"].get(group, {})
            count(group + "s", obs.get("HIT", 0), obs.get("HIT", 0) + obs.get("OPEN", 0))
            if group == "path":
                count("basis", row["basis_hits"], obs.get("HIT", 0) + obs.get("OPEN", 0))
        mutation = f.get("mutation", {}).get("state")
        if mutation in ("GAP", "DETECTED"):
            count("mutation", mutation == "DETECTED", 1)
        for s in row["confirmed"]:
            counterexamples.append(dict(id=k, name=f["name"], source=f["path"], **s))
        catalog.append(
            dict(
                id=k,
                path=f["path"],
                name=f["name"],
                line=f["line"],
                states=states,
                mutation=f.get("mutation"),
                rule_evidence=f["rules"],
                paths=row["counts"],
                proofs=row["proofs"],
                basis_hits=row["basis_hits"],
                missing_basis=row["missing_basis"],
                gaps=f["gaps"] + row["diagnostics"],
                uncovered=sorted(edges - hit),
                missing_rules=[i for i in range(len(f["rules"])) if i not in row["rule_hits"]],
            )
        )
    pending = db.execute("select count(*) from task where done=0").fetchone()[0]
    waiting = db.execute("select count(*) from sample where record is null").fetchone()[0]
    if not complete or not funcs or warnings:
        counter["UNVERIFIED"] += 1
    state = next(k for k in ("CONFIRMED", "UNVERIFIED", "QUESTION", "GAP", "MATCH") if counter.get(k))
    if not complete:
        state = "PAUSED"
    questions = follow_up(funcs, info, evidence)
    if pending:
        for row in metric.values():
            row["total"] = None
    coverage = dict(
        state=state,
        counts=dict(counter),
        complete=complete,
        metrics=metric,
        unresolved=warnings,
        functions=catalog,
        pending=pending,
        waiting=waiting,
        reused=reused,
        options=get(db, "options"),
        revision=get(db, "revision"),
        scope="bounded",
        questions=len(questions),
    )
    return coverage, evidence, questions, counterexamples


def c_complete(f, row):
    return bool(row["counts"].get("path")) and not f["gaps"]


def markdown(c):
    opt = c["options"]
    lines = [
        "# 全案商業邏輯驗證",
        "",
        f"**{c['state']}**　版本 {c['revision'][:16]}　執行環境 {opt['executor']}",
        f"迴圈界限 {opt['loop_bound']} 次，遞迴界限 {opt['recursion_bound']} 層。"
        "符合僅適用於列明版本、規則、模型域與已觀測案例。",
        "",
        f"待列舉函式 {c['pending']}，待處理輸入 {c['waiting']}，沿用函式 {c['reused']}。",
        "",
        "| 項目 | 已觀測／範圍 |",
        "|---|---|",
    ]
    for k, label in METRICS.items():
        m = c["metrics"][k]
        value = (
            "列舉中"
            if m["total"] is None
            else f"{m['hit']} / {m['total']}"
            if m["total"]
            else "無可計算項目"
        )
        lines.append(f"| {label} | {value} |")
    lines.extend(
        [
            "",
            "分母排除精確約束下不可達的路徑。求解未知、未觀測、無法解析及界限外的情形另列缺口。",
            "商業預期按路徑計數，每條至少有一筆可與核定規則對照的實測結果。規則有衝突的函式不計入分子。",
            "證明數為模型中的路徑與規則配對數。僅實跑過的案例不含完整輸入域的保證。",
            "",
            "## 函式與待補證據",
            "",
        ]
    )
    for row in c["functions"]:
        status = "、".join(LABELS[s] for s in row["states"])
        lines.append(f"- {row['path']} L{row['line']}  {row['name']}　{status}　模型證明 {row['proofs']}")
        lines.extend(f"  - {g}" for g in row["gaps"][:6])
    if c["unresolved"]:
        lines += ["", "## 全案未驗證項目", ""]
        lines.extend(f"- {path}　{why}" for path, why in c["unresolved"][:100])
    return "\n".join(lines) + "\n"


def publish(db, target, complete, reused):
    c, rows, questions, examples = summarize(db, complete, reused)
    save(target / "coverage.json", c)
    save(target / "COVERAGE.md", markdown(c))
    save(target / "functions.json", tasks(db))
    save(target / "contracts.json", get(db, "contracts"))
    save(target / "results.json", rows)
    save(target / "counterexamples.json", examples)
    save(target / "questions.json", questions)
    doc = ["# 商業規則待確認", "", "候選行為需獨立決議。可依編號分批回覆。", ""]
    for q in questions:
        doc += [
            f"## {q['id']}　{q['target']}",
            "",
            "需核對的行為　" + ("、".join(q["templates"]) or "回傳值與副作用"),
            "",
            "請指定適用條件與預期回傳值，或提供核定的驗收算例。",
            "",
        ]
        for s in q["observations"]:
            doc.append("- " + pack(s))
        for p in q["proposals"]:
            doc.append("- " + p["question"])
        for p in q["suggestions"]:
            doc.append("- 候選規則　" + pack(p))
        for p in q["contracts"]:
            doc.append("- 分層上限不同　" + pack(p))
        doc.append("")
    save(target / "QUESTIONS.md", "\n".join(doc))
    report = markdown(c) + "\n## 已確認反例\n\n"
    for item in examples[:40]:
        bad = [r["expected"] for r in item["checks"] if not r["match"]]
        report += f"- {item['source']} {item['name']}　輸入 {pack(item['args'])}，預期 {pack(bad[0] if len(bad) == 1 else bad)}，實測 {pack(item['actual'])}，重跑 {pack(item['repeat'])}。\n"
    report += "\n## 待確認的差異\n\n"
    for q in questions:
        for sample in q["observations"]:
            for h in sample.get("hypotheses", []):
                if not h["match"]:
                    report += f"- {q['target']}　預期待確認。採用 {pack(h['reference'])} 時，輸入 {pack(sample['args'])} 應為 {pack(h['expected'])}，實測 {pack(sample['actual'])}。\n"
        for layer in q["contracts"]:
            report += f"- {q['target']}　欄位限制不一致　{pack(layer)}\n"
    report += "\n[規則確認](QUESTIONS.md) · [完整觀測](results.json) · [全部反例](counterexamples.json) · [覆蓋率](coverage.json)\n"
    save(target / "REPORT.md", report)
    return c
