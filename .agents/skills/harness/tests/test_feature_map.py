"""The plan declares what to measure. Only the current product run supplies values."""
import json
from pathlib import Path
import tempfile
import unittest

import test_workflow as tw
import delivery
import product_results
import runtime_evidence
import tracing

ASSETS = tw.ROOT / "assets"
METHOD = "test_stock.WarehouseTransfer.test_CASE_01"
SPEC = dict(test=METHOD, channel="庫存 | A", expected=2)
ADAPTER = '''
        if (a, b, n) == (5, 1, 3):
            import json, os
            from pathlib import Path
            datum = dict(test=self.id(), channel="庫存 | A", observed=actual[0])
            Path(os.environ["HARNESS_RUNTIME"]).write_text(json.dumps([datum]), encoding="utf8")
'''


class RuntimeEvidence(unittest.TestCase):
    def setUp(self):
        self.check = tw.read_json(ASSETS / "example-plan.json")["checks"][0]
        self.check["runtime"] = [SPEC.copy()]

    def test_mapping(self):
        for rows in ([], [SPEC, SPEC], [dict(SPEC, test="outside")], [dict(SPEC, channel=" ")],
                     [dict(SPEC, expected=1.0)], [dict(SPEC, expected="free text")], [dict(SPEC, extra=1)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                product_results.validate_mapping(dict(self.check, runtime=rows), "TEST-1")
        with self.assertRaises(ValueError):
            product_results.validate_mapping(dict(self.check, kind="human"), "TEST-1")

    def test_strict_results_and_no_unapproved_text(self):
        row = dict(test=METHOD, channel=SPEC["channel"], observed=2)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            file = directory / runtime_evidence.FILE
            for rows in ([], [row, row], [dict(row, test="different")], [dict(row, channel="other")],
                         [dict(row, body="private")], [dict(row, observed=None)], {"nested": row}):
                file.write_bytes(tw.encode(rows))
                with self.subTest(rows=rows), self.assertRaises(ValueError):
                    runtime_evidence.collect(self.check, directory, {})
            file.write_text('{"test":"A","test":"B"}')
            with self.assertRaisesRegex(ValueError, "無法讀取"):
                runtime_evidence.collect(self.check, directory, {})
            for value in (True, "PRIVATE"):
                self.check["runtime"][0]["expected"] = 1
                file.write_bytes(tw.encode([dict(row, observed=value)]))
                info = {}
                runtime_evidence.collect(self.check, directory, info)
                self.assertEqual(info["result"], "FAILED")
                self.assertNotIn("PRIVATE", json.dumps(info))
                with self.assertRaisesRegex(ValueError, "收據"):
                    runtime_evidence.confirm(self.check, info)

    def test_retry_evidence_does_not_leak_between_cases(self):
        path = ASSETS / "retry"
        plan, ledger = (tw.read_json(path / name) for name in ("plan.json", "ledger.json"))
        proof = delivery.run_product(plan["checks"][0], path)
        self.assertEqual(proof["result"], "PASS", proof)
        product_results.confirm(plan["checks"][0], proof)
        view = tracing.feature_map(ledger, plan, {"TEST-1": proof}, {"TEST-1": "evidence/example.json"})
        for key, balance, count in (("CASE-01", 8, 1), ("CASE-02", 11, 2)):
            test, = view[key]["evidence"]
            values = {v["channel"]: v["observed"] for v in test["observations"]}
            self.assertEqual((values["庫存結餘"], values["入庫次數"]), (balance, count))
            self.assertEqual(values["第二次交易編號"], count)
        proof["runtime"].pop()
        with self.assertRaisesRegex(ValueError, "收據"):
            product_results.confirm(plan["checks"][0], proof)

    def test_failed_assertion_keeps_actual_readings_and_cannot_pass(self):
        source = ASSETS / "retry"
        check, = tw.read_json(source / "plan.json")["checks"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "test_stock.py").write_bytes((source / "test_stock.py").read_bytes())
            product = (source / "stock.py").read_text("utf8").replace("if tx in seen:", "if False:")
            (path / "stock.py").write_text(product, encoding="utf8")
            result = delivery.run_product(check, path, fault=check["faults"][0])
            self.assertTrue(result["detected"])
            self.assertEqual(result["result"], "FAILED")
            reads = runtime_evidence.measurements(check, result)
            self.assertEqual(runtime_evidence.case_result(result["case_results"]["CASE-01"], reads), "FAILED")
            self.assertEqual(runtime_evidence.case_result(result["case_results"]["CASE-02"], reads), "PASS")
            balance = next(r for r in reads[check["faults"][0]["test"]] if r["channel"] == "庫存結餘")
            self.assertEqual((balance["expected"], balance["observed"]), (8, 11))

    def test_lifecycle_missing_wrong_correct_stale(self):
        f = tw.Case()
        f.setUp()
        self.addCleanup(f.doCleanups)
        f.plan["checks"][0]["runtime"] = self.check["runtime"]
        case = f.ledger["acceptance"][0]["examples"][0]
        case.update(feature="調撥", steps=["送出", "查詢庫存"])
        f.start()
        self.assertEqual(f.op("trace")["metrics"]["runtime"], [0, 1])
        f.code()
        result = f.op("test", only=None)
        self.assertEqual(result["missing"], ["TEST-1"])
        self.assertEqual(f.op("gate", target="verify")["exit_code"], 2)
        path = f.root / "test_stock.py"
        source = tw.TEST_SOURCE.replace("        self.assertEqual(sum", ADAPTER + "        self.assertEqual(sum")
        path.write_bytes(source.replace("observed=actual[0]", "observed=99").encode())
        failed = f.op("test", only=None)
        self.assertEqual(failed["failed"], ["TEST-1"])
        self.assertEqual(f.op("gate", target="verify")["exit_code"], 1)
        self.assertEqual(f.op("summary")["checks"]["TEST-1"]["cases"]["CASE-01"], "FAILED")
        self.assertIn("99（預期 2）", tracing.markdown(f.op("trace")))
        path.write_bytes(source.encode())
        f.op("test", only=None, stage="green")
        self.assertEqual(f.op("trace")["metrics"]["runtime"], [0, 1])
        tested = f.op("test", only=None)
        view = f.op("review-template")["feature_map"]
        trace = f.op("trace")
        self.assertEqual(trace["feature_map"], view)
        self.assertEqual(trace["metrics"]["runtime"], [1, 1])
        self.assertEqual(view["CASE-01"]["steps"], case["steps"])
        self.assertEqual(view["CASE-01"]["evidence"][0]["receipt"], tested["runs"]["TEST-1"]["final"]["proof"])
        self.assertEqual(view["CASE-02"]["evidence"][0]["observations"], [])
        self.assertEqual(f.op("gate", target="verify")["exit_code"], 0)
        f.review(tested, True)
        self.assertEqual(f.op("accept")["state"], "ACCEPTED")
        saved = (f.work / "TRACEABILITY.md").read_text("utf8")
        self.assertIn("使用者功能地圖", saved)
        self.assertIn(r"庫存 \| A 2 PASS", saved)
        self.assertIn("送出 → 查詢庫存", saved)
        path.write_bytes(source.encode() + b"\n")
        current = f.op("trace")
        self.assertEqual(current["metrics"]["runtime"], [0, 1])
        self.assertIsNone(current["feature_map"]["CASE-01"]["evidence"][0]["receipt"])
        self.assertNotEqual(f.op("gate", target="accept")["exit_code"], 0)
