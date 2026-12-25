"""Behavioral tests. Run with unittest using the project's dedicated interpreter."""
from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import py_compile
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_model
from engines import crosshair_rows, run_engine
from review_fixtures import question, scope, member_solution
from reconcile import balance, equal, read_json, reconcile
from report import cell, encode, file_hash, rerun_command, write
from verify import existing, generate, generated_hash, outcome, publish


class ReportFormatting(unittest.TestCase):
    def test_cell_escapes_markdown_table_boundaries(self):
        self.assertEqual(cell("left|right"), r"left\|right")
        self.assertEqual(cell(r"left\|right"), r"left\\\|right")
        self.assertEqual(cell(r"left\\|right"), r"left\\\\\|right")
        self.assertEqual(cell(r"left\right"), r"left\\right")
        self.assertEqual(cell("left\r\nright"), "left right")
        self.assertEqual(cell("left\rright"), "left right")
        self.assertEqual(cell("left\nright"), "left right")


class WorkFixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Windows CI may supply an 8.3 TEMP alias. CLI roots are resolved before validation.
        self.work = Path(tmp.name).resolve() / ".harness" / "specs" / "測試 工作"
        self.v = self.work / "verification"
        from planning import initialize
        initialize(self.work,"tests","feature",example=True)
        self.model = self.v / "model.py"
        self.ledger = read_json(self.v / "ledger.json")
        self.ac = self.ledger["acceptance"][0]
        self.ac["examples"] = self.ac["examples"][:3]
        self.ac["mutations"] = self.ac["mutations"][:2]
        for claim in self.ledger["claims"]:
            claim["cases"] = [k for k in claim["cases"] if k <= "CASE-03"]
        write(self.v/"ledger.json", encode(self.ledger))

    def verify(self, expected):
        (self.v / "ledger.json").write_bytes(encode(self.ledger))
        report, doc = generate(self.work, 45)
        publish(self.work, report, doc)
        self.assertEqual(report["status"], expected, report["checks"])
        self.assertEqual(existing(self.work)["status"], expected)
        return report

    def manual(self):
        self.ledger["probes"]=[dict(id="PROBE-01",kind="transfer",rule="RULE-02",case="CASE-UI")]
        plan = read_json(self.work / "plan.json")
        plan["summary_cases"] = ["CASE-UI"]
        write(self.work / "plan.json", encode(plan))
        self.ac.pop("examples")
        self.ac.pop("mutations")
        self.ac.update(case_id="CASE-UI",risk="未顯示")
        for c in self.ledger["claims"]:
            c.update(cases=["CASE-UI"],risk="standard")
        self.ac.pop("role")
        self.ac.pop("check")
        self.ac.update(transfer=False, manual="在測試機驗收畫面並保存報告")

    def assert_status_unverified(self):
        command = [sys.executable, "-I", "-B", str(ROOT / "scripts" / "bootstrap.py"),
                   "--status", str(self.work)]
        proc = subprocess.run(command, capture_output=True)
        self.assertEqual(proc.returncode, 2, proc)
        self.assertTrue(proc.stdout.startswith(b"UNVERIFIED"), proc)


class Work(WorkFixture):
    def test_real_engines_and_document(self):
        report = self.verify("VERIFIED")
        rows = {r["engine"]: r for r in report["checks"]}
        self.assertEqual(set(rows), {"reconcile", "z3", "hypothesis", "crosshair","contract","mutation","semantics","architecture"})
        self.assertTrue(all(r["status"] == "PASS" for r in rows.values()))
        self.assertEqual(rows["crosshair"]["detail"].count("Confirmed over all paths."), 2)
        doc = (self.work / "development-spec.md").read_text("utf-8")
        self.assertIn(report["subject"], doc)
        self.assertIn(self.ac["basis"], doc)
        self.assertIn(self.ledger["design"], doc)
        command = next(s for s in doc.splitlines() if " -I -B " in s)
        args = shlex.split(command)
        self.assertEqual((self.work.parents[2] / args[3]).resolve(), ROOT / "scripts" / "bootstrap.py")
        self.assertEqual((self.work.parents[2] / args[-1]).resolve(), self.work)
        self.assertEqual(read_json(self.v / "counterexamples.json")["failures"], [])
        self.model.write_text("def transfer(): pass\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            existing(self.work)

    def test_wrong_target_fails_generated_inputs_and_symbolic_execution(self):
        # Every fixed example has b == 1. Both engines must catch untested b values.
        broken = self.model.read_text("utf-8")
        broken = broken.replace("return [a - n, b + n]", "return [a - n, b + n + (b != 1)]")
        self.model.write_text(broken, encoding="utf-8")
        self.verify("FAILED")
        errors = read_json(self.v / "counterexamples.json")["failures"]
        self.assertEqual({r["engine"] for r in errors}, {"hypothesis", "crosshair"}, errors)

    def test_repeated_transfer_balanced_per_transaction_and_unit(self):
        self.assertTrue(balance([("T1", "kg", "A", -2), ("T1", "kg", "B", 2)]))
        for key in [("T2", "kg", "B"), ("T1", "件", "B"), ("T1", "kg", "A")]:
            with self.subTest(key=key), self.assertRaises(AssertionError):
                balance([("T1", "kg", "A", -2), (*key, 2)])

    def test_nested_json_values_require_matching_types(self):
        for value in (True, False, 1, 0, 1.0, 0.0, "1", None):
            left = {"v":[value]}
            self.assertTrue(equal(left, deepcopy(left)))
            for other in (True, False, 1, 0, 1.0, 0.0, "1", None):
                if type(value) is not type(other) or value != other:
                    with self.subTest(value=value, other=other):
                        self.assertFalse(equal(left, {"v":[other]}))

    def test_unbalanced_generated_postings_fail(self):
        path = self.v / "test_properties.py"
        path.write_text(path.read_text("utf-8").replace("if delta:", "if delta > 0:"), encoding="utf-8")
        row, = run_engine("hypothesis", self.v, [self.ac], 30)
        self.assertEqual(row["status"], "FAILED", row)

    def test_reconcile_both_directions(self):
        for key, value in [("requirements", []), ("acceptance", []),
                           ("requirements", self.ledger["requirements"] * 2),
                           ("acceptance", self.ledger["acceptance"] * 2)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                reconcile({**self.ledger, key: value})
        self.ac["req"] = ["REQ-1"]
        self.verify("FAILED")
        self.ac["req"] = ["REQ-1", "REQ-2", "unknown"]
        self.verify("FAILED")

    def test_refactor_compares_the_old_function(self):
        self.ledger["kind"] = "refactor"
        self.ac["role"] = "preserve"
        original = self.model.read_text("utf-8")
        self.model.write_text(original + "\ndef old_transfer(a, b, n):\n"
                              "    return [a, b] if a < n else [a-n, b+n]\n", encoding="utf-8")
        self.verify("VERIFIED")
        self.model.write_text(original + "\ndef old_transfer(a, b, n):\n    return [a, b]\n",
                              encoding="utf-8")
        row, = run_engine("hypothesis", self.v, [self.ac], 30)
        self.assertEqual(row["status"], "FAILED")

    def test_bug_requires_reproduction_and_unchanged_behaviour(self):
        self.ledger["kind"] = "bugfix"
        self.ac.update(check="full", role="reproduce", transfer=False,
                       examples=[dict(args=[10], before=True, expect=False)])
        with self.assertRaises(ValueError):
            reconcile(self.ledger)
        other = deepcopy(self.ac)
        other.update(id="AC-2", role="preserve", check="available", examples=[dict(args=[9], expect=True)])
        self.ledger["acceptance"].append(other)
        self.ledger["rules"][2]["claims"]=["CLAIM-1","CLAIM-2"]
        self.ledger["probes"]=[dict(id="PROBE-01",kind="transfer",rule="RULE-02",case="CASE-2")]
        plan = read_json(self.work / "plan.json")
        plan["summary_cases"] = ["CASE-1","CASE-2"]
        plan["architecture"]["relationships"][0]["claims"] = ["CLAIM-1","CLAIM-2"]
        write(self.work / "plan.json", encode(plan))
        self.ledger["claims"].clear()
        design = self.ledger["development"]["backend"][0]
        design["ac"].append("AC-2")
        for i,ac in enumerate(self.ledger["acceptance"],1):
            case = f"CASE-{i}"
            ac["examples"][0].update(id=case,risk="錯誤布林")
            ac["mutations"]=[dict(id=f"MUT-{i}",risk="布林相反",function=f"flipped_{i}")]
            self.ledger["claims"].append(dict(id=f"CLAIM-{i}",ac=ac["id"],req=ac["req"],cases=[case],
                when="呼叫",then=ac["then"],method="比較布林",risk="standard",forbidden="修改"))
        design["bindings"]={k:v if isinstance(v,dict) else ["CLAIM-1","CLAIM-2"]
                            for k,v in design["bindings"].items()}
        write(self.v/"mutants.py",b"def flipped_1(n):return True\ndef flipped_2(n):return False\n")
        self.model.write_text('''
def full(n: int) -> bool:
    """pre: n == 10
    post: __return__ == False
    """
    return n < 10

def available(n: int) -> bool:
    """pre: 0 <= n < 10
    post: __return__ == True
    """
    return n < 10

def old_full(n: int) -> bool:
    return n <= 10

old_available = old_full
''', encoding="utf-8")
        (self.v / "constraints.py").write_text('''
from z3 import Int, And, Not
n = Int("n")
def full():
    return {"limit": (n == 10, Not(n < 10))}
def available():
    return {"space": (And(0 <= n, n < 10), n < 10)}
''', encoding="utf-8")
        (self.v / "test_properties.py").write_text('''
from hypothesis import strategies as st
def inputs_full(): return st.just((10,))
def inputs_available(): return st.tuples(st.integers(0, 9))
def expected_full(n): return False
def expected_available(n): return True
''', encoding="utf-8")
        self.verify("VERIFIED")
        self.model.write_text(self.model.read_text("utf-8").replace("n <= 10", "n < 10"), encoding="utf-8")
        wrong, stable = run_engine("hypothesis", self.v, self.ledger["acceptance"], 30)
        self.assertEqual([wrong["status"], stable["status"]], ["FAILED", "PASS"])

    def test_z3_conflict_is_not_vacuous_proof(self):
        import z3
        from types import SimpleNamespace

        n = z3.Int("n")
        for domain, claim in [(z3.And(n < 1, n > 2), n == n), (n > 0, n > 5)]:
            module = SimpleNamespace(transfer=lambda: {"obligation": (domain, claim)})
            self.assertEqual(check_model.solve(self.ac, module)[0], "FAILED")
        with patch.object(z3, "Solver") as solver:
            solver.return_value.check.return_value = z3.unknown
            self.assertEqual(check_model.solve(self.ac, module)[0], "UNVERIFIED")

    def test_crosshair_missing_checks_are_not_success(self):
        self.model.write_text("def transfer(n: int):\n    return n\n", encoding="utf-8")
        row, = run_engine("crosshair", self.v, [self.ac], 30)
        self.assertEqual(row["status"], "UNVERIFIED", row)

    def test_crosshair_partial_coverage_and_exit_zero(self):
        for msg in ("", "Unable to meet precondition.", "Not confirmed.", "Confirmed over all paths."):
            out = f"{self.model}:7: info: {msg}\n"
            proc = subprocess.CompletedProcess([], 0, stdout=out, stderr="")
            row, = crosshair_rows([self.ac], self.model, proc)
            self.assertEqual(row["status"], "UNVERIFIED", msg)

    def test_engine_timeouts_do_not_pass(self):
        with patch("engines.subprocess.run", side_effect=subprocess.TimeoutExpired("test", 1)):
            self.verify("UNVERIFIED")

    def test_missing_receipts_do_not_pass(self):
        with patch("verify.run_engine", return_value=[]):
            self.verify("UNVERIFIED")

    def test_status_rechecks_the_receipts(self):
        self.manual()
        report = self.verify("UNVERIFIED")
        report["status"] = "VERIFIED"
        report["checks"] = [report["checks"][0]]
        (self.v / "results.json").write_bytes(encode(report))
        with self.assertRaises(ValueError):
            existing(self.work)

    def test_decisions_and_evidence_resume(self):
        self.manual()
        self.ledger["questions"]=[question("滿額時應顯示什麼？")]
        self.verify("WAITING_DECISION")
        self.ledger["questions"] = []
        report = self.verify("UNVERIFIED")
        evidence = self.work / "observation.txt"
        evidence.write_text("observed", encoding="utf-8")
        item = {"file": evidence.name, "sha256": file_hash(evidence), "subject": report["subject"],
                "by": "tester", "observed": "observed", "result": "fail"}
        receipt = self.v / "evidence.json"
        receipt.write_bytes(encode({"AC-1": item}))
        self.verify("FAILED")
        item["result"] = "pass"
        receipt.write_bytes(encode({"AC-1": item}))
        self.verify("VERIFIED")
        self.ledger["requirements"][0]["text"] += "（修訂）"
        self.verify("UNVERIFIED")
        evidence.write_text("different", encoding="utf-8")
        with self.assertRaises(ValueError):
            existing(self.work)

    def test_manual_edits_are_not_overwritten(self):
        self.manual()
        self.verify("UNVERIFIED")
        dest = self.work / "development-spec.md"
        dest.write_text("human edit", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.verify("UNVERIFIED")
        self.assertEqual(dest.read_text("utf-8"), "human edit")

    def test_cli_invalidates_changed_source(self):
        self.manual()
        source = self.work / "source.txt"
        source.write_text("a", encoding="utf-8")
        self.ledger["sources"].append(source.name)
        self.ledger["questions"]=[question("決議？")]
        self.verify("WAITING_DECISION")
        command = [sys.executable, "-B", str(ROOT / "scripts" / "bootstrap.py"), "--status", str(self.work)]
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 3)
        self.assertFalse((self.work.parents[2] / ".verify-requirements").exists())
        source.write_text("b", encoding="utf-8")
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)


class PublishedEvidence(WorkFixture):
    def test_automated_failure_cannot_be_promoted_by_editing_results(self):
        for failing in ("z3", "hypothesis", "crosshair"):
            def run(engine, directory, cases, timeout):
                if engine=="mutation":
                    return run_engine(engine,directory,cases,timeout)
                status = "FAILED" if engine == failing else "PASS"
                return [dict(id=self.ac["id"], engine=engine, status=status, detail="sample")]

            with self.subTest(failing=failing), patch("verify.run_engine", side_effect=run):
                report = self.verify("FAILED")
                row, = [r for r in report["checks"] if r["engine"] == failing]
                row["status"] = "PASS"
                report["status"] = "VERIFIED"
                path = self.v / "results.json"
                path.write_bytes(encode(report))
                self.assert_status_unverified()
                self.assertEqual(path.read_bytes(), encode(report))

    def test_rehashing_an_inconsistent_artifact_does_not_make_it_valid(self):
        self.manual()
        report = self.verify("UNVERIFIED")
        spec = self.work / "development-spec.md"
        examples = self.v / "counterexamples.json"
        for path, field, contents in [
            (spec, "document_sha256", spec.read_bytes().replace(b"UNVERIFIED", b"VERIFIED")),
            (examples, "counterexamples_sha256", encode(dict(subject="other", failures=[]))),
            (examples, "counterexamples_sha256", encode(dict(subject=report["subject"], failures=[{}]))),
        ]:
            original = path.read_bytes()
            self.assertNotEqual(contents, original)
            with self.subTest(path=path.name, contents=contents[:48]):
                path.write_bytes(contents)
                altered = {**report, field: generated_hash(contents)}
                (self.v / "results.json").write_bytes(encode(altered))
                with self.assertRaises(ValueError):
                    existing(self.work)
            path.write_bytes(original)

    def test_suppressed_counterexample_is_detected_even_with_matching_hash(self):
        rules = self.v / "constraints.py"
        rules.write_text(rules.read_text("utf8").replace("left + right == a + b", "left + right != a + b"),
                         encoding="utf8")
        report = self.verify("FAILED")
        path = self.v / "counterexamples.json"
        examples = read_json(path)
        self.assertEqual([r["engine"] for r in examples["failures"]], ["z3"])
        examples["failures"].clear()
        path.write_bytes(encode(examples))
        report["counterexamples_sha256"] = generated_hash(path.read_bytes())
        (self.v / "results.json").write_bytes(encode(report))
        self.assert_status_unverified()

    def test_saved_rerun_command_is_independent_of_status_installation(self):
        self.manual()
        self.ledger["questions"]=[question("what limit?")]
        report = self.verify("WAITING_DECISION")
        doc = (self.work / "development-spec.md").read_text("utf-8")
        self.assertEqual(report.get("rerun_command"), next(s for s in doc.splitlines() if " -I -B " in s))
        copy = self.work.parents[2] / "second installation"
        shutil.copytree(ROOT / "scripts", copy / "scripts")
        shutil.copytree(ROOT / "assets", copy / "assets")
        proc = subprocess.run([sys.executable, "-I", "-B", str(copy / "scripts" / "bootstrap.py"),
                               "--status", str(self.work)], capture_output=True)
        self.assertEqual(proc.returncode, 3, proc)
        self.assertIn(report["subject"].encode(), proc.stdout)
        report.pop("rerun_command")
        (self.v / "results.json").write_bytes(encode(report))
        self.assert_status_unverified()

    def test_reconciliation_failure_includes_verifier_fingerprint(self):
        scripts = self.work.parents[2] / "scripts"
        shutil.copytree(ROOT / "scripts", scripts)
        validator = scripts / "reconcile.py"
        with patch("verify.HERE", scripts):
            for data in (b"{invalid json", encode({**self.ledger, "requirements": []})):
                with self.subTest(data=data[:24]):
                    (self.v / "ledger.json").write_bytes(data)
                    report, doc = generate(self.work, 45)
                    publish(self.work, report, doc)
                    self.assertEqual(existing(self.work)["status"], "FAILED")
                    validator.write_bytes(validator.read_bytes() + b"\n# updated\n")
                    with self.assertRaisesRegex(ValueError, "reconcile.py"):
                        existing(self.work)

    def test_old_reconciliation_failure_must_still_apply(self):
        with patch("verify.reconcile", side_effect=ValueError("old rule")):
            self.verify("FAILED")
        with patch("verify.reconcile", side_effect=ValueError("different rule")), self.assertRaises(ValueError):
            existing(self.work)
        self.assert_status_unverified()


class ModelIsolation(WorkFixture):
    def test_implicit_contract_allowed_for_baseline_and_helper_only(self):
        self.ledger["kind"] = "refactor"
        self.ac["role"] = "preserve"
        with self.model.open("a", encoding="utf-8") as out:
            out.write('''
def old_transfer(a: int, b: int, n: int) -> list[int]:
    """pre: a >= 0 and b >= 0 and n > 0"""
    return [a, b] if a < n else [a-n, b+n]

def helper(n: int) -> int:
    """pre: n >= 0"""
    return n + 1
''')
        report = self.verify("VERIFIED")
        row, = [r for r in report["checks"] if r["engine"] == "crosshair"]
        self.assertIn("old_transfer", row["detail"])
        self.ac["check"] = "helper"
        row, = run_engine("crosshair", self.v, [self.ac], 45)
        self.assertEqual(row["status"], "UNVERIFIED", row)

    def test_implicit_contract_needs_one_confirmation_on_definition(self):
        self.model.write_text('''def transfer(n: int) -> int:
    """post: __return__ == n"""
    return n
def old_transfer(n: int) -> int:
    """pre: n >= 0"""
    return n
''', encoding="utf-8")
        ok = "info: Confirmed over all paths."
        for expected, replies in [
            ("PASS", [(4, ok)]), ("UNVERIFIED", []), ("UNVERIFIED", [(5, ok)]),
            ("UNVERIFIED", [(4, ok), (4, ok)]),
            ("UNVERIFIED", [(5, "info: Unable to meet precondition.")]),
            ("UNVERIFIED", [(4, "info: Not confirmed.")]),
            ("FAILED", [(6, "error: unexpected error")]),
        ]:
            with self.subTest(replies=replies):
                stdout = "".join(f"{self.model}:{n}: {msg}\n" for n, msg in [(2, ok), *replies])
                proc = subprocess.CompletedProcess([], int(expected == "FAILED"), stdout=stdout, stderr="")
                row, = crosshair_rows([self.ac], self.model, proc)
                self.assertEqual(row["status"], expected, row)

    def test_case_helpers_can_share_verifier_module_names(self):
        props = self.v / "test_properties.py"
        source = props.read_text("utf-8")
        start, end = source.index("def expected_transfer"), source.index("def postings_transfer")
        (self.v / "report.py").write_text(source[start:end], encoding="utf-8")
        props.write_text(source[:start] + "from report import expected_transfer\n" + source[end:],
                         encoding="utf-8")
        local = self.v / "reconcile.py"
        constraints = self.v / "constraints.py"
        local.write_bytes(constraints.read_bytes())
        constraints.write_text("from reconcile import transfer\n", encoding="utf-8")
        self.verify("VERIFIED")
        local.write_bytes(b"raise RuntimeError('must never be imported by --status')\n")
        with self.assertRaisesRegex(ValueError, "reconcile.py"):
            existing(self.work)


class Integrity(WorkFixture):
    def test_unreachable_baseline_contract_blocks_verification(self):
        self.ledger["kind"] = "refactor"
        self.ac["role"] = "preserve"
        with self.model.open("a", encoding="utf-8") as out:
            out.write('''
def old_transfer(a: int, b: int, n: int) -> list[int]:
    """
    pre: a < 0 and a >= 0
    post: __return__[0] >= 0
    """
    return [a, b] if a < n else [a-n, b+n]
''')
        report = self.verify("UNVERIFIED")
        self.assertTrue(any("old_transfer" in r["detail"] and r["status"] == "UNVERIFIED"
                            for r in report["checks"]), report["checks"])

    def test_crosshair_requires_each_post_line_exactly_once_including_helpers(self):
        with self.model.open("a", encoding="utf-8") as out:
            out.write('\ndef helper(n: int) -> int:\n    """post: __return__ == n"""\n    return n\n')
        lines = self.model.read_text("utf-8").splitlines()
        first, second, helper = [i for i, line in enumerate(lines, 1) if "post:" in line]
        success = "info: Confirmed over all paths."
        for expected, entries in [
            ("PASS", [(first, success), (second, success), (helper, success)]),
            ("UNVERIFIED", [(first, success), (second, success)]),
            ("UNVERIFIED", [(first-1, success), (second, success), (helper, success)]),
            ("UNVERIFIED", [(first, success), (first, success), (helper, success)]),
            ("UNVERIFIED", [(first, success), (second, success), (helper, "info: Not confirmed.")]),
            ("FAILED", [(first, success), (second, success), (helper, "error: false")]),
        ]:
            with self.subTest(entries=entries):
                stdout = "".join(f"{self.model}:{n}: {message}\n" for n, message in entries)
                proc = subprocess.CompletedProcess([], int(expected == "FAILED"), stdout=stdout, stderr="")
                rows = crosshair_rows([self.ac], self.model, proc)
                statuses = {row["status"] for row in rows}
                self.assertEqual(max(statuses, key=("PASS", "UNVERIFIED", "FAILED").index), expected)
                if expected == "PASS":
                    rest = [dict(id=name, engine=engine, status="PASS", detail="ok")
                            for name, engine in (("ledger", "reconcile"), ("AC-1", "z3"), ("AC-1", "hypothesis"))]
                    rest.append(dict(id="semantics",engine="semantics",detail="checked",status="PASS"))
                    rest.extend(dict(id=k,engine="contract",status="PASS",detail="verified")
                                for k in ("FE-1","BE-1","DB-1"))
                    import architecture
                    rest.extend(architecture.checks(read_json(self.work / "plan.json"), self.ledger))
                    rest.extend(run_engine("mutation",self.v,self.ac["mutations"],30))
                    self.assertEqual(outcome(rest + rows, self.ledger), "VERIFIED")

    def test_same_timestamp_and_length_cannot_reuse_cached_model(self):
        cached = Path(py_compile.compile(str(self.model), doraise=True,
                                         invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP))
        original = self.model.stat()
        before = cached.read_bytes()
        source = self.model.read_bytes().replace(b"return [a - n, b + n]", b"return [a - n, b - n]")
        self.assertEqual(len(source), original.st_size)
        self.model.write_bytes(source)
        os.utime(self.model, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.verify("FAILED")
        failures = read_json(self.v / "counterexamples.json")["failures"]
        self.assertEqual({r["engine"] for r in failures}, {"hypothesis", "crosshair"})
        self.assertEqual(cached.read_bytes(), before)

    def test_local_helper_changes_invalidate_receipts(self):
        folder = self.v / "oracle"
        folder.mkdir()
        (folder / "__init__.py").touch()
        module = folder / "calc.py"
        oracle = self.v / "test_properties.py"
        text = oracle.read_text("utf-8")
        start, end = text.index("def expected_transfer"), text.index("def postings_transfer")
        original = text[start:end].encode()
        module.write_bytes(original)
        oracle.write_text(text[:start] + "from oracle.calc import expected_transfer\n" + text[end:],
                          encoding="utf-8")
        self.verify("VERIFIED")
        extra = self.v / "added.py"
        extra.touch()
        with self.assertRaises(ValueError):
            existing(self.work)
        extra.unlink()
        renamed = module.rename(folder / "renamed.py")
        with self.assertRaises(ValueError):
            existing(self.work)
        renamed.unlink()
        with self.assertRaises(ValueError):
            existing(self.work)
        module.write_bytes(original.replace(b"remaining = a - n", b"remaining = 99"))
        with self.assertRaises(ValueError):
            existing(self.work)
        row, = run_engine("hypothesis", self.v, [self.ac], 30)
        self.assertEqual(row["status"], "FAILED")

    def test_nested_helper_cannot_be_hidden_by_a_source_with_the_same_name(self):
        self.manual()
        (self.work / "rule.py").write_bytes(b"limit = 1\n")
        self.ledger["sources"].append("rule.py")
        helper = self.v / "source" / "rule.py"
        helper.parent.mkdir()
        helper.write_bytes(b"limit = 1\n")
        self.verify("UNVERIFIED")
        helper.write_bytes(b"limit = 2\n")
        with self.assertRaisesRegex(ValueError, r"verification/source/rule\.py"):
            existing(self.work)

    def test_status_recomputes_forged_manual_pass_and_rejects_duplicates(self):
        self.manual()
        report = self.verify("UNVERIFIED")
        manual = next(row for row in report["checks"] if row["engine"] == "manual")
        manual["status"] = "PASS"
        report["status"] = "VERIFIED"
        path = self.v / "results.json"
        path.write_bytes(encode(report))
        with self.assertRaises(ValueError):
            existing(self.work)
        self.assert_status_unverified()
        self.assertEqual(path.read_bytes(), encode(report))
        manual["status"] = "UNVERIFIED"
        report["status"] = "UNVERIFIED"
        report["checks"].append(manual)
        path.write_bytes(encode(report))
        with self.assertRaises(ValueError):
            existing(self.work)

    def test_shrunk_baseline_exception_survives_publication(self):
        self.ledger["kind"] = "refactor"
        self.ac["role"] = "preserve"
        with self.model.open("a", encoding="utf-8") as out:
            out.write('''
def old_transfer(a, b, n):
    if a == 0:
        raise ValueError("zero balance")
    return [a, b] if a < n else [a-n, b+n]
''')
        self.verify("FAILED")
        failure, = read_json(self.v / "counterexamples.json")["failures"]
        self.assertEqual((failure["id"], failure["engine"]), ("AC-1", "hypothesis"))
        self.assertEqual(failure["counterexample"]["args"], [0, 0, 1])
        self.assertEqual(failure["counterexample"]["function"], "old_transfer")
        self.assertEqual(failure["counterexample"]["exception_type"], "ValueError")
        self.assertEqual(failure["counterexample"]["message"], "zero balance")
        notes = failure["counterexample"]["notes"]
        self.assertTrue(any("property_test(" in note and "args=" in note for note in notes), notes)
        self.assertTrue(all(note in failure["detail"] for note in notes))

    def test_model_exception_is_a_failure_but_strategy_error_is_not(self):
        original = self.model.read_bytes()
        self.model.write_bytes(original.replace(b"if n > a:", b"if a == 5: raise ArithmeticError('invalid')\n    if n > a:"))
        row, = run_engine("hypothesis", self.v, [self.ac], 30)
        self.assertEqual(row["status"], "FAILED", row)
        self.assertEqual(row["counterexample"]["args"], [5, 1, 3])
        self.model.write_bytes(original)
        for kind in ("ValueError", "AssertionError"):
            with self.subTest(kind=kind):
                with (self.v / "test_properties.py").open("a", encoding="utf-8") as out:
                    out.write(f"\ndef inputs_transfer():\n    raise {kind}('no strategy')\n")
                row, = run_engine("hypothesis", self.v, [self.ac], 30)
                self.assertEqual(row["status"], "UNVERIFIED", row)
                self.assertIn("no strategy", row["detail"])
                self.assertNotIn("counterexample", row)

    def test_checkout_crlf_is_not_a_human_edit(self):
        self.manual()
        self.verify("UNVERIFIED")
        spec = self.work / "development-spec.md"
        for path in (spec, self.v / "counterexamples.json"):
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(existing(self.work)["status"], "UNVERIFIED")
        self.verify("UNVERIFIED")
        spec.write_bytes(spec.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            self.verify("UNVERIFIED")

    def interrupt(self, name):
        def fault(path, data):
            if path.name == name:
                raise OSError("simulated full disk")
            write(path, data)

        with patch("verify.write", side_effect=fault), self.assertRaisesRegex(OSError, "full disk"):
            self.verify("UNVERIFIED")
        pending = self.v / ".publish-pending.json"
        self.assertTrue(pending.exists())
        with self.assertRaises(ValueError):
            existing(self.work)
        self.assertTrue(pending.exists())

    def test_first_publication_and_revisions_recover_after_each_write_failure(self):
        self.manual()
        original = self.work
        parent = self.work.parent
        for name in ("counterexamples.json", "development-spec.md", "results.json"):
            self.work = parent / name
            self.v = self.work / "verification"
            self.v.mkdir(parents=True)
            for path in ("plan.json","request.json","verification/language-base.json"):
                shutil.copyfile(original/path,self.work/path)
            for revision in (1, 2):
                with self.subTest(name=name, revision=revision):
                    self.ledger["goal"] = f"version {revision}"
                    self.interrupt(name)
                    self.verify("UNVERIFIED")
                    self.assertFalse((self.v / ".publish-pending.json").exists())

    def test_interruption_after_all_writes_still_requires_recovery(self):
        self.manual()
        self.ledger["questions"]=[question("決議？")]
        pending = self.v / ".publish-pending.json"
        unlink = Path.unlink

        def fault(path, *args, **kwargs):
            if path == pending:
                raise PermissionError("marker locked")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", fault), self.assertRaisesRegex(PermissionError, "marker locked"):
            self.verify("WAITING_DECISION")
        marker = pending.read_bytes()
        self.assert_status_unverified()
        self.assertEqual(pending.read_bytes(), marker)
        self.verify("WAITING_DECISION")
        self.assertFalse(pending.exists())

    def test_interrupted_retry_does_not_overwrite_human_changes(self):
        self.manual()
        self.verify("UNVERIFIED")
        self.ledger["goal"] = "new revision"
        self.interrupt("results.json")
        spec = self.work / "development-spec.md"
        spec.write_bytes(b"user changes")
        with self.assertRaises(ValueError):
            self.verify("UNVERIFIED")
        self.assertEqual(spec.read_bytes(), b"user changes")

    def test_rerun_preserves_timeout(self):
        self.manual()
        (self.v / "ledger.json").write_bytes(encode(self.ledger))
        report, doc = generate(self.work, 207)
        args = shlex.split(next(s for s in doc.decode().splitlines() if " -I -B " in s))
        self.assertEqual(args[args.index("--timeout") + 1], str(report["timeout_seconds"]))
        self.assertEqual(args[-1], ".harness/specs/" + self.work.name)

    def test_rerun_for_custom_work_uses_system_launcher(self):
        self.manual()
        work = self.work.parents[2] / "custom work"
        directory = work / "verification"
        directory.mkdir(parents=True)
        for file in ("request.json","plan.json","verification/language-base.json"):
            shutil.copyfile(self.work/file, work/file)
        (directory / "ledger.json").write_bytes(encode(self.ledger))
        python = ".verify-requirements/.venv/bin/python"
        with patch("sys.executable", str(Path.cwd() / python)):
            command = rerun_command(work, 150)
        args = shlex.split(command)
        self.assertEqual(args[0], "python" if os.name == "nt" else "python3")
        self.assertEqual(args[-3:], ["--timeout", "150", work.as_posix()])


if __name__ == "__main__":
    unittest.main()
