"""C1–C4 coverage and failure paths on disposable examples."""
from copy import deepcopy
import unittest

import test_workflow as tw
import architecture
from review_fixtures import example_map
from verify import existing


class Architecture(unittest.TestCase):
    def setUp(self):
        folder = tw.ROOT/"assets"/"member"
        self.plan = tw.read_json(folder/"plan.json")
        self.ledger = tw.read_json(folder/"ledger.json")

    def test_projection_is_derived_from_endpoints(self):
        arch = self.plan["architecture"]
        c1 = "\n".join(architecture.project(arch,1))
        c2 = "\n".join(architecture.project(arch,2))
        c3 = "\n".join(architecture.project(arch,3,"CTR-1"))
        self.assertIn("修改本人顯示名稱",c1)
        self.assertNotIn("SQLite",c1)
        self.assertIn("會員資料庫",c2)
        self.assertNotIn("名稱更新處理器",c2)
        self.assertIn("名稱更新處理器",c3)
        self.assertIn("POST /me/profile",c3)
        self.assertIn("會員資料庫",c3)
        self.assertNotIn("會員名稱儲存規則",c3)
        self.assertTrue(all(r["status"] == "PASS" for r in architecture.checks(self.plan,self.ledger)))

    def test_malformed_inputs_unconnected_nodes_and_missing_coverage(self):
        for change in (
                lambda p,a:p.pop("architecture"),
                lambda p,a:p.update(summary_cases=["CASE-03","CASE-04"]),
                lambda p,a:p["summary_cases"].append("CASE-99"),
                lambda p,a:a.update(actors=[]),
                lambda p,a:a["containers"].append(dict(a["containers"][0],id="CTR-9")),
                lambda p,a:a["components"][1].update(container="CTR-9"),
                lambda p,a:a["components"][0].update(designs=["BE-1"]),
                lambda p,a:a["relationships"].pop(),
                lambda p,a:a["relationships"][0].update(claims=["CLAIM-2"]),
                lambda p,a:a["relationships"][0].update(to="ACT-1"),
                lambda p,a:p["tasks"].pop(),
                lambda p,a:p["checks"][0].update(assertions=[])):
            plan = deepcopy(self.plan)
            change(plan,plan["architecture"])
            self.assertIn("UNVERIFIED",[r["status"] for r in architecture.checks(plan,self.ledger)])

    def test_untrusted_labels_cannot_close_a_mermaid_block(self):
        label = '表單"] --> n0\n~~~\n%%{init: x}%%<b>|&'
        body = "\n".join(architecture.graph({"a":label,"b":"資料庫"},[("a","b",label)]))
        self.assertEqual(body.count("~~~"),2)
        self.assertEqual(body.count("-->"),1)
        self.assertNotIn("%%",body)
        self.assertNotIn("<b>",body)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.f = tw.Case()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_success_only_cannot_hide_rejection_under_same_acceptance(self):
        f = self.f
        f.plan["summary_cases"] = ["CASE-01"]
        result = architecture.checks(f.plan,f.ledger)[0]
        self.assertEqual(result["status"],"UNVERIFIED")
        self.assertIn("CLAIM-2",result["detail"])
        tw.write(f.work/"plan.json",tw.encode(f.plan))
        self.assertIn("architecture",f.op("preflight")["blocked"]["planning"])

    def test_old_draft_missing_architecture_cannot_be_approved(self):
        f = self.f
        f.manual()
        del f.plan["architecture"]
        info = f.prepare()
        self.assertEqual((info["phase"],info["state"]),("architecture","BLOCKED"))
        self.assertIn("ARCH-C3"," ".join(info["blockers"]))
        self.assertEqual(f.op("gate",target="plan")["exit_code"],2)
        self.assertIn("草稿",(f.work/"PLAN.md").read_text("utf8"))
        with self.assertRaises(ValueError):
            f.review(info)
        with self.assertRaises(ValueError):
            f.op("begin", revision=info["revision"])
        report = tw.read_json(f.v/"results.json")
        next(r for r in report["checks"] if r["id"] == "ARCH-C3")["status"]="PASS"
        tw.write(f.v/"results.json",tw.encode(report))
        with self.assertRaisesRegex(ValueError,"架構"):
            existing(f.work)

    def test_plan_review_requires_architecture_and_fresh_evidence(self):
        f = self.f
        f.manual()
        pending = f.prepare()
        notes = tw.synthetic_notes(f.work, f.op("review-template")["checklist"])
        notes["ARCH-C3"]["evidence"] = notes["SRC-1"]["evidence"]
        with self.assertRaisesRegex(ValueError,"ARCH-C3"):
            f.review(pending, coverage=notes)
        del notes["ARCH-C3"]
        with self.assertRaisesRegex(ValueError,"審查依據"):
            f.review(pending, coverage=notes)
        f.review(pending)
        self.assertEqual(f.op("gate",target="plan")["exit_code"],0)
        f.plan["architecture"]["components"][0]["responsibility"] += " 追加新行為"
        tw.write(f.work/"plan.json",tw.encode(f.plan))
        from test_gate import run
        rc, decision = run(f.root,"gate","demo","--target","plan")
        self.assertEqual((rc,decision["verdict"]), (2,"UNVERIFIED"))
        self.assertIn("ARCH-C3",f.op("revision-template")["changes"]["edited"])

    def test_code_map_requires_real_declaration_direction_anchor_and_test(self):
        f = self.f
        f.manual()
        f.start()
        original = (f.work/"PLAN.md").read_bytes()
        f.code()
        tested = f.op("test",only=None)
        draft = f.op("review-template")["code_map"]
        self.assertEqual(draft["elements"]["BE-1"]["line"],1)
        self.assertFalse(draft["links"]["LINK-1"]["judgment"])
        for corrupt in (
                lambda m:m["elements"].clear(),
                lambda m:m["elements"]["BE-1"].update(line=2),
                lambda m:m["elements"]["BE-1"].update(symbol="invented"),
                lambda m:m["links"].clear(),
                lambda m:m["links"]["LINK-1"].update(target="ACT-1"),
                lambda m:m["links"]["LINK-1"].update(anchor="missing"),
                lambda m:m["links"]["LINK-1"].update(line=2,anchor="return"),
                lambda m:m["links"]["LINK-1"].update(case="CASE-other"),
                lambda m:m["links"]["LINK-1"].update(test="unrelated")):
            data = example_map(f.work,tested)
            corrupt(data)
            with self.assertRaisesRegex(ValueError,"C4"):
                f.review(tested,True,code_map=data)
        self.assertEqual(f.op("gate",target="accept")["exit_code"],2)
        f.review(tested,True)
        f.op("accept")
        trace = f.op("trace")
        self.assertEqual(trace["metrics"]["code_map"],[2,2])
        element = trace["code_map"]["elements"]["BE-1"]
        self.assertTrue(set(element["changes"]) <= trace["changes"].keys())
        doc = (f.work/"TRACEABILITY.md").read_text("utf8")
        self.assertIn("stock.py L1",doc)
        self.assertIn("test_CASE_01",doc)
        self.assertEqual((f.work/"PLAN.md").read_bytes(),original)
        (f.root/"stock.py").write_text("# new version\n"+tw.PRODUCT, encoding="utf8")
        self.assertIsNone(f.op("trace")["code_map"])
        self.assertEqual(f.op("gate",target="accept")["exit_code"],2)

    def test_dynamic_dependency_requires_runtime_observation(self):
        f = self.f
        f.manual()
        f.plan["architecture"]["relationships"][0]["dynamic"] = True
        f.start()
        f.code()
        tested = f.op("test",only=None)
        with self.assertRaisesRegex(ValueError,"執行期讀值"):
            f.review(tested,True)
        self.assertFalse(f.op("trace")["code_map"])
