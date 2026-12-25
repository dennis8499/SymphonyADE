"""Live projections only. A published trace is a versioned snapshot."""
from urllib.parse import quote

import architecture
import code_map
import source_units

from claims import by_case, describe, evidence_links, names
from delivery import archived, final_proofs, journal, last
from handoff import route
from reconcile import require, scenarios
from runtime_evidence import measurements
from report import cell, digest, write
from workspace import child, rows


def feature_map(ledger, plan, proofs, paths):
    """One row per CASE, never join siblings just because they share an AC."""
    claims = by_case(ledger)
    features = {}
    for ac in ledger["acceptance"]:
        for case in scenarios(ac):
            name = case["id"]
            features[name] = dict(**route(ledger, ac, case), ac=ac["id"],
                                  req=sorted({r for c in claims[name] for r in c["req"]}),
                                  claims=[c["id"] for c in claims[name]], evidence=[])
    for check in plan["checks"]:
        key = check["id"]
        proof = proofs.get(key, {})
        tests = {}
        for claim, case, test, _ in evidence_links(check):
            tests.setdefault((case, test), set()).add(claim)
        readings = measurements(check, proof) if check["kind"] == "auto" else {}
        for (case, test), linked in tests.items():
            row = dict(check=key, repo=check["repo"], kind=check["kind"], test=test,
                       claims=sorted(linked), receipt=paths[key] if proof else None,
                       result=proof.get("result", "UNVERIFIED"), observations=[])
            features[case]["evidence"].append(row)
            if check["kind"] == "human":
                if proof:
                    row["artifact"] = dict(file=proof["file"], sha256=proof["sha256"])
                observed = {o["claim"]: o for o in proof.get("observations", []) if o["case"] == case}
                for claim in sorted(linked):
                    value = observed.get(claim, {})
                    row["observations"].append(dict(channel=claim, observed=value.get("observed"),
                                                    result=value.get("result", "UNVERIFIED")))
                continue
            row["outcome"] = proof.get("case_results", {}).get(case, {}).get(test, "UNVERIFIED")
            row["observations"] = readings.get(test, [])
    return features


def matrix(work, status):
    events = journal(work)
    latest = last(events,"plan")
    active = events[events.index(latest):] if latest else []
    report = {k:status[k] for k in ("state","phase","revision","subject","review_subject","reason","blockers",
                                     "missing","failed","no_changes","next") if k in status}
    report.update(work=work.name,changes={},claims={},metrics={},gaps=[],feature_map={})
    gaps = report["gaps"]
    if status["phase"]=="recheck" or not latest:
        gaps.append(status.get("reason","尚未發布計畫，請先驗證規格與承諾對照"))
        return report
    frozen = archived(work,latest["frozen"])
    require(status["revision"] == latest["revision"],"計畫版本已改變")
    plan,ledger = frozen["plan"],frozen["ledger"]
    report.update(architecture=plan.get("architecture"), code_map=status.get("code_map"),
                  guards=frozen.get("guards",{}),lint=status.get("lint"),
                  static_reviewed=status.get("static_reviewed",False),prevention=status.get("prevention"))
    reviewed = status.get("reviewed_changes",{})
    paths = final_proofs(active,status["subject"],rows(plan,"checks")) if status.get("subject") else {}
    proofs = {k:archived(work,v) for k,v in paths.items() if k not in status.get("missing",[])}
    report["feature_map"] = feature_map(ledger, plan, proofs, paths)
    observations = {}
    for rule in report["guards"].get("matches",[]):
        if rule["kind"]=="test":
            check = rule["check"]
            record = proofs.get(check,{}).get("fault_results",{}).get(rule["fault"],{})
            observations[rule["id"]] = dict(receipt=paths.get(check),result=record.get("result","UNVERIFIED"))
        else:
            scan = status.get("lint",{})
            observations[rule["id"]] = dict(result=scan.get("state","UNVERIFIED"),rules=scan.get("rules"))
    report["guards"] = dict(report["guards"],observations=observations)
    for key,change in status.get("change_inventory",{}).items():
        report["changes"][key] = dict(change,review=reviewed.get(key))
        if key not in reviewed:
            gaps.append(f"{key} {change['repo']}/{change['path']} 待逐段審查")
    report.update(language=next(r["language"] for r in frozen["report"]["checks"] if r["engine"] == "semantics"),
                  rules=ledger["rules"],probes=ledger["probes"],decisions=ledger["decisions"],
                  questions=frozen["report"].get("questions",[]))
    rules = describe(ledger,plan)
    for k,c in rules.items():
        c.update(changes=[key for key,v in reviewed.items() if k in v.get("claims",[])],
                 assertions=[],faults=[],sources=[r["id"] for r in plan["source_map"]
                                                if set(c["req"]).intersection(r.get("req",[]))])
        c["basis"] = [r["source"] for r in ledger["requirements"] if r["id"] in c["req"]]
    for check in plan["checks"]:
        tid = check["id"]
        proof = proofs.get(tid,{})
        tests = names(check)
        for index,a in enumerate(check["assertions"]):
            actual = proof.get("assertions",[])
            anchor = actual[index] if index < len(actual) else {}
            for test in a["tests"]:
                for key in a["claims"]:
                    observation = next((o for o in proof.get("observations",[]) if o["claim"]==key and o["case"]==test),{})
                    rules[key]["assertions"].append(dict(check=tid,case=tests.get(test,test),repo=check["repo"],
                        observed=observation.get("observed"),
                        test=test,observe=a["observe"],path=a.get("path",proof.get("file")),line=anchor.get("line"),
                        result=observation.get("result",proof.get("result","UNVERIFIED")),receipt=paths.get(tid) if proof else None))
        for f in check.get("faults",[]):
            hit = proof.get("fault_results",{}).get(f["id"],{})
            rules[f["claim"]]["faults"].append(dict(id=f["id"], test=f["test"], path=f["path"],
                    expected=f["message"], result=hit.get("result","UNVERIFIED"), receipt=paths.get(tid) if proof else None))
        if proof.get("reason"):
            gaps.append(tid+" "+proof["reason"])
    for key,c in rules.items():
        c["verified"] = bool(c["assertions"]) and all(a["result"]=="PASS" for a in c["assertions"])
        if not c["verified"]:
            gaps.append(f"{key} 缺少有效實證，核對 {', '.join(c['checks'])} 與 {', '.join(c['cases'])}")
        for f in c["faults"]:
            if f["result"]!="PASS":
                gaps.append(f"{key} {f['id']} 待確認 {f['test']} 能辨認反例")
        c["implementation_reviewed"] = "reviewed_changes" in status
    faults = [f for c in rules.values() for f in c["faults"]]
    source_ok = (last(active,"plan-review") or {}).get("verdict")=="PASS"
    report["claims"] = rules
    report["uat"] = source_units.uat_matrix(plan, ledger)
    report["metrics"] = dict(
        sources=[len(plan["source_map"]) if source_ok else 0,len(plan["source_map"])],
        implementation=[sum(c["implementation_reviewed"] for c in rules.values()),len(rules)],
        changes=[len(reviewed),len(report["changes"])],
        evidence=[sum(c["verified"] for c in rules.values()),len(rules)],
        faults=[sum(f["result"]=="PASS" for f in faults),len(faults)])
    arch_results = architecture.overview(frozen["report"])
    report["metrics"]["architecture"] = [sum(v == "PASS" and source_ok for v in arch_results.values()),
                                         len(architecture.SECTIONS)]
    if last(active,"begin"):
        counts = [len(report["architecture"][k]) for k in ("components","relationships")]
        total = sum(counts)
        report["metrics"]["code_map"] = [total if report.get("code_map") else 0, total]
        if not report.get("code_map"):
            gaps.append("C4 尚待核對程式符號、直接相依與同版實測")
    view = report["language"]
    runtime = [o for case in report["feature_map"].values() for row in case["evidence"]
               for o in row["observations"]]
    report["metrics"]["runtime"] = [sum(o["result"] == "PASS" for o in runtime), len(runtime)]
    report["metrics"]["language"] = [view["confirmed"], view["total"]]
    report["regressions"]={}
    case_results={a["case"]:[] for c in rules.values() for a in c["assertions"]}
    for c in rules.values():
        for a in c["assertions"]:
            case_results[a["case"]].append(a)
    for d in ledger["decisions"]:
        if d["kind"]!="behavior":
            continue
        proof=case_results.get(d["case"],[])
        report["regressions"][d["id"]]=dict(rule=d["rule"],case=d["case"],tests=proof,
                verified=bool(proof) and all(a["result"]=="PASS" for a in proof))
    values=list(report["regressions"].values())
    report["metrics"]["decisions"]=[sum(d["verified"] for d in values),len(values)]
    if not source_ok:
        gaps.append("原話與承諾尚待計畫審查")
    if "reviewed_changes" not in status:
        gaps.append("尚未完成當前版本的實作審查")
    gaps.extend(status.get("blockers",[]))
    for stage in ("plan-review","implementation-review"):
        event = last(active,stage)
        if event and (stage=="plan-review" or event["subject"]==status.get("review_subject")):
            rec = archived(work,event["proof"])
            report[stage] = dict(mode=rec["mode"],reason=rec.get("reason"),proof=event["proof"],verdict=event["verdict"])
    require(events == journal(work),"讀取對帳時工作已變動")
    return report


def feature_table(features):
    lines = ["", "## 使用者功能地圖", "",
             "| 功能與 CASE | 前提與使用者操作 | 預期結果 | 本版觀測 | 檢查收據 | 需求與承諾 |",
             "|---|---|---|---|---|---|"]
    for case, item in features.items():
        receipts, observations = {}, []
        for row in item["evidence"]:
            key = row["check"]
            label = key + " " + row["result"]
            receipts[key] = f"[{label}]({row['receipt']})" if row["receipt"] else label
            if "artifact" in row:
                receipts[key] += f" [原件]({quote(row['artifact']['file'])})"
            for o in row["observations"]:
                value = o["observed"]
                if o["result"] == "UNVERIFIED":
                    value = "待測"
                elif value is None:
                    value = "未核定的字串"
                expected = f"（預期 {o['expected']}）" if "expected" in o and o["result"] != "PASS" else ""
                observations.append(f"{key} {o['channel']} {value}{expected} {o['result']}")
        outcomes = [r["outcome"] for r in item["evidence"] if r["kind"] == "auto"]
        if outcomes:
            summary = f"具名測試通過 {outcomes.count('Passed')}/{len(outcomes)}"
            if "UNVERIFIED" in outcomes:
                summary += f"（待測 {outcomes.count('UNVERIFIED')}）"
            if not observations:
                summary += "，未指定讀值"
            observations.insert(0, summary)
        fields = [item["feature"] + " · " + case, " → ".join([item["given"], *item["steps"]]),
                  item["then"], "、".join(observations), "、".join(receipts.values()),
                  "、".join([*item["req"], item["ac"], *item["claims"]])]
        lines.append("| " + " | ".join(map(cell, fields)) + " |")
    return lines


def markdown(report):
    lines = [f"# {report['work']}｜雙向一致性報告", "",
             f"**{report['state']}** · {report['phase']}　此份快照只適用於下列版本。即時結果請執行 trace。",
             "",f"計畫版本 {report.get('revision','待發布')}","",f"產品版本 {report.get('subject','待實作')}","",
             "[開發計畫](PLAN.md) · [驗收情境](scenarios.json)", ""]
    for stage,label in (("plan-review","計畫審查"),("implementation-review","實作審查")):
        if stage in report:
            rev = report[stage]
            lines.append(f"- [{label}]({rev['proof']})　{rev['mode']} {rev['verdict']}　{rev.get('reason') or ''}")
    labels = dict(architecture="代表情境與 C1～C3",code_map="C4 元件與直接相依",language="詞彙核定",decisions="決議回歸",sources="原話審查",implementation="實作審查",changes="差異反查",evidence="承諾實證",faults="產品反例",runtime="執行期觀測")
    lines += ["","| 項目 | 完成 | 必要 |","|---|---:|---:|"]
    for name,(done,total) in report["metrics"].items():
        lines.append(f"| {labels[name]} | {done} | {total} |")
    lines += ["","## 待處理事項",""] + (["- "+cell(s) for s in report["gaps"]] or ["無未結項目"])
    if report.get("uat"):
        lines += ["","## UAT 原文對照","", "此表顯示規格涵蓋範圍。產品實證另見逐例紀錄。","",
                  "| 編號 | 原文 | 需求 | 案例或決議 |","|---|---|---|---|"]
        for row in report["uat"]:
            link = "、".join(row.get("cases", [])) or row.get("decision") or row.get("question") or row.get("detail")
            lines.append("| " + " | ".join(map(cell, (row["id"], row.get("source",""),
                         "、".join(row.get("req", [])), link))) + " |")
    if "code_map" in report["metrics"]:
        lines += code_map.markdown(report)
    if report.get("feature_map"):
        lines += feature_table(report["feature_map"])
    if report.get("lint"):
        scan = report["lint"]
        lines += ["","## 靜態檢查","",f"掃描 {scan['scope']} 個檔案，結果 {scan['state']}。"]
        for item in scan["diagnostics"]:
            lines.append(f"- {item['id']}　{cell(item['path'])} L{item['line']}　{cell(item['reason'])}")
        if report.get("static_reviewed") and scan["diagnostics"]:
            lines.append("待查項目已逐項審查，請參考實作審查證據。")
    if report.get("guards",{}).get("matches"):
        lines += ["","## 專案回歸規則",""]
        for rule in report["guards"]["matches"]:
            proof = report["guards"]["observations"][rule["id"]]
            lines.append(f"- {rule['id']} v{rule['version']}　來源 {rule['origin']}　{cell(rule['source'])}"
                         f"　{rule.get('check',rule['kind'])} {rule.get('fault','')}　{proof['result']}")
    if report.get("language"):
        lines += ["", "## 統一領域語言", "", "[工作詞彙表](GLOSSARY.md)", ""]
        for entry in report["language"]["rows"]:
            item = entry["item"]
            links = [k for k,c in report["claims"].items() if item.get("term", item["id"]) in c["terms"]]
            lines.append(f"- {item['id']}　{cell(item['name'])} → {', '.join(links)}")
    lines+=["","## 語意規則與探索",""]
    for r in report.get("rules",[]):
        lines.append(f"- {r['id']} · {r['source']}　{cell(r['quote'])} → {', '.join(r['claims'])}")
    for p in report.get("probes",[]):
        lines.append(f"- {p['id']} · {cell(p['kind'])} → {p.get('case') or p.get('question') or p.get('excluded')}")
    lines+=["","## 決議與回歸案例",""]
    for d in report.get("decisions",[]):
        row=report["regressions"].get(d["id"])
        state=("PASS" if row["verified"] else "待驗證") if row else "範圍或實證"
        lines.append(f"- {d['id']} · {d.get('question','')}　{cell(d['text'])} → {d.get('case','')} {state}")
    for k,c in report["claims"].items():
        lines += ["",f"## {k}　{c['then']}","",f"{c['when']}。禁止 {c['forbidden']}。", "",
                  f"風險 {c['risk']}　驗法 {c['method']}", "",
                  " → ".join([", ".join(c["sources"] or c["basis"]),", ".join(c["req"]),c["ac"],
                              ", ".join(c["development"]),", ".join(c["tasks"])]),
                  "", "對應差異　"+(", ".join(c["changes"]) or "沿用或待審"), "",
                  "| 案例與測試 | 斷言或觀測 | 位置 | 實證 |","|---|---|---|"]
        for a in c["assertions"]:
            link = f"[{a['result']}]({a['receipt']})" if a["receipt"] else a["result"]
            loc = f"{a['repo']}/{a['path'] or '待補'}"+(f" L{a['line']}" if a["line"] else "")
            observation = a["observe"] + (" · 實測 "+a["observed"] if a["observed"] else "")
            lines.append("| "+" | ".join(map(cell,[f"{a['case']} · {a['check']} · {a['test']}",observation,loc,link]))+" |")
        for f in c["faults"]:
            link = f"[{f['result']}]({f['receipt']})" if f["receipt"] else f["result"]
            lines += ["", f"- {f['id']}　{link}　{f['path']} → {f['test']}　預期失敗訊息「{f['expected']}」"]
    lines += ["","## 差異反查","","| 編號與位置 | 類別 | 依據 | 理由及影響 |","|---|---|---|---|"]
    for key,d in report["changes"].items():
        note = d["review"] or {}
        where = f"{key} · {d['repo']}/{d['path']} -{d['old']} +{d['new']}"
        links = sum((note.get(k,[]) for k in ("tasks","claims","designs","cases")),[])
        lines.append("| "+" | ".join(map(cell,[where,note.get("kind","待審"),", ".join(links),
                                               note.get("reason","")+" "+note.get("impact","")]))+" |")
    return "\n".join(lines)+"\n"


def publish(work,report):
    file = child(work,"TRACEABILITY.md")
    body = markdown(report).encode()
    if file.exists():
        raw = file.read_bytes().replace(b"\r\n",b"\n")
        header,_,old = raw.partition(b"\n")
        require(header==f"<!-- harness-v6 {digest(old)} -->".encode(),"TRACEABILITY.md 有手動修改，請先另存")
    write(file,f"<!-- harness-v6 {digest(body)} -->\n".encode()+body)
