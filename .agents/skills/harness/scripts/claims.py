"""One obligation per observable rule. Derive links from explicit evidence, never a shared AC."""
from __future__ import annotations

from collections import defaultdict
from reconcile import require, scenarios, text
from workspace import fields, matches, rows, strings, identifier, reserved, child

RISKS = {"standard", "access", "write", "transaction", "transfer", "retry", "external", "critical"}


def bound(item):
    return {k for names in item.get("bindings", {}).values() if isinstance(names, list) for k in names}


def by_case(ledger):
    result = defaultdict(list)
    for c in ledger["claims"]:
        for case in c["cases"]:
            result[case].append(c)
    return result


def validate(ledger, used):
    from development import items, LAYERS
    acs = rows(ledger, "acceptance")
    claims = rows(ledger, "claims")
    requirements, cases = defaultdict(set), defaultdict(set)
    designs = set()
    for key, claim in claims.items():
        require(key.startswith("CLAIM-") and key not in used, f"{key} 承諾編號錯誤")
        used.add(key)
        fields(claim, "ac", "when", "then", "forbidden", "method", "risk")
        aid = claim["ac"]
        require(aid in acs and claim["risk"] in RISKS, f"{key} 未知 AC 或風險")
        ac = acs[aid]
        require(not ac["transfer"] or claim["risk"] != "standard", f"{key} 數量移轉須加產品反例")
        req = set(strings(claim.get("req"), key))
        actual = set(strings(claim.get("cases"), key))
        require(req <= set(ac["req"]) and actual <= {c["id"] for c in scenarios(ac)},
                f"{key} 需求或案例不屬於 {aid}")
        requirements[aid].update(req)
        cases[aid].update(actual)
    for aid, ac in acs.items():
        require(requirements[aid] == set(ac["req"]) and cases[aid] == {c["id"] for c in scenarios(ac)},
                f"{aid} 有需求或案例缺少承諾")
    for layer, item in items(ledger):
        key = item["id"]
        if item["mode"] == "na":
            require(not item.get("bindings"), f"{key} 不適用設計不可宣稱覆蓋")
            continue
        mapping = item.get("bindings")
        require(isinstance(mapping, dict) and mapping.keys() == LAYERS[layer][3].keys(),
                f"{key} 每段設計須指定承諾或背景理由 bindings")
        for section, value in mapping.items():
            if isinstance(value, dict):
                require(set(value) == {"context"} and text(value["context"]), f"{key}.{section} 缺少背景理由")
            else:
                require(set(strings(value, key)) <= claims.keys(), f"{key}.{section} 未知 CLAIM")
                if layer == "backend" and section in ("access", "transaction"):
                    require(all(claims[c]["risk"] != "standard" for c in value),
                            f"{key}.{section} 權限或交易承諾必須有產品反例")
        ids = bound(item)
        require({claims[k]["ac"] for k in ids} == set(item["ac"]), f"{key} 承諾與 AC 不符")
        designs.update(ids)
    require(designs == claims.keys(), f"承諾缺少設計 {sorted(claims.keys()-designs)}")


def names(check):
    return {test: case for case, tests in check.get("case_tests", {}).items() for test in tests}


def evidence_links(check):
    """Yield explicit (claim, case, test, anchor) tuples, including human observations."""
    tests = names(check)
    for a in check["assertions"]:
        for key in a["claims"]:
            for test in a["tests"]:
                yield key, tests.get(test, test), test, a


def validate_plan(ledger, plan, roots):
    from development import items
    claims = rows(ledger, "claims")
    tasks = rows(plan, "tasks")
    designs = [i for _, i in items(ledger) if i["mode"] != "na"]
    needed = defaultdict(set)
    linked = set()
    for key, task in tasks.items():
        ids = set(strings(task.get("claims"), key))
        require(ids <= claims.keys() and {claims[k]["ac"] for k in ids} == set(task["ac"]),
                f"{key} 承諾與驗收不符")
        linked.update(ids)
        needed[task["repo"]].update(ids)
    require(linked == claims.keys(), f"承諾缺少開發任務 {sorted(claims.keys()-linked)}")
    for item in designs:
        repo = item["repo"]
        ids = bound(item)
        for removed in strings(item.get("removed_paths", []), item["id"], empty=True):
            child(roots[repo],removed)
            require(any(t["repo"]==repo and matches(removed,t["paths"]) for t in tasks.values()),
                    f"{removed} 預定移除位置不在計畫範圍")
        needed[repo].update(ids)
        if item["mode"] == "reuse":
            continue
        assigned = {c for t in tasks.values() if t["repo"] == repo and matches(item["path"], t["paths"])
                    for c in t["claims"]}
        require(ids <= assigned, f"{item['id']} 設計缺少同庫同路徑的承諾任務 {sorted(ids-assigned)}")
    for repo in plan["repos"]:
        if repo["mode"] == "verify":
            needed[repo["id"]].update(k for k, c in claims.items() if c["ac"] in repo["ac"])
    covered = defaultdict(set)
    critical = {k for k, c in claims.items() if c["risk"] != "standard"}
    faults, tested, test_files, probes = set(), set(), set(), set()
    for check in plan["checks"]:
        key, repo = check["id"], check["repo"]
        auto = check["kind"] == "auto"
        tests = names(check) if auto else dict(zip(check["cases"], check["cases"]))
        if auto:
            require(len(tests) >= check.get("minimum", 1), f"{key} 每項必要測試須具名，不能只依賴最低筆數")
        else:
            require(not check.get("case_tests") and not check.get("faults") and "runtime" not in check,
                    f"{key} 人工項不可冒充自動檢查")
        anchors = check.get("assertions")
        require(isinstance(anchors, list) and anchors, f"{key} 缺少斷言對照 assertions")
        assigned = set()
        for a in anchors:
            fields(a, "observe")
            ids = set(strings(a.get("claims"), key))
            selected = set(strings(a.get("tests"), key))
            require(ids <= needed[repo] and selected <= tests.keys(), f"{key} 未知測試或非本庫承諾")
            if auto:
                fields(a, "path", "quote")
                child(roots[repo], a["path"])
                require(not reserved(a["path"]) and len(a["quote"].strip()) >= 3, f"{key} 無效斷言位置")
                test_files.add((repo,a["path"].casefold()))
            for c in ids:
                for test in selected:
                    case = tests[test]
                    require(case in claims[c]["cases"], f"{key} {c} 未連結 {case}")
                    covered[repo].add((c,case))
            assigned.update(selected)
        require(assigned == tests.keys(), f"{key} 缺少斷言 {sorted(tests.keys()-assigned)}")
    for repo, ids in needed.items():
        missing = {(k,case) for k in ids for case in claims[k]["cases"]} - covered[repo]
        require(not missing, f"{repo} 承諾缺少逐例實證方法 {sorted(missing)}")
    for check in plan["checks"]:
        repo = check["repo"]
        links = {(k,test) for k,_,test,_ in evidence_links(check)}
        require(isinstance(check.get("faults", []), list), "faults 必須是清單")
        for f in check.get("faults", []):
            fields(f, "id", "claim", "test", "path", "old", "message")
            key = identifier(f["id"])
            require(key.startswith("FAULT-") and key not in faults and f["claim"] in claims
                    and (f["claim"], f["test"]) in links, f"{key} 反例缺少實際測試對照或編號重複")
            require(isinstance(f.get("new"),str) and f["new"] != f["old"] and len(f["message"].strip()) >= 4,
                    f"{key} 反例須有可區分修改及預期失敗訊息")
            child(roots[repo], f["path"])
            require((repo,f["path"].casefold()) not in test_files and not reserved(f["path"])
                    and any(i["repo"] == repo and i["path"] == f["path"] and f["claim"] in bound(i)
                            for i in designs), f"{key} 僅可變異本承諾的產品設計檔案")
            probe = (repo,f["path"],f["old"],f["new"],f["test"],f["message"])
            require(probe not in probes, f"{key} 不可重複採計同一次反例")
            probes.add(probe)
            require(any(a.get("failure")==f["message"] and f["claim"] in a["claims"]
                        and f["test"] in a["tests"] for a in check["assertions"]),
                    f"{key} 須指向同一項承諾及測試的指定斷言訊息")
            faults.add(key)
            tested.add(f["claim"])
    require(critical <= tested, f"關鍵承諾缺少產品反例 {sorted(critical-tested)}")


def describe(ledger, plan):
    from development import items
    from glossary import used_terms
    result = {}
    for c in ledger["claims"]:
        key = c["id"]
        result[key] = dict(c, terms=used_terms(ledger, c["req"]), development=[i["id"] for _,i in items(ledger) if key in bound(i)],
                           tasks=[t["id"] for t in plan["tasks"] if key in t["claims"]],
                           checks=[t["id"] for t in plan["checks"]
                                   if any(key in a["claims"] for a in t["assertions"])])
    return result
