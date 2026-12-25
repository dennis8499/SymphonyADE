"""Structural checks shared by exploration, diagnosis and the verification gate."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import re

from reconcile import equal, scenarios

# A UAT in a sentence is a reference. Only a row/heading starts a new obligation.
UAT = re.compile(r"(?im)^[ \t]*(?:[|#*-]+[ \t]*)?(UAT-\d{1,8})(?=[\s|：:、.)）]|$)")


def units(text):
    """Return contiguous slices, retaining every newline and separator of old snapshots."""
    starts = [0]
    offset = 0
    in_legacy_row = False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        match = UAT.match(line)
        if match or not in_legacy_row:
            if stripped and stripped != "|" and offset and text[starts[-1]:offset].strip():
                starts.append(offset)
        if match:
            in_legacy_row = stripped.strip("| ").upper() == match[1].upper()
        elif not stripped or stripped.startswith("#"):
            in_legacy_row = False
        offset += len(line)
    starts.append(len(text))
    for start, end in zip(starts, starts[1:]):
        if text[start:end].strip():
            yield start, end, text[start:end]


def conflicts(ledger):
    """Use JSON types, including nested booleans, instead of Python's True == 1."""
    seen = {}
    for ac in ledger["acceptance"]:
        if "check" not in ac:
            continue
        for case in ac.get("examples", []):
            if "args" not in case or "expect" not in case:
                continue
            key = ac["check"], json.dumps(case["args"], sort_keys=True, ensure_ascii=False)
            other = seen.setdefault(key, case)
            if not equal(other["expect"], case["expect"]):
                yield ac["id"], other["id"], case["id"]


def issues(plan, ledger):
    """Keys are stable for callers. A blank draft can still be explored before modeling."""
    for aid, first, second in conflicts(ledger):
        yield "CASE_CONFLICT", aid, f"{first} 與 {second} 在同一函式輸入相同，預期結果不同"
    for d in ledger["decisions"]:
        if d["kind"] == "scope" and any(k in d for k in ("rule","case","args","expect","mutation","fault")):
            yield "SCOPE_BEHAVIOR", d["id"], "範圍排除不可兼任行為決議，請改用 behavior 並補回歸案例"

    mapping = plan.get("source_map", [])
    if not mapping and not ledger["requirements"]:
        return
    if mapping and all("context" in r for r in mapping) and ledger["requirements"]:
        yield "ALL_CONTEXT", "source_map", "整份需求不可只列為背景，請將行為原文連到需求或已核定的範圍排除"
    for row in uat_matrix(plan, ledger):
        if row["state"] == "missing":
            yield "UAT_MISSING", row["id"], row["detail"]


def uat_matrix(plan, ledger):
    """Check the original text, so dropping a row from the mapping cannot hide it."""
    source = plan["request"]
    intervals = []
    end = 0
    for row in plan.get("source_map", []):
        start = end
        end += len(row["quote"])
        intervals.append((start, end, row, len(UAT.findall(row["quote"]))))
    claims = {c["id"]: c for c in ledger["claims"]}
    cases = {c["id"] for ac in ledger["acceptance"] for c in scenarios(ac)}
    links = defaultdict(set)
    for rule in ledger["rules"]:
        links[rule["source"]].update(rule["claims"])
    excluded = {d["id"]:d for d in ledger["decisions"] if d["kind"] == "scope"}
    questions = {q["id"]:q for q in ledger["questions"]}
    rows = []
    i = 0
    counts = Counter(k.upper() for k in UAT.findall(source))
    for start, finish, block in units(source):
        match = UAT.search(block)
        if not match:
            continue
        pos = start + match.start(1)
        while i < len(intervals) and intervals[i][1] <= pos:
            i += 1
        result = dict(id=match[1].upper(), state="missing", detail="缺少獨立來源及 CASE 對照或排除決議")
        rows.append(result)
        if counts[result["id"]] > 1:
            result["detail"] = "原文有重複的 UAT 編號，請先核對來源"
            continue
        if i == len(intervals):
            continue
        begin, end, row, count = intervals[i]
        result["source"] = row["id"]
        if (count != 1 or not source.startswith(row["quote"], begin) or
                end < finish and source[end:finish].strip()):
            continue
        if row.get("excluded") in excluded:
            d = excluded[row["excluded"]]
            q = questions.get(d.get("question"), {})
            evidence = "\n".join([d.get("source",""), d.get("quote",""), q.get("prompt",""), q.get("scenario","")])
            if re.search(r"(?<![a-z0-9_])" + re.escape(result["id"]) + r"(?![a-z0-9_])", evidence, re.I):
                result.update(state="excluded", decision=row["excluded"])
            else:
                result["detail"] = "排除依據或已核定的問題須列明此 UAT 編號"
        elif row.get("question") in questions:
            result.update(state="pending", question=row["question"])
        elif "req" in row:
            allowed = {case for k in links[row["id"]] if k in claims
                       and set(claims[k]["req"]).intersection(row["req"])
                       for case in claims[k]["cases"] if case in cases}
            selected = row.get("cases", [])
            if (isinstance(selected, list) and selected and all(isinstance(c, str) for c in selected)
                    and set(selected) <= allowed):
                result.update(state="mapped", req=row["req"], cases=selected)
            else:
                result["detail"] = "cases 須逐列連到同一來源 RULE、REQ 與 CLAIM 的驗收案例"
        if result["state"] != "missing":
            result.pop("detail")
    return rows
