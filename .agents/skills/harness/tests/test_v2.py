"""End to end v2 cases in disposable workspaces. The CLI itself is the test subject."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from review_fixtures import question, scope, member_solution
from reconcile import read_json, reconcile
from report import encode, write, file_hash
from verify import generate, publish, existing, outcome
from workflow import workflow
from review_fixtures import synthetic_notes
from workspace import validate


class V2(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Harness v2 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root / ".harness/specs/demo"
        self.v = self.work / "verification"
        self.op("example")
        self.plan = read_json(self.work / "plan.json")
        self.ledger = read_json(self.v / "ledger.json")
        self.ac = self.ledger["acceptance"][0]

    def op(self, op, **kw):
        return workflow(self.root, Namespace(command=op, work="demo", kind="feature", title="測試", **kw))

    def save(self):
        write(self.work / "plan.json", encode(self.plan))
        write(self.v / "ledger.json", encode(self.ledger))

    def verify(self):
        self.save()
        report, doc = generate(self.work, 90)
        publish(self.work, report, doc)
        self.assertEqual(existing(self.work), report)
        return report

    def test_missing_source_clause_blocks_plan(self):
        self.plan["request"] += "須額外回傳本次是否成功的旗標。"
        with self.assertRaisesRegex(ValueError, "原話"):
            validate(self.work, self.plan, self.ledger)

    def test_smoke_kills_four_faults_and_exports_five_cases(self):
        self.assertEqual(self.plan["version"], 6)
        report = self.verify()
        self.assertEqual(report["status"], "VERIFIED", report["checks"])
        mutations = [r for r in report["checks"] if r["engine"] == "mutation"]
        self.assertEqual(len(mutations), 4)
        self.assertEqual({r["id"]:r["killed_by"] for r in mutations},
                         {"MUT-1":["CASE-02","CASE-04"], "MUT-2":["CASE-03"],
                          "MUT-3":["CASE-04"], "MUT-4":["CASE-05"]})
        self.assertEqual(outcome(report["checks"][:-1], self.ledger), "UNVERIFIED")
        state = self.op("plan")
        self.assertEqual(state["state"], "PENDING")
        cases = read_json(self.work / "scenarios.json")
        self.assertEqual(cases["revision"], state["revision"])
        self.assertEqual(len(cases["scenarios"]), 5)
        self.assertTrue((self.work / "scenarios.feature").exists())

        from gherkin.parser import Parser
        from gherkin.pickles.compiler import Compiler
        feature = (self.work / "scenarios.feature").read_text("utf8")
        table = (self.work / "PLAN.md").read_text("utf8")
        self.assertIn(state["revision"], feature)
        parsed = Parser().parse(feature)
        compiled = Compiler().compile(dict(parsed, uri="scenarios.feature"))
        self.assertEqual(len(compiled), 5)
        for ex, item, scenario in zip(self.ac["examples"], cases["scenarios"], compiled, strict=True):
            self.assertEqual(item["id"], ex["id"])
            tags = {tag["name"] for tag in scenario["tags"]}
            self.assertEqual(tags, {"@REQ-1", "@REQ-2", "@AC-1", "@" + ex["id"], *("@"+k for k in item["terms"]+item["claims"]+item["rules"]+item["probes"])})
            steps = [s["text"] for s in scenario["steps"]]
            row, = [s for s in table.splitlines() if s.startswith("| " + ex["id"] + " |")]
            for field, prefix in (("args", "輸入 JSON "), ("expect", "預期 JSON ")):
                values, = [s[len(prefix):] for s in steps if s.startswith(prefix)]
                self.assertEqual(json.loads(values), ex[field])
                self.assertEqual(item[field], ex[field])
                self.assertIn(values, row)
        self.assertFalse((self.root / "stock.py").exists())

    def manual(self):
        self.plan["summary_cases"] = ["CASE-11"]
        self.ledger["probes"]=[dict(id="PROBE-01",kind="transfer",rule="RULE-02",case="CASE-11")]
        for field in ("check", "examples", "mutations"):
            self.ac.pop(field)
        self.ac.update(manual="實作後觀察", after_implementation=True, transfer=False,
                       case_id="CASE-11", risk="錯誤的畫面")
        for claim in self.ledger["claims"]:
            claim.update(cases=["CASE-11"],risk="standard")
        check = self.plan["checks"][0]
        check.pop("case_tests")
        check.update(faults=[],cases=["CASE-11"], kind="human",
                     assertions=[dict(claims=self.plan["tasks"][0]["claims"],tests=["CASE-11"],observe="實測餘額")])

    def review(self, state, **changes):
        from workspace import coverage_ids
        ids = coverage_ids(self.plan,self.ledger)
        record = dict(subject=state["revision"], mode="self", reason="合成樣本",
                      by="test", verdict="PASS", summary="合成範例", findings=[],
                      coverage=synthetic_notes(self.work, ids), derivation="重新推導",
                      challenges="辨認空倉", limits="僅模型")
        record.update(changes)
        write(self.work / "review.json", encode(record))
        return self.op("review-plan", file="review.json")

    def test_survivors_fail_and_cannot_be_reviewed(self):
        self.ac["examples"] = self.ac["examples"][:3]
        self.plan["checks"][0]["cases"] = ["CASE-01","CASE-02","CASE-03"]
        check = self.plan["checks"][0]
        check["case_tests"] = {k:check["case_tests"][k] for k in check["cases"]}
        check["minimum"] = 3
        for a in check["assertions"]:
            a["tests"] = [n for n in a["tests"] if n.endswith(("01","02","03"))]
        for c in self.ledger["claims"]:
            c["cases"] = [k for k in c["cases"] if k in check["cases"]]
        report = self.verify()
        self.assertEqual(report["status"], "FAILED")
        self.assertEqual([f["id"] for f in read_json(self.v / "counterexamples.json")["failures"]],
                         ["MUT-3","MUT-4"])
        info = self.op("plan")
        self.assertEqual(info["state"], "BLOCKED")
        with self.assertRaisesRegex(ValueError, "阻擋"):
            self.review(info)

    def test_mutation_runtime_errors_and_stale_mutants(self):
        from engines import run_engine
        path = self.v / "mutants.py"
        raw = path.read_text("utf8")
        path.write_text(raw.replace("return [a, b] if b == 0 else transfer(a, b, n)",
                                    "raise ValueError('bad setup')"), encoding="utf8")
        report = self.verify()
        self.assertEqual(report["status"], "UNVERIFIED")
        err, = [r for r in report["checks"] if r["id"]=="MUT-3"]
        self.assertIn("bad setup", err["detail"])
        self.assertEqual(err["killed_by"], [])
        self.assertEqual(self.op("plan")["state"], "BLOCKED")
        path.write_text(raw, encoding="utf8")
        with self.assertRaisesRegex(ValueError, "mutants.py"):
            existing(self.work)
        path.unlink()
        errors = run_engine("mutation", self.v, self.ac["mutations"], 10)
        self.assertEqual([e["status"] for e in errors], ["UNVERIFIED"]*4)

    def test_mutation_timeout_and_incomplete_observations(self):
        from engines import run_engine
        import subprocess
        with patch("engines.subprocess.run", side_effect=subprocess.TimeoutExpired("worker",1)):
            errors = run_engine("mutation", self.v, self.ac["mutations"], 1)
        self.assertEqual([e["status"] for e in errors], ["UNVERIFIED"]*4)
        rows = run_engine("mutation", self.v, self.ac["mutations"], 20)
        initial = [dict(id="semantics",engine="semantics",detail="ok",status="PASS"),dict(id="ledger",engine="reconcile",detail="ok",status="PASS")]
        initial.extend(dict(id="AC-1",engine=e,detail="ok",status="PASS")
                       for e in ("crosshair","hypothesis","z3"))
        initial.extend(dict(id=k,engine="contract",status="PASS",detail="ok") for k in ("FE-1","BE-1","DB-1"))
        import architecture
        initial.extend(architecture.checks(self.plan, self.ledger))
        self.assertEqual(outcome(initial+rows, self.ledger), "VERIFIED")
        for change in ({"killed_by":[]},{"observations":[]},{"ac":"AC-8"},
                       {"killed_by":["CASE-03"],"observations":[dict(case="CASE-03",actual=[2,1])]}):
            bad = [dict(rows[0],**change), *rows[1:]]
            self.assertEqual(outcome(initial+bad, self.ledger), "UNVERIFIED")

    def test_request_disposition_and_manual_pending(self):
        self.manual()
        self.plan["request"] += "重送另議。"
        import intake
        write(self.work/"request.json",encode(intake.collect(self.root,self.plan["request"],[])))
        self.plan["source_map"].append(dict(id="SRC-4",quote="重送另議。",question="Q-01"))
        with self.assertRaisesRegex(ValueError, "待決"):
            validate(self.work, self.plan, self.ledger)
        self.ledger["questions"].append(dict(question("重送？"),kind="retry"))
        self.ledger["probes"].append(dict(id="PROBE-02",kind="retry",question="Q-01"))
        self.assertEqual(self.verify()["status"], "WAITING_DECISION")
        self.assertEqual(self.op("plan")["state"], "BLOCKED")
        self.plan["source_map"][-1] = dict(id="SRC-4",quote="重送另議。",excluded="DEC-1")
        self.ledger["questions"].clear()
        with self.assertRaisesRegex(ValueError, "確認排除"):
            validate(self.work, self.plan, self.ledger)
        self.ledger["decisions"].append(scope("確認排除重送"))
        self.ledger["probes"][-1]=dict(id="PROBE-02",kind="retry",excluded="DEC-1")
        self.verify()
        result = self.op("plan")
        self.assertEqual((result["state"],result["pending"]), ("PENDING",["AC-1"]))
        case, = read_json(self.work / "scenarios.json")["scenarios"]
        self.assertTrue(case["pending"])
        self.assertIn("@manual @pending", (self.work / "scenarios.feature").read_text("utf8"))

    def test_required_scenarios_mutants_and_consumer_coverage(self):
        for key in ("mutations", "examples"):
            altered = deepcopy(self.ledger)
            altered["acceptance"][0][key] = []
            with self.assertRaises(ValueError):
                reconcile(altered)
        for field in ("mutations", "examples"):
            altered = deepcopy(self.ledger)
            altered["acceptance"][0][field][0]["id"] = "REQ-1"
            with self.assertRaises(ValueError):
                reconcile(altered)
        for d in ("server","client"):
            (self.root/d).mkdir()
        self.plan["repos"][0]["path"]="server"
        self.plan["repos"].append(dict(id="client",mode="verify",path="client",impact="讀取餘額",ac=["AC-1"]))
        self.plan["checks"].append(dict(self.plan["checks"][0],id="TEST-2",repo="client",faults=[]))
        validate(self.work,self.plan,self.ledger)
        for i in (0,1):
            altered = deepcopy(self.plan)
            altered["checks"][i]["cases"] = ["CASE-01"]
            with self.assertRaisesRegex(ValueError, "缺少情境檢查"):
                validate(self.work,altered,self.ledger)

    def test_review_requires_cases_checks_rederivation_and_all_artifacts(self):
        self.manual()
        self.verify()
        state = self.op("plan")
        for key in ("derivation","challenges","limits","reason"):
            with self.assertRaises(ValueError):
                self.review(state,**{key:""})
        for missing in ("TEST-1","CASE-11","SRC-2"):
            coverage = {key:"test" for key in ("SRC-1","SRC-2","SRC-3","REQ-1","REQ-2","AC-1",
                                               "TEST-1","CASE-11","TASK-1") if key!=missing}
            with self.assertRaisesRegex(ValueError,"審查依據"):
                self.review(state,coverage=coverage)
        ready = self.review(state)
        self.assertEqual(ready["state"], "READY")
        self.assertIn("自審原因", (self.work/"PLAN.md").read_text("utf8"))
        for name in ("PLAN.md","scenarios.feature","scenarios.json"):
            path = self.work/name
            original = path.read_bytes()
            write(path,original+b"extra")
            with self.assertRaisesRegex(ValueError, name):
                self.op("begin", revision=ready["revision"], request="實作")
            write(path,original)
        self.assertEqual(self.op("status"),ready)

    def test_publication_is_restartable_across_three_files(self):
        self.manual()
        self.verify()
        def fail_feature(path,data):
            if path.name == "scenarios.feature":
                raise OSError("disk")
            write(path,data)
        with patch("workflow.write",side_effect=fail_feature), self.assertRaisesRegex(OSError,"disk"):
            self.op("plan")
        with self.assertRaisesRegex(ValueError,"中斷"):
            self.op("status")
        file = self.work/"scenarios.json"
        original = file.read_bytes()
        write(file,b"human")
        with self.assertRaisesRegex(ValueError,"scenarios.json"):
            self.op("plan")
        self.assertEqual(file.read_bytes(),b"human")
        write(file,original)
        self.assertEqual(self.op("plan")["state"],"PENDING")
        self.assertTrue((self.work/"scenarios.feature").is_file())

    def test_mutation_proof_cannot_hide_behind_pending_manual_case(self):
        self.ledger["acceptance"].append(dict(id="AC-2",req=["REQ-2"],given="有庫存",
            when="調撥",then="顯示餘額",basis="契約",transfer=False,manual="畫面觀測",case_id="UI-1",
            risk="少一欄",after_implementation=True,no_fields="畫面"))
        self.ledger["claims"].append(dict(self.ledger["claims"][0],id="CLAIM-UI",ac="AC-2",req=["REQ-2"],risk="standard",cases=["UI-1"]))
        self.ledger["rules"][2]["claims"].append("CLAIM-UI")
        self.plan["tasks"][0]["claims"].append("CLAIM-UI")
        d = self.ledger["development"]["backend"][0]
        d["ac"].append("AC-2")
        d["bindings"]["response"].append("CLAIM-UI")
        self.plan["tasks"][0]["ac"].append("AC-2")
        self.plan["summary_cases"].append("UI-1")
        self.plan["checks"].append(dict(id="TEST-UI",repo="app",ac=["AC-2"],cases=["UI-1"],
            kind="human",method="看畫面",assertions=[dict(claims=["CLAIM-UI"],tests=["UI-1"],observe="兩倉可見")],threshold="兩倉可見",evidence="截圖"))
        report = self.verify()
        self.assertEqual(report["status"],"UNVERIFIED")
        self.assertEqual(self.op("plan")["pending"],["AC-2"])
        next(r for r in report["checks"] if r["id"] == "MUT-3")["observations"].clear()
        write(self.v/"results.json",encode(report))
        with self.assertRaisesRegex(ValueError,"變異測試觀測"):
            existing(self.work)

    def test_replan_keeps_original_baseline_and_approved_changes(self):
        self.manual()
        path = self.root/"stock.py"
        path.write_text("count = 1\n",encoding="utf8")
        self.ledger["sources"].append("../../../stock.py")
        self.plan["repos"][0]["baseline"]=dict(kind="local",method="確認舊庫存",
            argv=["{python}","-c","import stock; assert stock.count == 1; print('pass=1')"],
            success="pass=1",count=r"pass=(\d+)")
        self.verify()
        self.assertEqual(self.op("baseline")["state"],"MEASURED")
        previous=self.review(self.op("plan"))
        self.op("authorize",revision=previous["revision"],source="reply",quote="請實作")
        self.op("begin",revision=previous["revision"])
        path.write_text("count = 2\n",encoding="utf8")
        self.plan["risks"]="修訂說明"
        self.verify()
        current=self.op("plan")
        self.assertNotEqual(previous["revision"],current["revision"])
        self.assertEqual(self.review(current)["state"],"READY")
        self.op("authorize",revision=current["revision"],source="reply",quote="請繼續實作")
        self.op("begin",revision=current["revision"])
        self.assertEqual(self.op("status")["changes"]["app"],["stock.py"])

    def test_replan_expansion_preserves_original_and_requires_fresh_review(self):
        self.manual()
        product = self.root/"stock.py"
        product.write_text("original")
        self.ledger["sources"].append("../../../stock.py")
        (self.root/"src").mkdir()
        extra = self.root/"src/Enums.cs"
        extra.write_text("before")
        self.plan["repos"][0]["baseline"] = dict(kind="local",method="run existing",
            argv=["{python}","-c","print('pass=37')"],success="pass=37",count=r"pass=(\d+)")
        self.verify()
        self.op("baseline")
        receipt = (self.work/"evidence/baseline-app.json").read_bytes()
        ready = self.review(self.op("plan"))
        self.op("authorize", revision=ready["revision"], source="reply", quote="請實作")
        self.op("begin", revision=ready["revision"])
        product.write_text("new")
        extra.write_text("after")
        unrelated = self.root/"customer.txt"
        unrelated.write_text("leave alone")
        paths = self.plan["tasks"][0]["paths"]
        paths.append("src/")
        self.verify()
        log = self.work/"progress.jsonl"
        before = log.read_bytes()
        self.assertIn("src/Enums.cs", self.op("replan")["impact"]["app"]["outside"])
        paths[-1] = "src/Enums.cs"
        self.verify()
        blocked = self.op("replan")
        self.assertEqual(blocked["state"], "BLOCKED")
        self.assertEqual(blocked["impact"]["app"]["outside"], ["customer.txt"])
        with self.assertRaises(ValueError):
            self.op("replan",apply=blocked["proposal"])
        self.assertEqual(log.read_bytes(), before)
        unrelated.unlink()
        proposal = self.op("replan")
        self.assertEqual(proposal["impact"]["app"]["expanded"], ["src/Enums.cs"])
        self.assertEqual(proposal["impact"]["app"]["approved"], ["stock.py"])
        with self.assertRaisesRegex(ValueError,"replan"):
            self.op("plan")
        write(self.work/"context.md",b"changed context")
        with self.assertRaisesRegex(ValueError,"變動"):
            self.op("replan",apply=proposal["proposal"])
        proposal = self.op("replan")
        extra.write_text("newer")
        with self.assertRaisesRegex(ValueError,"變動"):
            self.op("replan",apply=proposal["proposal"])
        self.assertEqual(log.read_bytes(), before)
        self.verify()
        result = self.op("replan",apply=self.op("replan")["proposal"])
        self.assertEqual(result["state"], "PENDING")
        with self.assertRaises(ValueError):
            self.op("begin",revision=result["revision"])
        with self.assertRaises(ValueError):
            self.op("baseline")
        self.assertIn("Enums.cs",(self.work/"PLAN.md").read_text("utf8"))
        self.assertFalse(self.review(result)["can_begin"])
        self.op("authorize", revision=result["revision"],source="reply",quote="請實作")
        with self.assertRaisesRegex(ValueError,"首次開工基準"):
            self.op("begin",revision=result["revision"])
        from changes import cache_file
        from report import digest
        saved = cache_file(self.work,digest(b"before"))
        saved.parent.mkdir(parents=True,exist_ok=True)
        saved.write_bytes(b"before")
        self.op("begin",revision=result["revision"])
        self.assertEqual(self.op("status")["changes"]["app"], ["src/Enums.cs","stock.py"])
        self.assertEqual((self.work/"evidence/baseline-app.json").read_bytes(),receipt)
        self.assertEqual(extra.read_text(),"newer")
        self.plan["repos"][0]["baseline"]["method"] = "rewritten"
        self.save()
        with self.assertRaisesRegex(ValueError,"基準"):
            self.op("replan")
        self.plan["repos"][0]["path"]="different"
        (self.root/"different").mkdir()
        self.save()
        with self.assertRaisesRegex(ValueError,"Repo"):
            self.op("replan")

    def test_existing_product_cannot_masquerade_as_greenfield(self):
        self.manual()
        self.verify()
        (self.root/"unlisted.py").write_text("pass",encoding="utf8")
        with self.assertRaisesRegex(ValueError,"既有行為"):
            self.op("plan")

    def test_mismatched_gherkin_is_rejected_at_publication(self):
        self.manual()
        self.ac["given"]="初始值為 a  b"
        self.verify()
        with patch("handoff.gherkin", return_value=b"Feature: unrelated\n"):
            with self.assertRaisesRegex(ValueError,"Gherkin"):
                self.op("plan")
        self.assertFalse((self.work/"PLAN.md").exists())
        self.op("plan")
        self.assertIn("a  b",(self.work/"scenarios.feature").read_text("utf8"))

    def test_local_baseline_runs_only_on_request_and_is_version_bound(self):
        self.manual()
        self.plan["repos"][0]["baseline"] = dict(kind="local",method="讀取庫存",
            argv=["{python}","-m","unittest","test_current"], count=r"Ran (\d+) tests?",success=r"(?m)^OK\s*$")
        before = self.root/"test_current.py"
        before.write_text("import unittest\nclass Old(unittest.TestCase):\n"
                          "    def test_old(self): self.assertEqual(2+2,4)\n",encoding="utf8")
        self.verify()
        with patch("baseline.run_product",side_effect=AssertionError("no implicit commands")):
            self.op("status")
            with self.assertRaisesRegex(ValueError,"baseline"):
                self.op("plan")
        measured = self.op("baseline")
        self.assertEqual(measured["observations"]["app"]["count"],1)
        info = self.op("plan")
        self.assertEqual(info["state"],"PENDING")
        before.write_text(before.read_text("utf8").replace("2+2","2+1"),encoding="utf8")
        with self.assertRaisesRegex(ValueError, "基準異動"):
            self.op("plan")
        self.assertEqual(self.op("baseline")["state"],"FAILED")
        with self.assertRaisesRegex(ValueError, "基準異動"):
            self.op("plan")

    def test_same_revision_external_baseline_for_refactor(self):
        self.manual()
        self.ledger["kind"]="refactor"
        record = self.work/"evidence/observed.txt"
        record.parent.mkdir()
        record.write_text(self.ac["then"],encoding="utf8")
        self.ac.update(role="preserve",baseline="evidence/observed.txt",before=self.ac["then"])
        self.ledger["sources"].append(self.ac["baseline"])
        self.verify()
        with self.assertRaisesRegex(ValueError,"既有行為"):
            self.op("plan")
        spec = self.plan["repos"][0]["baseline"] = dict(kind="record",file=self.ac["baseline"],
            method="舊版錄製",reason="僅測試機可用",observed=self.ac["before"],sha256=file_hash(record),revision="stale")
        self.verify()
        with self.assertRaisesRegex(ValueError,"版本不符"):
            self.op("plan")
        spec["revision"]=self.op("baseline")["observations"]["app"]["revision"]
        self.verify()
        info=self.op("plan")
        self.assertEqual(self.review(info)["state"],"READY")
        record.write_text("edited",encoding="utf8")
        with self.assertRaisesRegex(ValueError,"基準實證"):
            self.op("status")
