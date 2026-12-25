# /// script
# requires-python = ">=3.11,<3.15"
# dependencies = [
#   "crosshair-tool==0.0.118",
#   "gherkin-official==43.1.1",
#   "hypothesis==6.173.3",
#   "pypdf==7.4.0",
#   "z3-solver==5.5.0.0",
# ]
# ///
"""Run the checks declared in a requirements ledger and publish the matching specification."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
import platform
import shlex
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import development
import architecture
import inquiry
import layout
import source_units
from engines import run_engine
from reconcile import read_json, reconcile, require, text, mutations, required_checks, equal
from report import TEMPLATE, digest, encode, file_hash, render, rerun_command, write


def verifier_fingerprint(work):
    """Available even when ledger.json cannot be parsed."""
    inputs = {"ledger.json": work / "verification" / "ledger.json", "template": TEMPLATE}
    for name in ("bootstrap.py", "verify.py", "verify.py.lock", "reconcile.py", "layout.py",
                 "engines.py", "check_model.py", "report.py", "development.py", "workspace.py", "intake.py",
                 "product_results.py", "runtime_evidence.py", "claims.py", "semantics.py", "source_units.py", "inquiry.py", "glossary.py",
                 "guards.py", "csharp.py", "csharp.py.lock", "static_checks.py", "gate.py", "architecture.py"):
        inputs["skill/" + name] = HERE / name
    return {k: file_hash(p) for k, p in inputs.items()}


def fingerprint(work, ledger):
    """Keep manual receipts outside the subject they attest to, to avoid a circular hash."""
    directory = work / "verification"
    inputs = {}
    # Workers can import any local helper, including modules inside packages.
    if ledger.get("version") == 6:
        inputs["plan.json"] = work / "plan.json"
        inputs["verification/guards-base.json"] = directory / "guards-base.json"
        inputs["verification/language-base.json"] = directory / "language-base.json"
        if (directory/"answers.json").exists():
            inputs["verification/answers.json"] = directory/"answers.json"
    modules = {p.relative_to(directory).as_posix() for p in directory.rglob("*.py")
               if p.is_file() and "__pycache__" not in p.relative_to(directory).parts}
    if any("check" in ac for ac in ledger["acceptance"]):
        modules.update(("model.py", "test_properties.py", "constraints.py"))
        if ledger.get("version", 1) >= 2:
            modules.add("mutants.py")
    for name in sorted(modules):
        # Preserve top-level names while keeping packages separate from skill/ and source/.
        key = "verification/" + name if "/" in name else name
        inputs[key] = directory / name
    for source in ledger["sources"]:
        inputs["source/" + source] = work / source
    return verifier_fingerprint(work) | {k: file_hash(p) if p.is_file() else None for k, p in inputs.items()}


def assess_ledger(work):
    """Both generation and read-only status must reach the same reconciliation verdict."""
    path = work / "verification" / "ledger.json"
    if not path.is_file():
        raise FileNotFoundError(f"缺少 {path}")
    initial = file_hash(path)
    try:
        ledger = read_json(path)
        reconcile(ledger)
    except ValueError as error:
        ledger = None
        inputs = verifier_fingerprint(work)
        row = dict(id="ledger", engine="reconcile", status="FAILED", detail=str(error))
    else:
        inputs = fingerprint(work, ledger)
        row = dict(id="ledger", engine="reconcile", status="PASS", detail="需求與驗收雙向連結完整")
    require(initial == inputs["ledger.json"], "對帳期間 ledger.json 有變動，請重跑")
    return ledger, inputs, row


def evidence_files(work, ledger):
    if not any("manual" in ac for ac in ledger["acceptance"]):
        return {}, {}
    path = work / "verification" / "evidence.json"
    if not path.is_file():
        return {}, {}
    hashes = {"evidence.json": file_hash(path)}
    data = read_json(path)
    require(isinstance(data, dict), "evidence.json 必須依驗收編號索引")
    for name, entry in data.items():
        if isinstance(entry, dict) and text(entry.get("file")):
            evidence = work / entry["file"]
            hashes["proof/" + name] = (file_hash(evidence)
                                       if evidence.is_file() and evidence.stat().st_size else None)
    return data, hashes


def manual_check(ac, evidence, hashes, subject):
    name = ac["id"]
    item = evidence.get(name)
    if not isinstance(item, dict) or not all(text(item.get(field)) for field in
                                              ("by", "observed", "file", "sha256", "subject")):
        if name in evidence:
            return "UNVERIFIED", "實證欄位不完整，請查核原始證據"
        return "UNVERIFIED", "尚待實證　" + ac["manual"]
    if item["subject"] != subject or hashes.get("proof/" + name) != item["sha256"]:
        return "UNVERIFIED", "實證來源缺失、內容改變或非當前版本"
    status = {"pass": "PASS", "fail": "FAILED"}.get(str(item.get("result")), "UNVERIFIED")
    return status, f"{item['by']}　{item['observed']}（{item['file']}）"


def manual_rows(ledger, evidence, hashes, subject):
    rows = []
    for ac in ledger["acceptance"]:
        if "manual" in ac:
            status, detail = manual_check(ac, evidence, hashes, subject)
            rows.append(dict(id=ac["id"], engine="manual", status=status, detail=detail))
    return rows


def versions():
    result = {"python": platform.python_version()}
    for tool in ("uv", "z3-solver", "hypothesis", "crosshair-tool", "gherkin-official", "pypdf"):
        try:
            result[tool] = metadata.version(tool)
        except metadata.PackageNotFoundError:
            result[tool] = None
    return result


def valid_mutations(checks, ledger):
    rows = {r["id"]: r for r in checks if r["engine"] == "mutation"}
    for ac, item in mutations(ledger):
        row = rows.get(item["id"])
        if not row or row["status"] == "UNVERIFIED":
            continue
        observed = row.get("observations")
        if row.get("ac") != ac["id"] or not isinstance(observed, list):
            return False
        expected = {c["id"]: c["expect"] for c in ac["examples"]}
        ids = []
        for record in observed:
            if not isinstance(record, dict) or "actual" not in record:
                return False
            name = record.get("case")
            if name not in expected or name in ids or equal(record["actual"], expected[name]):
                return False
            ids.append(name)
        if ids != row.get("killed_by") or bool(ids) != (row["status"] == "PASS"):
            return False
    return True


def outcome(checks, ledger):
    if not valid_mutations(checks, ledger):
        return "UNVERIFIED"
    states = {check["status"] for check in checks}
    if "FAILED" in states:
        return "FAILED"
    if any(r.get("pending") for r in checks if r["engine"]=="semantics"):
        return "WAITING_DECISION"
    required = required_checks(ledger)
    actual = {(row["id"], row["engine"]) for row in checks if text(row["detail"])}
    if states != {"PASS"} or actual != required or len(checks) != len(required):
        return "UNVERIFIED"
    return "VERIFIED"


def generate(work, timeout):
    directory = work / "verification"
    ledger, inputs, entry = assess_ledger(work)
    checks = [entry]
    subject = digest(encode(inputs))
    report = dict(time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  versions=versions(), timeout_seconds=timeout, rerun_command=rerun_command(work, timeout),
                  checks=checks, subject=subject, inputs=inputs)
    if ledger is None:
        report["status"] = "FAILED"
        return report, render(ledger, report)
    inquiry.require_language(work, ledger)
    missing = [key for key, value in inputs.items() if value is None]
    if missing:
        checks.append(dict(id="inputs", engine="snapshot", status="UNVERIFIED",
                           detail=f"缺少來源 {missing}"))
    checks.extend(development.checks(work, ledger))
    checks.extend(architecture.checks(read_json(work/"plan.json"), ledger))
    cases = [ac for ac in ledger["acceptance"] if "check" in ac]
    if cases and not any(source_units.conflicts(ledger)):
        for engine in ("z3", "hypothesis", "crosshair"):
            checks.extend(run_engine(engine, directory, cases, timeout))
        faults = [item for _, item in mutations(ledger)]
        if faults:
            checks.extend(run_engine("mutation", directory, faults, timeout))
    try:
        evidence, hashes = evidence_files(work, ledger)
    except (OSError, ValueError) as error:
        evidence, hashes = {}, {}
        checks.append(dict(id="evidence", engine="manual", status="UNVERIFIED", detail=str(error)))
    report["evidence"] = hashes
    checks.extend(manual_rows(ledger, evidence, hashes, subject))
    summary=inquiry.check(work,ledger,checks)
    checks.append(summary)
    if inputs != fingerprint(work, ledger):
        checks.append(dict(id="inputs", engine="snapshot", status="UNVERIFIED",
                           detail="驗證期間輸入有變動，請重跑"))
    report["questions"] = summary["questions"]
    report["status"] = outcome(checks, ledger)
    return report, render(ledger, report)


def generated_hash(data):
    """Git can change line endings in generated text. Keep all input hashes byte-exact."""
    return digest(data.replace(b"\r\n", b"\n"))


def current_hash(path):
    return generated_hash(path.read_bytes()) if path.exists() else None


def counterexamples(report):
    failures = [r for r in report["checks"] if r["status"] == "FAILED"]
    return encode({"subject": report["subject"], "failures": failures})


def publish(work, report, document):
    directory = work / "verification"
    results = directory / "results.json"
    spec = work / "development-spec.md"
    pending = directory / ".publish-pending.json"
    examples = counterexamples(report)
    report.update(document_sha256=generated_hash(document), counterexamples_sha256=generated_hash(examples))
    outputs = {directory / "counterexamples.json": examples, spec: document, results: encode(report)}
    before = {path.name: current_hash(path) for path in outputs}
    after = {path.name: generated_hash(data) for path, data in outputs.items()}
    if pending.exists():
        # After a crash each output must still be either the pre-write or intended version.
        previous = read_json(pending)
        for name, observed in before.items():
            require(observed in (previous["before"][name], previous["after"][name]),
                    f"中斷後 {name} 有額外變更，請先保存人工修改再重跑。")
    elif before[spec.name] is not None:
        previous = read_json(results) if results.exists() else {}
        require(isinstance(previous, dict) and previous.get("document_sha256") == before[spec.name],
                "開發文件有人工作業內容。請先將變更合併至需求帳並另存原稿，避免覆寫。")

    write(pending, encode(dict(subject=report["subject"], before=before, after=after)))
    for path, data in outputs.items():
        require(current_hash(path) == before[path.name], f"發布時 {path.name} 有變動，停止覆寫。")
        write(path, data)
    require(all(current_hash(path) == after[path.name] for path in outputs),
            "發布後檔案與預期不符，請檢查輸出。")
    pending.unlink()


def check_hashes(saved, current):
    require(isinstance(saved, dict), "缺少檔案指紋，請重新驗證")
    if saved != current:
        changed = sorted(k for k in saved.keys() | current.keys()
                         if k not in saved or k not in current or saved[k] != current[k])
        raise ValueError(f"檔案有變動，請重新驗證　{', '.join(changed)}")


def existing(work):
    directory = work / "verification"
    require(not (directory / ".publish-pending.json").exists(), "發布尚未完成，請重跑驗證。")
    report = read_json(directory / "results.json")
    stale = "輸入、實證或產物有變動，請重新驗證"
    require(isinstance(report, dict) and text(report.get("time"))
            and isinstance(report.get("versions"), dict), stale)
    timeout = report.get("timeout_seconds")
    command = report.get("rerun_command")
    require(type(timeout) is int and timeout > 0 and text(command)
            and shlex.split(command)[-3:-1] == ["--timeout", str(timeout)], stale)
    ledger, inputs, entry = assess_ledger(work)
    check_hashes(report.get("inputs"), inputs)
    subject = digest(encode(inputs))
    require(report.get("subject") == subject, stale)
    checks = report.get("checks")
    require(isinstance(checks, list) and checks and checks[0] == entry, stale)
    if ledger is None:
        require(checks == [entry] and report.get("status") == "FAILED"
                and "evidence" not in report and "questions" not in report, stale)
    else:
        inquiry.require_language(work, ledger)
        summary=inquiry.check(work,ledger,checks)
        require([r for r in checks if r["engine"]=="semantics"]==[summary] and
                report.get("questions")==summary["questions"],stale)
        evidence, hashes = evidence_files(work, ledger)
        check_hashes(report.get("evidence"), hashes)
        manual = manual_rows(ledger, evidence, hashes, subject)
        require(manual == [r for r in checks if r["engine"] == "manual"], stale)
        require(development.checks(work, ledger) == [r for r in checks if r["engine"] == "contract"],
                "開發契約或程式證據已變動，請重新驗證")
        require(architecture.checks(read_json(work/"plan.json"), ledger)
                == [r for r in checks if r["engine"] == "architecture"], "架構或代表情境驗證結果不符")
        require(valid_mutations(checks, ledger), "變異測試觀測不一致，請重新驗證")
        require(report.get("status") == outcome(checks, ledger), stale)

    # A file can match its saved hash yet contradict the saved checks. Require both.
    for path, key, expected in (
        (work / "development-spec.md", "document_sha256", render(ledger, report)),
        (directory / "counterexamples.json", "counterexamples_sha256", counterexamples(report)),
    ):
        require(generated_hash(expected) == report.get(key) == current_hash(path),
                f"{path.name} 缺失或與驗證紀錄不一致，請重新驗證")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help=f"{layout.SPECS}/<work-id>")
    parser.add_argument("--status", action="store_true", help="Inspect freshness without executing case code")
    parser.add_argument("--timeout", type=int, default=90, help="Wall-clock seconds per engine")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    try:
        work = layout.checked_work(args.work)
        from workspace import require_v6
        require_v6(work)
        if args.status:
            report = existing(work)
        else:
            inquiry.require_language(work)
            report, document = generate(work, args.timeout)
            publish(work, report, document)
        print(report["status"], report["subject"])
        for row in report["checks"]:
            if row["status"] != "PASS":
                print(row["id"], row["engine"], row["status"], row["detail"])
        for question in report.get("questions", []):
            print("待決",question["id"],question["prompt"])
        return {"VERIFIED": 0, "FAILED": 1, "UNVERIFIED": 2, "WAITING_DECISION": 3}[report["status"]]
    except (OSError, KeyError, ValueError, TypeError) as error:
        print("UNVERIFIED", error)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
