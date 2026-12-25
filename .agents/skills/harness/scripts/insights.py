"""Read-only projections of validated workflow state and advisory recovery information."""
from __future__ import annotations

import re
import subprocess

import replan
import glossary
import reviewing
import traceability
import code_map
from delivery import archived, final_proofs, review_proofs, journal, last, open_findings, start_authorization
from reconcile import read_json, require
from report import file_hash
from verify import current_hash
from workspace import child, hash_object, rows, snapshot


ERRORS = (ValueError, OSError, AttributeError, TypeError, KeyError, RuntimeError, re.error,
          subprocess.SubprocessError)
NEXT = {
    "discovery": "核對未決問題與已回填決議",
    "context-engineering": "補齊上下文及基準",
    "specification": "核對驗證環境、需求帳與反例後重驗",
    "architecture": "補齊代表情境與 C1～C3 的設計、關係及介面後重驗",
    "planning": "先執行 preflight，再以 plan 發布草稿",
    "implementation": "核對授權範圍和未修改任務",
    "verification": "補齊本版 final 產品測試與人工實證",
    "implementation-review": "以 review-template 核對本版產品、測試及審查缺陷",
    "acceptance": "核對同版證據後執行 accept",
    "retrospective": "補齊 retrospective.md 並執行 retro",
    "recheck": "先用 status --explain 核對失效原因，保留原始證據",
}


def next_step(status):
    if status.get("owner") == "external":
        return "確認工作區沒有可用的資料後，列出缺少的外部證據及影響，繼續其他可完成的工作"
    if status.get("owner") == "user":
        return "以 follow-up --write 交付當版待答清單，已回覆項目不重問"
    if status.get("owner") == "agent":
        if status["phase"] == "discovery":
            return "依來源整理需求與驗收，使用 scaffold 建立草案"
        if status["phase"] == "specification":
            return "執行 doctor，補齊決議、案例及設計，重驗後繼續至計畫審查"
    if status["phase"] == "plan-review":
        if status["can_begin"]:
            return "核對本版 revision 後執行 begin"
        if status["state"] == "READY":
            return "交付計畫，等待明確實作指示"
        return "使用 review-template 審查本版，處理阻擋缺陷後再送審"
    if status["state"] == "COMPLETE":
        return "交付同版驗收與回顧紀錄"
    return NEXT[status["phase"]]


def review_template(work, status):
    stage = status["phase"]
    require(stage in ("plan-review", "implementation-review"), "尚未進入可審查階段")
    implementation = stage == "implementation-review"
    events = journal(work)
    latest = last(events, "plan")
    frozen = archived(work, latest["frozen"])
    require(status["revision"] == latest["revision"] == hash_object(frozen), "計畫版本已變更")
    current = events[events.index(latest):]
    checks = rows(frozen["plan"], "checks")
    proofs = review_proofs(current, status.get("subject"), checks) if implementation else {}
    subject = status["review_subject"] if implementation else status["revision"]
    import tracing
    report = tracing.matrix(work,status)
    return dict(work=work.name, phase=stage, state="DRAFT", subject=subject, claims=report["claims"],
                feature_map=report["feature_map"], architecture=frozen["plan"]["architecture"],
                summary_cases=frozen["plan"]["summary_cases"],
                **({"code_map": code_map.template(frozen["plan"], frozen["ledger"], status["lint"])}
                   if implementation else {}),
                changes=status.get("change_inventory", {}), guards=report.get("guards",{}),
                static_review=status.get("lint",{}).get("diagnostics",[]),
                checklist=traceability.checklist(frozen["plan"], frozen["ledger"], implementation, proofs),
                open_findings=open_findings(work, events, stage))


def _summary(state, current):
    phase = state["phase"]
    if state["state"] in ("BLOCKED", "FAILED", "FAIL"):
        return "BLOCKED", "流程受阻，請先處理列出的問題"
    if phase == "plan-review" and state["state"] == "READY":
        return "PLAN READY", ("計畫審查通過，已登錄實作指示，尚未開工" if state["can_begin"]
                              else "計畫審查通過，等待明確實作指示")
    if phase == "retrospective":
        if state["state"] == "COMPLETE":
            return "COMPLETE", "同版產品驗收及回顧完成"
        return "ACCEPTED", "同版產品驗收通過，待回顧"
    if phase in ("implementation-review", "acceptance"):
        return "IMPLEMENTED", "本版必要檢查通過，待實作審查" if phase == "implementation-review" else "實作審查通過，待驗收"
    if phase == "verification" and not last(current, "check"):
        return "IMPLEMENTED", "已觀測到任務範圍內的修改，等待驗證"
    if state["state"] == "UNVERIFIED":
        return "UNVERIFIED", "尚有必要驗證或任務未完成"
    return "DRAFT", "計畫仍在準備或審查中"


def _checks(work, status, current, plan):
    from runtime_evidence import measurements, case_result
    valid = status.get("subject")
    proofs = final_proofs(current, valid, rows(plan, "checks")) if valid else {}
    result = {}
    for check in plan.get("checks", []):
        key = check["id"]
        item = dict(kind=check["kind"], ac=check["ac"], result="UNVERIFIED")
        if key in proofs:
            proof = archived(work, proofs[key])
            item["receipt"] = proofs[key]
            if key not in status["missing"]:
                item["result"] = proof["result"]
            elif check["kind"] == "human":
                item["reason"] = "人工證據已變更或缺失"
            for k in ("count", "passed", "reason", "assertions", "fault_results"):
                if k in proof:
                    item[k] = proof[k]
            if proof.get("case_results"):
                if check.get("runtime"):
                    item["runtime"] = measurements(check, proof)
                item["cases"] = {case: case_result(tests, item.get("runtime", {}))
                                 for case, tests in proof["case_results"].items()}
        elif valid and last(current, "check", check=key):
            item["reason"] = "僅有舊版或非 final 的紀錄"
        if item["result"] != "PASS":
            item["pending_cases"] = [case for case in check.get("cases", [])
                                     if item.get("cases", {}).get(case) != "PASS"]
        result[key] = item
    return result


def _diagnose(work, events, frozen, plan, ledger, inputs, data):
    latest = last(events, "plan")
    changes = traceability.difference(frozen, plan, ledger)
    data["revision_changes"] = changes
    paths = []
    if frozen["context"] != (work / "context.md").read_text("utf-8-sig"):
        paths.append("context.md")
    if plan != frozen["plan"]:
        paths.append("plan.json")
    if ledger != frozen["ledger"]:
        paths.append("verification/ledger.json")
    results = child(work, "verification/results.json")
    if not results.is_file() or read_json(results) != frozen["report"]:
        paths.append("verification/results.json")
    for key, saved in frozen["report"].get("inputs", {}).items():
        if key.startswith("source/"):
            source = (work / key[7:]).resolve()
            if source.is_relative_to(work.parents[2]) and (not source.is_file() or file_hash(source) != saved):
                data.setdefault("changed_sources", []).append(key[7:])
    data["changed_inputs"] = paths
    previous = frozen.get("input_hashes", frozen["report"].get("inputs", {}))
    try:
        # Never follow a newly supplied source path in an invalid draft.
        observed = inputs(work, dict(ledger, sources=[]))
        for key in sorted(previous.keys() | observed.keys()):
            if key.startswith("source/") or key not in previous and "input_hashes" not in frozen:
                continue
            if previous.get(key) != observed.get(key):
                path = "verification/" + key if key == "ledger.json" or key.endswith(".py") and "/" not in key else key
                if path not in paths:
                    paths.append(path)
    except ERRORS as error:
        data["input_error"] = str(error)
    published = last(events[events.index(latest):], "plan-review") or latest
    for name, expected in published.get("documents", {}).items():
        if current_hash(child(work, name)) != expected:
            paths.append(name)
    roots = {key: child(work.parents[2], row["path"], dot=True) for key, row in rows(plan, "repos").items()}
    if last(events, "begin"):
        _, scope = replan.compare(work, events, plan, roots, snapshot(roots, plan))
        data["scope"] = {k: dict(row, artifacts=len(row["artifacts"])) for k, row in scope["impact"].items()}
        data.setdefault("blockers", []).extend(replan.blockers(scope))
        if data["phase"] == "recheck":
            data["next"] = "保留首次基準，核對範圍與證據後預覽 replan，必要時重驗並重新送審"
    elif data["phase"] == "recheck":
        after = snapshot(roots, plan)
        data["baseline_changes"] = {}
        for key, before in frozen["base"].items():
            now = after.get(key, {})
            data["baseline_changes"][key] = sorted(p for p in before.keys() | now.keys()
                                                    if before.get(p) != now.get(p))
        data["next"] = "核對輸入和已發布文件，保留手動修改，重驗後以 plan 重新送審"


def describe(work, status, mode, inputs):
    """Status validation is authoritative. Diagnostics cannot revive an invalid revision."""
    data = {key: status[key] for key in (
        "phase", "state", "target", "can_begin", "revision", "subject", "review_subject",
        "architecture", "c4", "authorization", "specification", "pending", "questions", "blockers", "reason",
        "failed", "missing", "no_changes", "lint", "static_reviewed", "prevention", "owner",
        "gap_count", "pending_decisions") if key in status}
    data.update(work=work.name, next=next_step(status))
    events = journal(work)
    latest = last(events, "plan")
    current = events[events.index(latest):] if latest else []
    if latest:
        data.setdefault("revision", latest["revision"])
        if status.get("revision"):
            require(latest["revision"] == status["revision"], "讀取中計畫已更新")
        elif start := last(current, "begin"):
            data["authorization_valid"] = False
            if start_authorization(current, start):
                data["target"] = "implementation"
            else:
                data["unconfirmed_start"] = True
        if latest.get("changeset"):
            data["published_changes"] = latest["changeset"] if mode == "explain" else latest["changeset"]["edited"]
    if status.get("reason"):
        data["blockers"] = [status["reason"]]
    elif status["state"] in ("FAILED", "FAIL", "BLOCKED") and not data.get("blockers"):
        data["blockers"] = status.get("failed") or [status["phase"] + " " + status["state"]]
    if data.get("unconfirmed_start"):
        data["blockers"].append("舊開工紀錄缺少可核對的實作指示，重新規劃後須確認授權")
    if mode == "summary":
        data["state"], data["message"] = _summary(status, current)
        data["workflow_state"] = status["state"]
    if status.get("changes"):
        data["changed_files"] = {k: len(v) for k, v in status["changes"].items()}
    import inquiry
    if status.get("revision") and latest and last(current, "begin"):
        saved = archived(work, latest["frozen"])["report"]
        language = next(r["language"] for r in saved["checks"] if r["engine"] == "semantics")
    else:
        language = inquiry.language_status(work)
    data["language"] = glossary.summary(language)
    if language["state"] != "READY":
        data["next"] = "用 glossary 核對詞彙，依 follow-up 逐項確認後重驗"
    if mode != "summary":
        ledger = read_json(child(work, "verification/ledger.json"))
        decisions = ledger.get("decisions", [])
        data.update(decisions=[d["text"][:160] for d in decisions[-8:]], decision_count=len(decisions),
                    questions=ledger.get("questions", []))
        view=inquiry.current(work)
        data.update(questions=view["questions"],pending_decisions=view["pending"],
                    decision_links=decisions,answer_revision=view["revision"],semantic_gaps=view["gaps"])
        if child(work, "FOLLOW-UP.md").is_file():
            data["follow_up"] = "FOLLOW-UP.md"
    if not latest:
        if status["phase"] == "specification" and status["state"] in ("BLOCKED", "FAILED", "UNVERIFIED"):
            path = child(work, "verification/results.json")
            if path.is_file():
                report = read_json(path)
                data["problems"] = [{k:r[k] for k in ("id","engine","status") if k in r}
                                    for r in report["checks"] if r["status"] != "PASS"]
        return data
    frozen = archived(work, latest["frozen"])
    require(hash_object(frozen) == latest["revision"], "已發布計畫版本不符")
    plan = frozen["plan"]
    data["guards"] = frozen.get("guards",{})
    if data["phase"] == "recheck" and last(current, "begin"):
        data["missing"] = [c["id"] for c in plan["checks"]]
    if mode == "summary" and status["phase"] != "recheck":
        data["specification"] = frozen["report"]["status"]
    for stage in ("plan-review", "implementation-review"):
        issues = open_findings(work, events, stage)
        if issues:
            data.setdefault("open_findings", {})[stage] = {
                key: dict(severity=f["severity"], blocking=reviewing.blocking(f), trigger=f["trigger"][:120])
                for key, f in issues.items()}
        event = last(current, stage)
        if event and (stage == "plan-review" or event["subject"] == status.get("review_subject")):
            record = archived(work, event["proof"])
            data.setdefault("reviews", {})[stage] = dict(mode=record["mode"], verdict=event["verdict"],
                                                         proof=event["proof"], current=status["phase"] != "recheck")
    if mode in ("summary", "explain"):
        data["checks"] = _checks(work, status, current, plan)
        data["documents"] = sorted((last(current, "plan-review") or latest).get("documents", {}))
    if mode == "explain":
        draft = read_json(child(work, "plan.json"))
        try:
            _diagnose(work, events, frozen, draft, ledger, inputs, data)
        except ERRORS as error:
            data["diagnostic_error"] = str(error)
    return data
