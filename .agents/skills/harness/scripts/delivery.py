"""Version-bound evidence, review decisions and local product checks."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import tempfile
from pathlib import Path
import re
import subprocess
import sys

import product_results
import runtime_evidence
import reviewing
from reconcile import require, text, read_json
from report import file_hash, encode, write, digest
from workspace import child, fields, hash_object, matches

LOG = "progress.jsonl"


def journal(work):
    path = child(work, LOG)
    events = []
    if path.exists():
        for raw in path.read_text("utf-8").splitlines():
            item = json.loads(raw)
            checksum = item.pop("digest")
            require(hash_object(item) == checksum and item["previous"] ==
                    (events[-1]["digest"] if events else None), "歷程已變更或中斷")
            item["digest"] = checksum
            events.append(item)
    return events


def append(work, events, kind, **values):
    require(journal(work) == events, "工作已更新，請重新查詢狀態")
    item = dict(event=kind, time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                previous=events[-1]["digest"] if events else None, **values)
    item["digest"] = hash_object(item)
    path = child(work, LOG)
    data = path.read_bytes() if path.exists() else b""
    write(path, data + (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8"))
    events.append(item)
    return item


def archive(work, section, data):
    raw = encode(data)
    rel = f"{section}/{digest(raw)}.json"
    dest = child(work, rel)
    dest.parent.mkdir(exist_ok=True)
    if dest.exists():
        require(dest.read_bytes() == raw, "相同編號的紀錄遭改動")
    else:
        write(dest, raw)
    return rel


def archived(work, path):
    file = child(work, path)
    require(file_hash(file) == file.stem, f"證據異動 {file.name}")
    return read_json(file)


def last(events, kind, **criteria):
    return next((e for e in reversed(events) if e["event"] == kind
                 and all(e.get(k) == v for k, v in criteria.items())), None)


def start_authorization(current, start):
    """A historical begin alone cannot establish the user's implementation target."""
    before = current[:current.index(start)]
    plan = last(before, "plan")
    reviewed = last(before, "plan-review")
    if (not plan or not reviewed or reviewed.get("verdict") != "PASS"
            or not plan["revision"] == reviewed["revision"] == start["revision"]):
        return None
    grant = last(before[before.index(reviewed):], "authorize",
                 revision=plan["revision"], review=reviewed["digest"])
    if grant and grant["digest"] == start.get("authorization") and grant["quote"] == start.get("request"):
        return grant
    return None


def open_findings(work, events, stage):
    """Carry findings across revisions, including non-blocking items awaiting a batch fix."""
    issues = {}
    for event in events:
        if event["event"] == stage:
            record = archived(work, event["proof"])
            for key in record.get("resolutions", {}):
                issues.pop(key, None)
            for finding in record["findings"]:
                issues[finding["id"]] = finding
    return issues


def final_proofs(events, subject, checks):
    proofs = {}
    for key in checks:
        event = last(events, "check", subject=subject, check=key)
        if event and event.get("stage", "final") == "final":
            proofs[key] = event["proof"]
    return proofs


def review_proofs(events, subject, checks):
    """Pin each product counterexample to the check that actually ran it."""
    proofs = final_proofs(events, subject, checks)
    for key, check in checks.items():
        if key in proofs:
            for fault in check.get("faults", []):
                proofs[fault["id"]] = proofs[key]
    return proofs


def review(work, events, file, stage, subject, required, *, proofs=None, audit=None):
    data = read_json(child(work, file))
    fields(data, "by", "summary", "subject", "mode", "verdict")
    require(data["subject"] == subject, "審查版本不符")
    require(data["mode"] in ("independent", "self") and data["verdict"] in ("PASS", "FAIL", "BLOCKED"),
            "無效審查方式或結論")
    if data["mode"] == "self":
        fields(data, "reason")
    reviewing.validate(work, data, required, open_findings(work, events, stage), proofs or {})
    if audit is not None and data["verdict"] == "PASS":
        audit(data)
    current = events[events.index(last(events, "plan")):]
    count = sum(e["event"] == stage for e in current)
    require(count < 3, "三輪審查已用完，請先處理阻擋原因後重新規劃")
    return data["verdict"], archive(work, "reviews", data)


def _console(check, output, code):
    counts = re.findall(check["count"], output)
    n = int(counts[0]) if len(counts) == 1 and str(counts[0]).isdecimal() else 0
    skipped = re.search(r"(?i)(?:\b(?:skipped|pending|todo)\s*[:=]?\s*[1-9]|\b[1-9]\d*\s+skipped\b"
                        r"|[.]{3} skipped\b|# SKIP\b(?!ped)|(?:略過|跳過|跳过)\s*[:：]\s*[1-9])", output)
    ok = (code == 0 and n >= max(1, check.get("minimum", 1))
          and not skipped and re.search(check["success"], output))
    return "PASS" if ok else "FAILED", n


def evaluate(check, output, code):
    """Console-only callers cannot verify a file-based or unmapped CASE report."""
    if check.get("report") in ("trx", "json"):
        return "UNVERIFIED", 0
    console = _console(check, output, code)
    if "cases" not in check:
        return console
    try:
        product_results.validate_mapping(check, check.get("id", "TEST"))
        result = product_results.summarize(check, None, output, code, console)
        return result["result"], result["count"]
    except ValueError:
        return "UNVERIFIED", 0


def run_product(check, root, *, baseline=False, fault=None):
    product_results.validate_mapping(check, check.get("id", "baseline"))
    argv = [sys.executable if s == "{python}" else s for s in check["argv"]]
    try:
        with tempfile.TemporaryDirectory(prefix="harness-pyc-") as cache:
            directory = Path(cache) / "results"
            directory.mkdir()
            argv = [str(directory) if s == "{results}" else s for s in argv]
            env = dict(os.environ, PYTHONPYCACHEPREFIX=cache, PYTHONDONTWRITEBYTECODE="1")
            env.pop(runtime_evidence.ENV, None)
            if "runtime" in check:
                env[runtime_evidence.ENV] = str(directory / runtime_evidence.FILE)
            if check["argv"][0] == "{python}":
                argv[1:1] = ["-B", "-X", f"pycache_prefix={cache}"]
            proc = subprocess.run(argv, cwd=root, capture_output=True, stdin=subprocess.DEVNULL,
                                  env=env, shell=False, timeout=check.get("timeout", 120))
            output = (proc.stdout + b"\n" + proc.stderr).decode("utf-8", "replace")
            info = dict(exit=proc.returncode, output_sha256=digest(output.encode()), argv=check["argv"])
            if check.get("report") or "cases" in check:
                try:
                    console = _console(check, output, proc.returncode) if check.get("report") == "unittest" else None
                    info.update(product_results.summarize(check, directory, output, proc.returncode, console))
                    if fault:
                        info["detected"] = product_results.detected(check, directory, output, info, fault)
                except ValueError as exc:
                    return dict(info, result="UNVERIFIED", reason=str(exc), count=0)
                if baseline:
                    info["observed"] = [f"{check['report']} {info['passed']}/{info['count']}"]
                return info
    except (OSError, subprocess.TimeoutExpired) as err:
        return dict(result="UNVERIFIED", reason=type(err).__name__, count=0)
    status, count = evaluate(check, output, proc.returncode)
    # Store the matching summary, not complete logs or inherited environment values.
    success = re.search(check["success"], output)
    info.update(result=status, count=count, success_match=bool(success))
    if baseline:
        # Keep only the reviewed, non-sensitive assertion and count selected by the plan.
        info["observed"] = [match.group(0).strip() for match in
                            (success, re.search(check["count"], output)) if match]
    return info


def observations(check, proof):
    from claims import evidence_links
    expected = {(c,case) for c,case,_,_ in evidence_links(check)}
    rows = proof.get("observations")
    require(isinstance(rows,list) and len(rows) == len(expected), "須逐項記錄 CLAIM 與 CASE 人工觀測")
    seen = set()
    for row in rows:
        fields(row,"claim","case","observed","result")
        require(row["result"] in ("PASS","FAILED"),"人工觀測結果無效")
        seen.add((row["claim"],row["case"]))
    require(seen == expected and proof["result"] == ("PASS" if all(r["result"]=="PASS" for r in rows) else "FAILED"),
            "人工觀測缺漏、重複或結果不一致")


def human(work, file, checks, subject):
    proof = read_json(child(work, file))
    fields(proof, "id", "by", "file", "sha256", "subject")
    require(proof["subject"] == subject and checks[proof["id"]]["kind"] == "human",
            "人工驗收版本或類型不符")
    observations(checks[proof["id"]],proof)
    source = child(work, proof["file"])
    require(source.stat().st_size and file_hash(source) == proof["sha256"]
            and proof.get("result") in ("PASS", "FAILED"), "缺少有效的人工證據")
    return proof


def check_task_changes(plan, changes):
    return [t["id"] for t in plan["tasks"] if not any(
        matches(p, t["paths"]) for p in changes[t["repo"]])]


def test_runs(events):
    """Latest run per stage in this revision. Only final receipts can close a check."""
    runs = {}
    for event in events:
        if event["event"] == "check" and "stage" in event:
            runs.setdefault(event["check"], {})[event["stage"]] = {
                k:event[k] for k in ("subject", "proof", "result", "reason") if k in event}
    return runs


def receipts(work, events, subject, checks, roots):
    missing, failed, current = [], [], {}
    for key, check in checks.items():
        event = last(events, "check", subject=subject, check=key)
        if not event or event.get("stage", "final") != "final":
            missing.append(key)
            continue
        proof = archived(work, event["proof"])
        require(proof["subject"] == subject and proof["id"] == key
                and proof.get("stage", "final") == "final", "證據版本、階段或項目不符")
        if check["kind"] == "human":
            observations(check,proof)
            path = child(work, proof["file"])
            if not path.is_file() or file_hash(path) != proof["sha256"]:
                missing.append(key)
                continue
        elif proof["result"] == "PASS":
            require(proof["exit"] == 0 and proof["count"] >= max(1, check.get("minimum", 1))
                    and proof["success_match"] and proof["argv"] == check["argv"], "測試紀錄不一致")
            if check.get("report") or "cases" in check:
                product_results.confirm(check, proof)
                import challenges
                challenges.confirm(check, proof, roots[check["repo"]])
        current[key] = event["digest"]
        if proof["result"] == "UNVERIFIED":
            missing.append(key)
        elif proof["result"] != "PASS":
            failed.append(key)
    return missing, failed, hash_object(current)
