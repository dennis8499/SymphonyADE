"""Create an editable case and render a self-contained, source-backed plan."""
from pathlib import Path
import shutil
import handoff
import architecture
import glossary
import layout
import guards

from report import cell, encode, write
from reconcile import require, read_json, required_checks
from verify import valid_mutations
from workspace import SKILL, child, hash_object


def member_example(work):
    """Keep the synthetic product inside this work, away from any real application."""
    from intake import collect
    assets = SKILL / "assets" / "member"
    root = work.parents[2]
    plan = read_json(assets / "plan.json")
    request = collect(root, plan["request"], [])
    initialize(work, "會員資料維護", "feature", request=request, sample=True)
    shutil.copytree(assets / "sample", work / "sample", ignore=shutil.ignore_patterns("__pycache__"))
    plan["repos"][0]["path"] = (work / "sample").relative_to(root).as_posix()
    save_plan(work,plan)
    for name in ("model.py", "constraints.py", "test_properties.py", "mutants.py", "ledger.json", "language-base.json"):
        shutil.copyfile(assets / name, work / "verification" / name)
    write(work / "context.md", (
        "本機範例沿 sample/profile.html 的 displayName 追至 sample/member.py 的 update_profile，"
        "最後寫入 sample/schema.sql 的 members.display_name。現有表單、處理器與 CHECK 上限均為 50。"
        "基準測試使用記憶體 SQLite。\n").encode())


def retry_example(work):
    from intake import collect
    assets = SKILL / "assets" / "retry"
    plan = read_json(assets/"plan.json")
    initialize(work, "交易重送", "feature", sample=True, request=collect(work.parents[2],plan["request"],[]))
    save_plan(work,plan)
    for name in ("model.py","test_properties.py","constraints.py","mutants.py","ledger.json","language-base.json"):
        shutil.copyfile(assets/name,work/"verification"/name)
    write(work/"context.md","兩筆入庫的候選模型以選項 A 試算。尚待確認 Q-01。\n".encode())


def save_plan(work, plan):
    plan.update(guard_version=1,guard_base=hash_object(read_json(work/guards.BASE)))
    write(work / "plan.json",encode(plan))


def initialize(work, title, kind, example=False, request=None, sample=False):
    require(not work.exists(), "工作已存在，請使用 status 續接")
    frozen = guards.seed(work, example or sample)
    base = glossary.seed(work) if not example else None
    layout.ensure_project(work.parents[2])
    work.mkdir(parents=True)
    v = work / "verification"
    v.mkdir()
    write(work / guards.BASE, encode(frozen))
    assets = SKILL / "assets"
    if example:
        for name in ("model-template.py", "constraints.py", "test_properties.py", "mutants.py", "ledger.json", "language-base.json"):
            shutil.copyfile(assets / name, v / name.replace("-template", ""))
        save_plan(work,read_json(assets / "example-plan.json"))
        import intake
        write(work/"request.json", encode(intake.collect(work.parents[2], read_json(work/"plan.json")["request"], [])))
        context = ("這是獨立練習。來源為需求帳內的示例決議 D1，沒有既有倉儲程式。\n"
                   "假設以整件為單位，只有 A 與 B 兩倉，轉入倉無上限。重送與並發留待後續討論。")
    else:
        import intake
        request = request or intake.collect(work.parents[2], title, [])
        write(work / "request.json", encode(request))
        data = dict(version=6, kind=kind, title=title, goal="", current="", scope="", design="", limits="",
                    language=glossary.initial(work, base),
                    sources=["request.json", *["../../../"+r["path"] for r in request.get("references", [])]],
                    decisions=[], questions=[], rules=[], probes=[], requirements=[], acceptance=[], claims=[],
                    development=dict(frontend=[], backend=[], database=[]))
        plan = dict(version=6, request=request["request"], source_map=[], audience="", outcome="", non_goals="", interfaces="",
                    risks="", rollback="", repos=[dict(id="app", path=".", mode="change", impact="", baseline={})],
                    summary_cases=[], architecture=dict(system=dict(name="",responsibility=""),actors=[],
                                                       containers=[],components=[],relationships=[]),
                    tasks=[], checks=[])
        write(v / "ledger.json", encode(data))
        save_plan(work,plan)
        context = ""
    write(work / "context.md", (context + "\n").encode())


def readiness(ledger, report):
    """Only a missing, explicitly post-build observation may be postponed."""
    pending, blockers = [], [q["id"]+" "+q["prompt"] for q in report.get("questions",[])]
    if not valid_mutations(report["checks"], ledger):
        blockers.append("變異測試觀測不一致")
    expected = required_checks(ledger)
    seen = set()
    for r in report["checks"]:
        k = r["id"], r["engine"]
        if k not in expected or k in seen:
            blockers.append(f"額外或重複的結果 {k}")
        seen.add(k)
        if r["status"] == "PASS" and r.get("detail"):
            continue
        if r["engine"] == "manual" and r["status"] == "UNVERIFIED" and r["detail"].startswith("尚待實證"):
            if any(ac["id"] == r["id"] and ac.get("after_implementation") is True
                   for ac in ledger["acceptance"]):
                pending.append(r["id"])
                continue
        blockers.append(f"{r['id']} {r['engine']} {r['detail']}")
    blockers.extend(f"缺少結果 {k}" for k in sorted(expected - seen))
    if report["status"] != "VERIFIED" and not (report["status"] == "UNVERIFIED" and pending):
        blockers.append(report["status"])
    return pending, blockers


def render(work, plan, ledger, report, revision, verdict, review_link=None, *, data=None, baselines=None, scope=None):
    pending, blockers = readiness(ledger, report)
    state = "正式計畫" if verdict == "PASS" and not blockers else "草稿"
    lines = [f"# {ledger['title']}｜開發計畫", "",
             f"**{state}**　工作代號 {work.name}　類型 {ledger['kind']}　計畫審查 {verdict}",
             "", f"內容版本 `{revision}`", "",
             "## 1. 目標及成功條件", "", ledger["goal"], "",
             f"- 使用者　{plan['audience']}", f"- 成功條件　{plan['outcome']}",
             "", "## 2. 需求與範圍", "", plan["request"], "",
             f"- 納入　{ledger['scope']}", f"- 排除　{plan['non_goals']}",
             "", "### 現況與影響", "", ledger["current"], "",
             (work / "context.md").read_text("utf-8-sig").strip(), ""]
    if data is not None:
        lines += architecture.render(plan, ledger, data, report)
    lines += ["## 7. 介面與資料契約", "", ledger["design"], "", plan["interfaces"], "",
              "### 現況依據與影響範圍", ""]
    lines += [f"- 原始依據　[{s}](<{s}>)" for s in ledger["sources"]]
    for repo in plan["repos"]:
        mode = "修改及驗證" if repo["mode"] == "change" else "只驗證"
        lines.append(f"- {repo['id']}（{repo['path']}，{mode}）　{repo['impact']}")
    if scope:
        lines += ["", "### 重新規劃影響", "", f"原始開工版本 {scope['original']}　前次開工版本 {scope['previous']}"]
        for key, info in scope["impact"].items():
            lines += [f"- {key} 新增範圍　{', '.join(info['added_paths']) or '無'}",
                      f"- 已在原範圍修改　{', '.join(info['approved']) or '無'}",
                      f"- 本版納入的既有差異　{', '.join(info['expanded']) or '無'}",
                      f"- 舊快照排除的建置產物共 {len(info['artifacts'])} 件",
                      f"- 影響項目　{', '.join(info['tasks'] + info['ac'] + info['checks']) or '無'}"]
    lines += ["", "### 規則與不變條件", ""]
    lines += [f"- **{r['id']}**　{r['text']}（{r['source']}）　{', '.join(r.get('terms', []))}" for r in ledger["requirements"]]
    appendix = ["", "## 12. 雙向對帳與規格證據", "", "| 需求 | 驗收 | 角色 | 開發任務 | 產品檢查 | 規格證據 |",
              "|---|---|---|---|---|---|"]
    for ac in ledger["acceptance"]:
        name = ac["id"]
        links = [", ".join(r["id"] for r in plan[key] if name in r["ac"]) for key in ("tasks", "checks")]
        checks = "待實作後實測" if name in pending else " / ".join(
            r["engine"] + " " + r["status"] for r in report["checks"] if r["id"] == name)
        row = [", ".join(ac["req"]), name, ac.get("role", "實證"), *links, checks]
        appendix.append("| " + " | ".join(map(cell, row)) + " |")
    if data is not None:
        request = read_json(child(work, "request.json")) if plan["version"] == 6 else None
        appendix.extend(handoff.claim_table(data["claims"]))
        appendix.extend(handoff.tables(plan, data, baselines, request))
        if request:
            lines += ["", "### 三層開發文件", "",
                      "[前端](FRONTEND.md) · [後端](BACKEND.md) · [資料表](DB-TABLES.md) · [需求快照](request.json)", ""]
            for row in report["checks"]:
                if row["engine"] == "contract":
                    lines.append(f"- {row['id']}　{row['status']}　{row['detail']}")
    lines += ["", "## 8. 開發順序與交付", ""]
    for t in plan["tasks"]:
        lines += [f"### {t['id']}　{t['action']}", "",
                  f"- 修改　{t['repo']}　{', '.join(t['paths'])}",
                  f"- 前置任務　{', '.join(t['depends']) or '無'}",
                  f"- 交付　{t['deliverable']}（{', '.join(t['ac'])}）", ""]
    appendix += ["### 模型驗證與限制", "",
              f"規格工具回報 **{report['status']}**。產品驗收另依實際版本判定。", "",
              ledger["limits"], ""]
    appendix.extend(f"- {r['id']} · {r['engine']} · {r['status']}　{r['detail']}" for r in report["checks"])
    appendix += ["", "[完整紀錄](verification/results.json) · [反例](verification/counterexamples.json)"
              " · [需求與驗收帳](verification/ledger.json)", "", "重跑規格驗證時，在專案根目錄執行下列指令。",
              "", "~~~sh", report["rerun_command"], "~~~", "",
              ""]
    lines += ["## 9. 產品驗收", ""]
    for ac in ledger["acceptance"]:
        lines += [f"### {ac['id']}　{ac['then']}", "",
                  f"- 前提　{ac['given']}", f"- 操作　{ac['when']}", f"- 獨立依據　{ac['basis']}"]
        if ac.get("baseline"):
            lines.append(f"- 基準　{ac['baseline']}　{ac.get('before', '')}")
        if "manual" in ac:
            lines.append(f"- 實測原因與方法　{ac['manual']}")
        for ex in ac.get("examples", []):
            before = f"原值 {ex['before']!r}，" if "before" in ex else ""
            lines.append(f"- {ex['args']!r} → {before}預期 {ex['expect']!r}")
        lines.append("")
    for c in plan["checks"]:
        typ = "自動" if c["kind"] == "auto" else "人工"
        lines += [f"**{c['id']}**　{c['repo']} · {typ} · {', '.join(c['ac'])}", "",
                  f"- 操作　{c['method']}", f"- 通過門檻　{c['threshold']}", f"- 留證　{c['evidence']}"]
        if c["kind"] == "auto":
            lines.append(f"- 執行參數　{c['argv']!r}")
            for case, names in c.get("case_tests", {}).items():
                lines.append(f"- {case}　{', '.join(names)}")
        lines.append("")
    lines += ["## 10. 風險與復原", "", plan["risks"], "", plan["rollback"],
              "", "## 11. 決策及未決事項", ""]
    lines += [f"- {s['id']}　{s['text']}　{s.get('case','')}" for s in ledger["decisions"]] or ["沒有額外決議。"]
    lines += [f"- 待實測　{n}" for n in pending] + [f"- 阻擋　{n}" for n in blockers]
    lines += appendix + ["### 計畫審查與交接", "", f"本版審查　{verdict}"]
    if review_link:
        review = read_json(child(work, review_link))
        lines += ["", f"[{review['by']} 的審查紀錄]({review_link})　{review['mode']}　{review['summary']}"]
        if data is not None:
            if review["mode"] == "self":
                lines.append(f"- 自審原因　{review['reason']}")
            lines += [f"- 從原話推導　{review['derivation']}", f"- 反例查核　{review['challenges']}",
                      f"- 審查限制　{review['limits']}"]
    lines += ["", "取得實作指示後，按任務順序開發，保留測試及差異，逐項驗證同一候選版本。"
              "所有必要檢查及實作審查通過後才能驗收。", "",
              "[統一領域語言](GLOSSARY.md) · [上下文](context.md) · [計畫資料](plan.json) · [工作紀錄](progress.jsonl)"]
    return ("\n".join(lines) + "\n").encode()
