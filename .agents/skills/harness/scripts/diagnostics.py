"""Read-only, actionable diagnostics for incomplete planning inputs."""
from __future__ import annotations

from collections import Counter

import architecture
import claims
import glossary
import inquiry
import source_units
from development import LAYERS
from reconcile import read_json, scenarios
from workspace import child, validate

LEDGER = "verification/ledger.json#/"
PLAN = "plan.json#/"
INVALID = (ValueError, KeyError, AttributeError, TypeError, OSError, IndexError)


def diagnose(work, item=None):
    """Keep structured output even when a hand-edited draft is incomplete."""
    try:
        data = _inspect(work)
    except INVALID as error:
        issue = dict(code="INPUT", path="plan.json / verification/ledger.json", actual=str(error),
                     expected="可讀取的 v6 輸入", fix="核對欄位型別、缺少的鍵與來源版本，再執行 doctor",
                     owner="agent")
        data = dict(work=work.name, state="BLOCKED", target="plan", can_begin=False,
                    diagnostics=[issue], counts={"INPUT":1}, owners={"agent":1}, next=issue["fix"])
    if item:
        filtered = [d for d in data["diagnostics"] if item in str(d)]
        if not filtered:
            raise ValueError(f"找不到診斷項目 {item}")
        data.update(diagnostics=filtered, matches=len(filtered))
    return data


def _inspect(work):
    plan = read_json(child(work, "plan.json"))
    ledger = read_json(child(work, "verification/ledger.json"))
    items = []
    represented = set()

    def add(code, path, actual, expected, fix, owner="agent"):
        items.append(dict(code=code, path=path, actual=actual, expected=expected, fix=fix, owner=owner))

    try:
        view = inquiry.current(work)
    except INVALID as error:
        view = dict(questions=[], pending=[], gaps=[], candidates=[])
        add("INPUT", LEDGER, str(error), "可讀取的同版需求、詞彙與帳本",
            "核對輸入結構、路徑、來源版本及回答原文，保留已有決議")
    for q in view["questions"]:
        owner = "external" if q["id"].startswith("A-") else "user"
        fix = ("確認現有來源仍缺資料後再請補件，核對回填的檔案及證據" if owner=="external" else
               "先執行 follow-up --write，再按本版題號回覆")
        add("EVIDENCE" if owner=="external" else "DECISION", "FOLLOW-UP.md#"+q["id"],
            q["prompt"], q.get("options", q["impact"]), fix, owner)
    if "language" in view and not view["language"]["reviewed"]:
        add("LANGUAGE", LEDGER+"language/reviewed", False, "完成來源和技術名稱盤點",
            "核對 glossary 與設計欄位，沿用同版核定項目，新增或修訂項目逐項確認")
    for code, key, detail in source_units.issues(plan, ledger):
        path, fix = {
            "CASE_CONFLICT": (LEDGER+"acceptance", "在 args 加入能區分情境的條件，同步更新決議、獨立預期及錯誤版本"),
            "SCOPE_BEHAVIOR": (LEDGER+"decisions", "將行為登為 behavior，連到同一條規則、案例和反例"),
            "ALL_CONTEXT": (PLAN+"source_map", "以 scaffold 對照逐列原文，拆分需求、背景和已核定排除"),
            "UAT_MISSING": (PLAN+"source_map", "按 UAT 編號分列，填入 req、cases，或引用核定排除決議"),
        }[code]
        add(code, path, key, detail, fix)
        represented.add(f"{key} {detail}")

    for i, claim in enumerate(ledger["claims"]):
        if claim.get("risk") not in claims.RISKS:
            add("CLAIM_RISK", f"{LEDGER}claims/{i}/risk", claim.get("risk"), sorted(claims.RISKS),
                f"{claim['id']} 依實際行為選用風險類型，非 standard 要規劃對應產品反例")
    designs = {}
    for key, (prefix, _, title, sections) in LAYERS.items():
        layer = ledger.get("development",{}).get(key, [])
        if not layer:
            add("DESIGN_MISSING", LEDGER+"development/"+key, [], list(sections),
                f"補齊{title} {prefix}- 設計與 bindings，僅在確實不適用時填 na 和依據")
        designs.update({d["id"]:d for d in layer if d.get("mode")!="na"})
    if not plan["checks"]:
        add("CHECKS_MISSING", PLAN+"checks", [], "每庫的具名測試、逐例斷言及關鍵產品反例",
            "用 scaffold 比對 TEST、case_tests、assertions、faults，填寫預定測試，實作後取得收據")
    for n, component in enumerate((plan.get("architecture") or {}).get("components", [])):
        unknown = sorted(set(component.get("designs", []))-designs.keys())
        if unknown:
            add("C3_LINK", f"{PLAN}architecture/components/{n}/designs", unknown, sorted(designs),
                "為缺少的 FE、BE、DB 編號補上適用設計，每個設計只可歸屬一個元件")
    for row in architecture.checks(plan, ledger):
        if row["status"]!="PASS":
            add(row["id"], PLAN+("summary_cases" if row["id"]=="ARCH-CASES" else "architecture"),
                row["detail"], "PASS", "核對角色、容器、元件、關係與同庫任務和測試")

    cases = {c["id"]:(a["id"],c) for a in ledger["acceptance"] for c in scenarios(a)}
    probe_paths = {p["id"]:f"{LEDGER}probes/{i}/" for i,p in enumerate(ledger["probes"])}
    for probe in ledger["probes"]:
        key = probe["id"]
        path = probe_paths[key]
        if "rule" not in probe:
            continue
        name = probe.get("case")
        if name not in cases:
            add("PROBE_CASE", path+"case", name, "已登錄的案例編號", f"{key} 補固定案例並連到同一 RULE 的 CLAIM")
            continue
        ac, case = cases[name]
        target = probe.get("target","")
        if "/" in target and target.split("/",1)[0]!=ac:
            add("PROBE_TARGET", path+"case", name, target, f"{key} 應使用該欄位所屬 AC 的案例，勿跨欄位共用輸入")
        index = probe.get("arg", -1)
        if "args" in case and ("arg" in probe or probe["kind"] in ("space","wide","trim","empty","null")) and (
                type(index) is not int or not -len(case["args"]) <= index < len(case["args"])):
            add("PROBE_ARG", path+"arg", index, f"args 陣列的整數索引，長度 {len(case['args'])}",
                f"{key} 填入參數位置，例如第一個參數為 0，原始值保留於 CASE.args")
        control = probe.get("control")
        if control is not None or ("args" in case and probe["kind"] in ("space","wide","trim","retry","concurrency")):
            if not isinstance(control, str) or control not in cases or cases[control][0]!=ac or control==name:
                add("PROBE_CONTROL", path+"control", control, f"{ac} 內另一個 CASE 編號",
                    f"{key} 建立對照組，只改受測欄位，並引用 CASE 編號")
    candidates = {(c["target"],c["kind"]):c for c in view["candidates"]}
    for p in ledger["probes"]:
        candidates.pop((p.get("target",""),p["kind"]),None)
    missing = Counter(view["gaps"])
    for (target, kind), c in candidates.items():
        message = f"{target} 缺少探索處置「{c['reason']}」"
        if missing[message]:
            missing[message] -= 1
            add("PROBE_MISSING", LEDGER+"probes", dict(kind=kind,target=target),
                dict(input=c["input"], control=c["control"]),
                "只選一種處置，連結規則和案例、有依據的排除或真正待決的問題")
    for gap in missing.elements():
        if gap in represented:
            continue
        key = gap.split(" ", 1)[0]
        if key in probe_paths and "答齊後" not in gap:
            path = probe_paths[key]
            if "控制組" in gap or "對照同一欄位" in gap:
                code, field, expected = "PROBE_CONTROL", "control", "同一驗收內只改受測條件的 CASE 編號"
            elif "探索欄位" in gap:
                code, field, expected = "PROBE_TARGET", "case", "符合 target 的 AC 及 CASE"
            elif "原始輸入" in gap or "必要邊界" in gap:
                code, field, expected = "PROBE_ARG", "arg", "能讀回指定原始值或邊界的 args 整數索引"
            else:
                code, field, expected = "PROBE_CASE", "case", "同一規則及承諾下的固定案例"
            current = next((d for d in items if d["code"]==code and d["path"]==path+field), None)
            if current:
                current.setdefault("details",[]).append(gap)
            else:
                add(code, path+field, gap, expected, f"{key} 核對原始輸入、RULE、CLAIM、CASE 與控制組")
        elif gap.startswith("DEC-") and "關鍵產品反例" in gap:
            add("DECISION_FAULT", PLAN+"checks", gap, "fault → claim + case_tests",
                "在同庫 TEST 規劃能被該案例識破的錯誤版本，核對 fault、test、斷言及 failure")
        elif "答齊後" in gap or "已回覆" in gap or "固定為回歸" in gap:
            add("ANSWER_LINK", LEDGER+"decisions", gap, "決議、規則、案例相符",
                "沿用已答原文，把 probe 及 source_map 的 question 換成核定連結，重驗受影響案例")
        elif "逐句規則" in gap:
            add("SOURCE_RULE", LEDGER+"rules", gap, "有來源的逐項規則", "核對 SRC 引文、offset、CLAIM 及預期")
        else:
            add("SEMANTICS", LEDGER, gap, "通過語意核對", "核對對應編號的來源、規則與案例，修正後再 explore")
    try:
        validate(work,plan,ledger)
    except INVALID as error:
        add("PLAN_INPUT", "plan.json / verification/ledger.json", str(error), "通過計畫結構檢查",
            "先修正上列欄位與契約，再核對三層設計、任務和同庫測試")
    if any("check" in a for a in ledger["acceptance"]):
        absent = [name for name in ("model.py","constraints.py","test_properties.py","mutants.py")
                  if not child(work,"verification/"+name).is_file()]
        if absent:
            add("MODEL_FILES","verification/",absent,"可執行的模型、獨立性質、約束與變異函式",
                "從原話推導預期，依驗收 check 建立對應函式後執行 bootstrap.py")
    state = "BLOCKED" if any(d["owner"]=="agent" for d in items) else "WAITING_DECISION" if items else "CHECKED"
    matrix = source_units.uat_matrix(plan, ledger)
    result = dict(work=work.name, target="plan", can_begin=False, state=state,
                  diagnostics=items, counts=dict(Counter(i["code"] for i in items)),
                  owners=dict(Counter(i["owner"] for i in items)), semantic_gap_count=len(view["gaps"]),
                  uat=dict(Counter(r["state"] for r in matrix)), questions=view["questions"],
                  next="先補可自行處理的缺口，僅將待答項目寫入確認單" if items else
                       "計畫輸入檢查完成，繼續 preflight、基準、模型驗證及審查")
    if "language" in view:
        result["language"] = glossary.summary(view["language"])
    return result


def compact(data):
    """A CLI projection only. Preserve the answer revision, actionable IDs and exit status."""
    small = {k:data[k] for k in ("work","phase","state","target","can_begin","owner","next","reason",
             "file","preserved","revision","answer_revision","sheet_warning","pending","pending_decisions",
             "decision_count","gap_count","blocked","counts","owners","matches","semantic_gap_count","uat","uat_count","source_count")
             if k in data}
    if "language" in data:
        lang = data["language"]
        small["language"] = {k:lang[k] for k in ("state","total","confirmed","pending","reviewed") if k in lang}
    if "questions" in data:
        small["questions"] = [{k:q[k] for k in ("id","prompt","options","recommend","depends") if k in q}
                              for q in data["questions"]]
    if "decisions" in data:
        small["decision_count"] = data.get("decision_count",len(data["decisions"]))
        small["decisions"] = [r if isinstance(r,str) else dict(id=r["id"],text=r["text"][:160])
                              for r in data["decisions"][-8:]]
    if "answers" in data:
        small["answered"] = [a["id"] for a in data["answers"]]
    if "diagnostics" in data:
        seen = {}
        for row in data["diagnostics"]:
            seen.setdefault(row["code"], row)
        small["diagnostics"] = list(seen.values())
    for key in ("architecture","probes"):
        if key in data and "blocked" in data:
            small[key] = [r for r in data[key] if r.get("status", r.get("level")) not in ("PASS","OK")]
    content = data.get("exploration",data)
    for key in ("blockers","problems","follow_up","verification","outside"):
        if key in data:
            small[key] = data[key]
    if "pending" in content:
        small["pending"] = content["pending"]
    gaps = content.get("gaps",content.get("semantic_gaps",[]))
    if gaps or "candidates" in content:
        small["gap_count"] = len(gaps)
        small["gaps"] = [s[:240] for s in gaps[:5]]
        if len(gaps)>5:
            small["more"] = "doctor 可按 --item 取得同類診斷"
    if "fragments" in data:
        small["fragment_count"] = len(data["fragments"])
    if "candidates" in content:
        c = content["candidates"]
        small["candidate_count"] = len(c) if isinstance(c,list) else c
    return small
