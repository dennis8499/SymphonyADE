"""Regression cases for locale-independent, per-CASE product evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from delivery import evaluate, run_product
from product_results import confirm
from workspace import validate_command


def rotation_check():
    return dict(kind="auto", argv=["dotnet","test","--logger","trx","--results-directory","{results}"],
                report="trx", minimum=37, cases=["CASE-01","CASE-02"],
                case_tests={"CASE-01":["Sdk.Prepared"], "CASE-02":["Sdk.Activate"]})


def trx(results, total=None):
    rows = "".join(f'<UnitTestResult testName="{name}" outcome="{outcome}"/>'
                   for name, outcome in results)
    passed = sum(v == "Passed" for _, v in results)
    return ('<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010">'
            f'<Results>{rows}</Results><ResultSummary outcome="Completed">'
            f'<Counters total="{len(results) if total is None else total}" passed="{passed}" />'
            '</ResultSummary></TestRun>').encode()


class ProductEvidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.check = rotation_check()
        self.old = [(f"Old.test{i}", "Passed") for i in range(37)]
        self.new = self.old + [("Sdk.Prepared","Passed"), ("Sdk.Activate","Passed")]

    def run_trx(self, reports, code=0, baseline=False, lang="zh"):
        def produce(args, **kwargs):
            directory = Path(args[args.index("--results-directory")+1])
            self.assertTrue(directory.is_dir())
            self.assertFalse(list(directory.iterdir()))
            for i, report in enumerate(reports):
                (directory/f"report{i}.trx").write_bytes(report)
            message = "已通過！總計 37" if lang == "zh" else "Passed! Total: 37"
            return subprocess.CompletedProcess(args,code,message.encode(),b"")
        with patch("delivery.subprocess.run",side_effect=produce):
            return run_product(self.check,self.root,baseline=baseline)

    def test_original_37_tests_and_count_only_are_not_case_evidence(self):
        check = dict(self.check,count=r"總計:\s*(\d+)",success="已通過!",report="unittest")
        self.assertNotEqual(evaluate(check,"已通過! 總計: 37",0)[0],"PASS")
        self.assertNotEqual(self.run_trx([trx(self.old)])["result"],"PASS")
        self.assertNotEqual(self.run_trx([trx(self.new[:-1])])["result"],"PASS")
        self.assertNotEqual(self.run_trx([trx(self.new)],code=1)["result"],"PASS")

    def test_unittest_verbose_method_descriptions_and_outcomes(self):
        name = "tiny_suite.Profile.test_limit"
        quote = 'self.assertEqual(1, 2, "wrong limit")'
        check = dict(argv=["{python}", "-m", "unittest", "tiny_suite", "-v"], report="unittest",
                     cases=["CASE-1"], case_tests={"CASE-1":[name]}, minimum=1,
                     count=r"Ran (\d+) tests?", success=r"(?m)^OK\s*$",
                     assertions=[dict(path="tiny_suite.py", quote=quote, tests=[name],
                                      failure="wrong limit", claims=["CLAIM-1"])])
        fault = dict(test=name, message="wrong limit", claim="CLAIM-1")
        for description, statement, expected in (
                ("", "self.assertEqual(1, 1)", "Passed"),
                ('"""A valid limit."""', "self.assertEqual(1, 1)", "Passed"),
                ('"""Limit (inclusive)"""', "self.assertEqual(1, 1)", "Passed"),
                ('"""A bad limit."""', quote, "Failed"),
                ('"""No result."""', 'self.skipTest("disabled")', "NotExecuted"),
                ('"""No result."""', 'raise ValueError("wrong limit")', "Error")):
            with self.subTest(description=description, expected=expected):
                (self.root/"tiny_suite.py").write_text(
                    "import unittest\nclass Profile(unittest.TestCase):\n    def test_limit(self):\n"
                    f"        {description}\n        {statement}\n", encoding="utf-8")
                info = run_product(check, self.root, fault=fault)
                self.assertEqual(info["case_results"], {"CASE-1":{name:expected}})
                self.assertEqual(info["count"], 1)
                self.assertEqual(info["result"], "PASS" if expected == "Passed" else "FAILED")
                self.assertEqual(info["detected"], expected == "Failed")

    def test_unittest_description_cannot_steal_next_result(self):
        check = dict(report="unittest", cases=["CASE-1"], case_tests={"CASE-1":["app.C.test_a"]},
                     count=r"Ran (\d+) tests?", success=r"(?m)^OK\s*$")
        output = "test_a (app.C.test_a)\r\ntest_b (app.C.test_b) ... ok\r\nRan 1 test\r\nOK\r\n"
        self.assertEqual(evaluate(check, output, 0), ("FAILED", 1))

    def test_fresh_trx_per_run_english_chinese_multi_and_baseline(self):
        for lang in ("en","zh"):
            info = self.run_trx([trx(self.old), trx(self.new[-2:])],lang=lang)
            self.assertEqual(info["result"], "PASS", info)
            self.assertEqual(info["case_results"]["CASE-02"], {"Sdk.Activate":"Passed"})
            self.assertEqual(info["count"],39)
            self.assertTrue(info["report_sha256"])
            with self.assertRaises(ValueError):
                confirm(self.check, dict(info,case_results={}))
            with self.assertRaises(ValueError):
                confirm(self.check, dict(info,report_sha256=""))
        (self.root/"stale.trx").write_bytes(trx(self.new))
        self.assertEqual(self.run_trx([])["result"],"UNVERIFIED")
        self.check.pop("cases")
        self.check.pop("case_tests")
        self.check["kind"] = "local"
        validate_command(self.check, "baseline")
        self.assertTrue(self.run_trx([trx(self.old)],baseline=True)["observed"])

    def test_incomplete_failed_duplicate_and_malformed_trx_cannot_pass(self):
        for row in [("Sdk.Activate","NotExecuted"),("Sdk.Activate","Failed"),
                    ("Sdk.Activate","Unknown"),("Other","Passed")]:
            with self.subTest(row=row):
                self.assertNotEqual(self.run_trx([trx(self.new[:-1]+[row])])["result"],"PASS")
        for raw in [b"bad xml",trx(self.new,40),trx(self.new+[self.new[-1]]),
                    trx(self.new+[("Unrelated","NotExecuted")]),
                    trx(self.new).replace(b'outcome="Completed"',b'outcome="Failed"'),
                    trx(self.new).replace(b'<Counters',b'<Counters notExecuted="1"')]:
            self.assertNotEqual(self.run_trx([raw])["result"],"PASS")

    def test_mapping_and_report_must_be_complete(self):
        validate_command(self.check, "TEST-1")
        for value in [None,{},{"CASE-01":["Sdk.Activate"]},
                      {"CASE-01":["a"],"CASE-02":["a"]}, {"CASE-01":[],"CASE-02":["b"]}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_command(dict(self.check,case_tests=value), "TEST-1")
        with self.assertRaises(ValueError):
            validate_command(dict(self.check,argv=["dotnet","test"]), "TEST-1")

    def test_generic_project_adapter_has_to_emit_actual_names(self):
        cmd = "import sys,pathlib; pathlib.Path(sys.argv[1],'results.json').write_text(sys.argv[2])"
        data = [{"name":n,"outcome":value} for n,value in self.new]
        self.check.update(report="json",argv=["{python}","-c",cmd,"{results}",json.dumps(data)])
        validate_command(self.check,"TEST-1")
        self.assertEqual(run_product(self.check,self.root)["result"],"PASS")
        self.check["argv"][-1] = json.dumps(data[:-1])
        self.assertNotEqual(run_product(self.check,self.root)["result"],"PASS")
