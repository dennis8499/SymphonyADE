"""Black-box acceptance of the semantic and business feedback gates."""
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import intake
import semantics
from reconcile import read_json
from report import encode, write
from workflow import workflow
from verify import generate, existing, publish


class SpaceRules(unittest.TestCase):
    def test_explicit_and_unresolved_forms(self):
        cases = {
            "不接受純空格。": "reject", "純空白不合法。": "reject",
            "不得接受純空格。": "reject", "純空格不可接受。": "reject",
            "不能接受純空格。": "reject", "不應接受純空格。": "reject",
            "半形空格也算空值。": "reject", "允許純空格。": "accept",
            "Whitespace is not valid.": "reject", "Whitespace is accepted.": "accept",
            "Whitespace cannot be accepted.": "reject", "The field doesn't accept whitespace.": "reject",
            "純空格可接受嗎？": None, "純空格可接受嗎": None,
            "Is whitespace valid?": None, "Whether whitespace is valid is undecided.": None,
            "不可拒絕純空格。": None, "Whitespace is not invalid.": None,
            "接受純空格。拒絕純空格。": None,
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                self.assertEqual(semantics.space_rule(request), expected)

    def test_field_policies_are_scoped(self):
        targets = ["AC-1/名稱", "AC-1/密碼"]
        request = "名稱接受空格，密碼拒絕空格。"
        self.assertEqual(semantics.space_rule(request, targets[0], targets), "accept")
        self.assertEqual(semantics.space_rule(request, targets[1], targets), "reject")
        self.assertIsNone(semantics.space_rule("名稱與密碼接受及拒絕空格。", targets[0], targets))


class Business(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root/".harness/specs/demo"
        self.op("member-example")
        self.plan = read_json(self.work/"plan.json")
        self.path = self.work/"verification/ledger.json"
        self.ledger = read_json(self.path)

    def op(self, command, **opts):
        return workflow(self.root, Namespace(work="demo",command=command,**opts))

    def save(self):
        write(self.path,encode(self.ledger))
        write(self.work/"plan.json",encode(self.plan))
        write(self.work/"request.json",encode(intake.collect(self.root,self.plan["request"],[])))

    def test_same_source_link_does_not_cover_new_clause(self):
        clause = "只含一個半形空格也視為空值。"
        self.plan["request"] += clause
        self.plan["source_map"][-1]["quote"] += clause
        self.ledger["decisions"] = []
        self.ledger["probes"] = [p for p in self.ledger["probes"] if p["kind"]!="space"]
        self.save()
        scan = self.op("explore")
        self.assertTrue(any("空格" in g for g in scan["gaps"]))
        self.assertFalse(scan["questions"])
        report,_ = generate(self.work,90)
        self.assertEqual(report["status"], "FAILED")
        self.assertTrue(any(r["engine"]=="semantics" and r["status"]=="FAILED" for r in report["checks"]))

    def test_model_collapse_and_wrong_decision(self):
        examples = self.ledger["acceptance"][0]["examples"]
        fixed = next(c for c in examples if c["id"]=="CASE-14")
        fixed["args"] = examples[0]["args"]
        self.save()
        self.assertTrue(any("區分" in g for g in self.op("explore")["gaps"]))
        fixed["args"] = [1," "]
        fixed["expect"] = [200,1,1,1]
        self.save()
        self.assertTrue(any("DEC-" in g for g in self.op("explore")["gaps"]))
        examples.remove(fixed)
        self.save()
        self.assertTrue(self.op("explore")["gaps"])

    def test_missing_effect_and_scope_bypass(self):
        self.plan["request"] += "也不得發送通知。"
        self.plan["source_map"][-1]["quote"] += "也不得發送通知。"
        self.save()
        self.assertTrue(any("通知" in g for g in self.op("explore")["gaps"]))
        self.ledger["probes"][0].pop("rule")
        self.ledger["probes"][0]["excluded"] = "DEC-1"
        self.save()
        self.assertTrue(self.op("explore")["gaps"])

    def test_questions_work_without_a_plan_or_model(self):
        work=self.root/".harness/specs/raw"
        def call(op, **opts):
            return workflow(self.root,Namespace(command=op,work="raw",**opts))
        call("init",kind="feature",title="會員顯示名稱必填。")
        before = list(work.rglob("*"))
        report = call("explore")
        self.assertEqual(before,list(work.rglob("*")))
        self.assertEqual(report["questions"][0]["id"],"Q-01")
        self.assertIn("空格",report["questions"][0]["prompt"])
        self.assertEqual(report,call("explore"))
        self.assertFalse(report["can_begin"])

    def test_answer_requires_fresh_origin_and_a_real_regression(self):
        self.ledger["decisions"]=[]
        self.ledger["probes"] = [p for p in self.ledger["probes"] if p["kind"]!="space"]
        self.save()
        self.op("baseline")
        draft=self.op("follow-up",write=True)
        sheet=self.work/"FOLLOW-UP.md"
        self.assertIn("Q-01",sheet.read_text("utf8"))
        report,spec=generate(self.work,90)
        self.assertEqual(report["status"],"WAITING_DECISION",report)
        publish(self.work,report,spec)
        self.assertEqual(self.op("plan")["state"],"BLOCKED")
        write(sheet,sheet.read_bytes()+b"\nQ-01 A\n")
        self.op("follow-up",write=True)
        self.assertIn(b"Q-01 A",sheet.read_bytes())
        answer=dict(id="Q-01",choice="A",source="reply",quote="Q-01 選 A")
        packet=dict(work="demo",revision=draft["revision"],answers=[answer])
        def submit(obj):
            write(self.work/"input.json",encode(obj))
            return self.op("resolve",file="input.json")
        for bad in [dict(packet,work="other"),dict(packet,revision="expired"),
                    dict(packet,answers=[dict(answer,choice="X")]),
                    dict(packet,answers=[dict(answer,quote="暫不決定 A")]),
                    dict(packet,answers=[dict(answer,quote="Q-01 不採用 A")]),
                    dict(packet,answers=[dict(answer,quote="選 A 或 B")]),
                    dict(packet,answers=[dict(answer,quote=" ")])]:
            with self.assertRaises(ValueError):
                submit(bad)
        self.assertFalse(submit(packet)["can_begin"])
        with self.assertRaises(ValueError):
            submit(dict(packet,answers=[dict(answer,choice="B")]))
        with self.assertRaises(ValueError):
            existing(self.work)
        self.assertTrue(self.op("explore")["gaps"])
        self.assertFalse(self.op("status",brief=True)["can_begin"])

    def test_stale_mutation_evidence(self):
        report,spec=generate(self.work,90)
        self.assertEqual(report["status"],"VERIFIED",report)
        publish(self.work,report,spec)
        self.ledger["decisions"][0]["expect"] = [200,1,1,1]
        self.save()
        with self.assertRaises(ValueError):
            existing(self.work)

    def test_mentioning_spaces_does_not_set_a_policy(self):
        self.assertIsNone(semantics.space_rule("名稱必填，未說明半形空格如何處理。"))
        self.assertEqual(semantics.space_rule("半形空格也算空值。"),"reject")
        self.plan["request"]+="允許只有一個半形空格。"
        self.plan["source_map"][-1]["quote"]+="允許只有一個半形空格。"
        self.save()
        scan=self.op("explore")
        self.assertFalse(scan["questions"])
        self.assertTrue(any("空格規則與預期" in g for g in scan["gaps"]))

    def test_question_and_conflict_require_confirmation(self):
        decisions = deepcopy(self.ledger["decisions"])
        for clause in ("純空格可接受嗎？", "接受純空格。拒絕純空格。"):
            with self.subTest(clause=clause):
                self.ledger["decisions"] = [] if "嗎" in clause else decisions
                self.plan["request"] = "會員顯示名稱必填。" + clause
                self.save()
                scan = self.op("explore")
                self.assertTrue(any(q.get("kind") == "space" for q in scan["questions"]), scan)

    def test_field_specific_space_policies_do_not_apply_to_other_fields(self):
        self.ledger["acceptance"][0]["contracts"].append(
            dict(name="密碼", type="string", required=True, targets={}))
        self.plan["request"] = "顯示名稱拒絕空格，密碼接受空格。"
        self.save()
        scan = self.op("explore")
        self.assertFalse(any(q.get("kind") == "space" for q in scan["questions"]), scan)
        self.assertFalse(any("空格規則與預期" in g for g in scan["gaps"]), scan)

    def test_passing_case_does_not_authorize_its_own_business_rule(self):
        self.ledger["decisions"]=[]
        self.save()
        info=self.op("explore")
        self.assertEqual([q["id"] for q in info["questions"]],["Q-01"])
        self.assertEqual(info["state"],"WAITING_DECISION")
        self.assertFalse(info["can_begin"])

    def test_case_cannot_claim_unrelated_notification_or_missing_boundary(self):
        self.plan["request"]+="也不得發送通知。"
        self.plan["source_map"][-1]["quote"]+="也不得發送通知。"
        rule=self.ledger["rules"][4]
        rule["quote"]+="。也不得發送通知"
        self.ledger["probes"].append(dict(id="PROBE-20",kind="effect",rule=rule["id"],
                                          case="CASE-06"))
        upper=next(p for p in self.ledger["probes"] if p["kind"]=="max_length")
        upper["cases"].remove("CASE-18")
        self.save()
        gaps=self.op("explore")["gaps"]
        self.assertTrue(any("通知觀測" in g for g in gaps),gaps)
        self.assertTrue(any("邊界" in g for g in gaps),gaps)

    def test_decision_must_match_response_and_observed_mutant(self):
        dec=self.ledger["decisions"][0]
        dec["outcome"]="accept"
        self.ledger["rules"][-1]["quote"]="missing contract quote"
        self.save()
        gaps=self.op("explore")["gaps"]
        self.assertTrue(any("回應及異動數" in g for g in gaps))
        self.assertTrue(any("契約引文" in g for g in gaps))
        row=dict(engine="mutation",status="PASS",id=dec["mutation"],killed_by=["CASE-15"])
        result=semantics.inspect(self.plan,self.ledger,[row])
        self.assertTrue(any("辨認同一驗收" in g for g in result["gaps"]))

    def test_partial_sheet_dependencies_and_conflicting_reply(self):
        q=dict(id="Q-02",prompt="失敗時應通知嗎？",source="SRC-2",scenario="拒絕更新",
               observed="尚無實測",impact="影響事件數",options={"A":"通知","B":"不通知"},
               recommend="B",reason="避免誤報")
        self.ledger["questions"]=[q,dict(q,id="A-01",prompt="提供通知範本",depends=["Q-02"]),
                                  dict(q,id="Q-03",prompt="是否另留紀錄？")]
        self.save()
        sheet=self.op("follow-up",write=True)
        path=self.work/sheet["file"]
        self.assertEqual([q["id"] for q in sheet["questions"]],["Q-02","Q-03"])
        def submit():
            packet=dict(work="demo",revision=sheet["revision"],answers=[
                dict(id="Q-02",choice="A",quote="選 A",source=sheet["file"])])
            write(self.work/"packet.json",encode(packet))
            return self.op("resolve",file="packet.json")
        original=path.read_text("utf8")
        write(path,original.replace("＿＿＿＿","暫不選 A",1).encode())
        with self.assertRaises(ValueError):
            submit()
        write(path,original.replace("＿＿＿＿","選 A",1).encode())
        info=submit()
        self.assertEqual({q["id"] for q in info["questions"]},{"A-01","Q-03"})
        self.assertFalse(info["can_begin"])
        next_sheet=self.op("follow-up",write=True)
        self.assertEqual(next_sheet["file"],"FOLLOW-UP.pending.md")
        self.assertIn("選 A",path.read_text("utf8"))
        with self.assertRaises(ValueError):
            submit()
        q["prompt"]="改為內部通知嗎？"
        self.save()
        new=self.op("explore")
        self.assertEqual({x["id"] for x in new["questions"]},{"Q-02","Q-03"})
        self.assertTrue(any("題意已變" in g for g in new["gaps"]))

    def test_bounded_generators_and_order(self):
        rules=semantics.candidates("庫存重送、同時更新、通知及狀態轉換。",{"acceptance":[
            {"id":"AC-1","contracts":[dict(name="數量",type="integer",min=1,max=5,required=True)]}]})
        by_kind={p["kind"]:p for p in rules}
        self.assertIn("concurrency",by_kind)
        self.assertIn("state",by_kind)
        self.assertIn("effect",by_kind)
        self.assertNotEqual(by_kind["retry"]["input"],by_kind["retry"]["control"])
        self.assertTrue({0,1,2,4,5,6}.issubset(set(by_kind["range"]["input"])))
