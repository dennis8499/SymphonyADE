"""Render the checked v6 ledger. No independent prose copies of field definitions."""
from development import LAYERS, MODES
from handoff import literal
from report import cell


def table(columns, records):
    yield "| " + " | ".join(columns) + " |"
    yield "|" + "---|" * len(columns)
    for row in records:
        yield "| " + " | ".join(cell(v) for v in row) + " |"
    yield ""


def domain(field):
    constraints = []
    for key, label in (("min_length","最短"), ("max_length","最長"), ("min","最小"),
                       ("max","最大"), ("enum","選項")):
        if key in field:
            constraints.append(f"{label} {literal(field[key])}")
    return "、".join(constraints) or "無額外限制"


def field_table(item, db):
    header = ["欄位", "邏輯型別", "必填", "限制"]
    if db:
        header += ["實體型別", "允許 NULL", "預設值"]
    records = []
    for f in item["fields"]:
        row = [f["name"], f["type"], "是" if f["required"] else "否", domain(f)]
        if db:
            row += [f["storage"], "是" if f["nullable"] else "否", f["default"]]
        records.append(row)
    if records:
        yield from table(header, records)


def document(key, plan, ledger, report, data, verdict, proof):
    _, _, label, sections = LAYERS[key]
    status = "正式版" if verdict == "PASS" else "草稿"
    lines = [f"# {ledger['title']}｜{label}開發文件", "",
             f"**{status}**　計畫審查 {verdict}　規格驗證 {report['status']}", "",
             f"內容版本 `{data['revision']}`", "",
             "[統一領域語言](GLOSSARY.md) · [開發計畫](PLAN.md) · [需求快照](request.json) · [情境](scenarios.json) · "
             "[驗證結果](verification/results.json) · [反例](verification/counterexamples.json)", ""]
    if proof:
        lines.extend([f"[本版審查紀錄]({proof})", ""])
    acs = {ac["id"]: ac for ac in ledger["acceptance"]}
    for item in ledger["development"][key]:
        name = item["id"]
        check = next(r for r in report["checks"] if r["engine"] == "contract" and r["id"] == name)
        lines.extend([f"## {name}　{item['name']}（{MODES[item['mode']]}）", "", item["reason"], "",
                      f"契約核對 **{check['status']}**　{check['detail']}", ""])
        if item.get("technical"):
            lines.extend(["技術名稱　" + "、".join(item["technical"]), ""])
        if item["mode"] == "na":
            continue
        lines += [f"- 位置　{item['repo']} / {item['path']} · {item['symbol']}"]
        if "source_sha256" in check:
            lines.append(f"- 現況 SHA-256　{check['source_sha256']}")
        def refs(key):
            b = item["bindings"][key]
            return "背景 · " + b["context"] if isinstance(b, dict) else ", ".join(b)
        from claims import bound
        from handoff import claim_table
        ids = bound(item)
        lines += ["", *table(["項目", "設計與操作", "依據"], ((label, item[k], refs(k)) for k, label in sections.items())),
                  *claim_table({k:c for k,c in data["claims"].items() if k in ids}),
                  *field_table(item, key == "database")]
        mapping = []
        for aid in item["ac"]:
            for rule in acs[aid].get("contracts", []):
                if name not in rule["targets"]:
                    continue
                path = " ↔ ".join(f"{k}.{v}" for k, v in rule["targets"].items())
                transforms = "、".join(f"{k} {v['reason']} {literal(rule['enum'])} ↔ {literal(v['enum'])}"
                                      for k, v in rule.get("conversions", {}).items())
                mapping.append([aid, rule["term"] + " " + rule["name"], rule["basis"], path, transforms or "原值"])
        if mapping:
            lines += ["### 欄位對照", "", *table(["驗收", "語意", "依據", "各層位置", "轉換"], mapping)]
        lines += ["### 驗收與回歸", ""]
        cases = []
        for case in data["scenarios"]:
            if name not in case["development"]:
                continue
            expected = case["then"]
            if case["pending"]:
                expected += "（待實作後實測）"
            if "args" in case:
                expected += f"　{literal(case['args'])} → {literal(case['expect'])}"
            local = [data["claims"][k] for k in case["claims"] if k in ids]
            cases.append([", ".join([*sorted({r for c in local for r in c["req"]}), case["ac"], case["id"],
                                     *(c["id"] for c in local)]),
                          case["given"]+"，"+case["when"], expected,
                          ", ".join(sorted({t for c in local for t in c["tasks"]})), ", ".join(sorted({t for c in local for t in c["checks"] if t in case["checks"]})), ", ".join(case["detects"]) or "—"])
        lines += list(table(["需求與案例", "前提及操作", "預期結果", "任務", "檢查", "辨認偏差"], cases))
        for test in plan["checks"]:
            if test["repo"] == item["repo"] and any(ids.intersection(a["claims"]) for a in test["assertions"]):
                lines += [f"- {test['id']}　{test['method']}。{test['threshold']}"]
        lines.append("")
    lines += ["## 驗證範圍", "", ledger["limits"], "",
              "本版以需求與固定的現況證據為依據。產品行為仍須在實作後依 CASE 實測。", ""]
    return "\n".join(lines).encode()


def artifacts(plan, ledger, report, data, verdict, proof):
    return {info[1]: document(key, plan, ledger, report, data, verdict, proof)
            for key, info in LAYERS.items()}
