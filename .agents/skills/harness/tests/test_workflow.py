"""Lifecycle cases use disposable workspaces. The example uses all real engines."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import os
import py_compile
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from delivery import evaluate, journal
from install import install
from planning import readiness
from review_fixtures import question, scope, member_solution
from reconcile import reconcile, read_json
from report import file_hash, write, encode
from verify import generate, publish
from workflow import workflow
from review_fixtures import synthetic_notes, example_map
from workspace import child, validate, snapshot

TEST_SOURCE = """
import unittest
from stock import transfer

class WarehouseTransfer(unittest.TestCase):
    def check(self, a,b,n, expected):
        actual = transfer(a,b,n)
        self.assertEqual(sum(actual),a+b,"quantity mismatch")
        self.assertEqual(actual, expected,"balance mismatch")

    def test_CASE_01(self): self.check(5,1,3,[2,4])
    def test_CASE_02(self): self.check(3,1,3,[0,4])
    def test_CASE_03(self): self.check(2,1,3,[2,1])
    def test_CASE_04(self): self.check(3,0,3,[0,3])
    def test_CASE_05(self): self.check(5,1,1,[4,2])
"""
PRODUCT = "def transfer(a,b,n):\n    return [a-n, b + n] if a >= n else [a, b]\n"


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="harness-case-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "測試 專案"
        self.root.mkdir()
        self.work = self.root / ".harness/specs/demo"
        self.v = self.work / "verification"
        self.op("example")
        self.plan = read_json(self.work / "plan.json")
        self.ledger = read_json(self.v / "ledger.json")

    def op(self, command, **kwargs):
        return workflow(self.root, argparse.Namespace(command=command,work="demo",title="測試",kind="feature",
                                                       **kwargs))

    def prepare(self):
        for repo in self.plan["repos"]:
            if any(e["event"]=="begin" for e in journal(self.work)):
                break
            if repo.get("baseline",{}).get("kind")=="local":
                continue
            if repo["mode"]=="verify" or self.ledger["kind"]!="feature" or snapshot({"x":self.root/repo["path"]},None)["x"]:
                repo["baseline"] = dict(kind="local",method="合成現況",argv=["{python}","-c","print('ok=1')"],
                                         success="ok=1",count=r"ok=(\d+)")
        write(self.v / "ledger.json", encode(self.ledger))
        write(self.work / "plan.json", encode(self.plan))
        if not any(e["event"]=="begin" for e in journal(self.work)) and any(r["baseline"]["kind"]=="local" for r in self.plan["repos"]):
            self.op("baseline")
        report, doc = generate(self.work, 90)
        publish(self.work, report, doc)
        return self.op("plan")

    def manual(self, human=False):
        self.plan["summary_cases"] = ["CASE-UI"]
        self.ledger["probes"]=[dict(id="PROBE-01",kind="transfer",rule="RULE-02",case="CASE-UI")]
        ac = self.ledger["acceptance"][0]
        for key in ("check","examples","mutations"):
            del ac[key]
        ac.update(transfer=False, manual="視覺結果只能在實作後比對", after_implementation=True,
                  case_id="CASE-UI",risk="畫面")
        c = self.plan["checks"][0]
        c.update(cases=["CASE-UI"],faults=[])
        for claim in self.ledger["claims"]:
            claim.update(cases=["CASE-UI"],risk="standard")
        if human:
            c["kind"] = "human"
            c.pop("case_tests")
            c["assertions"] = [dict(claims=self.plan["tasks"][0]["claims"],tests=["CASE-UI"],observe="完整餘額")]
        else:
            c["case_tests"] = {"CASE-UI":[v[0] for v in c["case_tests"].values()]}
        return ac

    def review(self, info, impl=False, **overrides):
        from workspace import coverage_ids
        ids = coverage_ids(self.plan,self.ledger)
        record = dict(by="isolated fixture", mode="self", reason="合成測試資料", findings=[],
                      subject=info["review_subject" if impl else "revision"], verdict="PASS",
                      derivation="合成需求", challenges="合成反例", limits="僅用於測試",
                      coverage=synthetic_notes(self.work, ids, info.get("subject") if impl else None),
                      summary="測試用紀錄")
        if impl:
            record["code_map"] = example_map(self.work, info)
            record["changes"]={}
            for key,h in info["change_inventory"].items():
                note = dict(reason="測試合成 "+key,impact="調撥",tasks=["TASK-1"],claims=self.plan["tasks"][0]["claims"])
                if h["path"] == "stock.py":
                    note.update(kind="behavior",designs=["BE-1"])
                elif self.plan["checks"][0]["kind"]=="human":
                    note.update(kind="technical",unchanged="獨立回歸測試不更動顯示")
                else:
                    note.update(kind="test",cases=self.plan["checks"][0]["cases"])
                record["changes"][key]=note
        record.update(overrides)
        write(self.work / "review.json", encode(record))
        return self.op("review-implementation" if impl else "review-plan",file="review.json")

    def start(self):
        info = self.prepare()
        self.assertEqual(info["state"], "PENDING", info)
        self.assertEqual(self.review(info)["state"], "READY")
        self.op("authorize", revision=info["revision"], source="reply", quote="請實作")
        self.op("begin", revision=info["revision"], request="請實作")

    def code(self, directory=None):
        directory = directory or self.root
        (directory / "stock.py").write_text(PRODUCT, encoding="utf8")
        (directory / "test_stock.py").write_text(TEST_SOURCE, encoding="utf8")

    def test_real_example_to_retrospective(self):
        self.start()
        self.assertEqual(read_json(self.v/"results.json")["status"], "VERIFIED")
        self.assertFalse((self.root/"stock.py").exists())
        self.assertEqual(self.op("summary")["state"], "UNVERIFIED")
        self.code()
        self.assertEqual(self.op("summary")["state"], "IMPLEMENTED")
        info = self.op("test",only=None)
        self.assertEqual(info["phase"], "implementation-review", info)
        summary = self.op("summary")
        self.assertEqual(summary["state"], "IMPLEMENTED")
        self.assertEqual(summary["checks"]["TEST-1"]["count"], 5)
        self.assertEqual(self.op("trace")["metrics"]["faults"],[3,3])
        self.assertEqual(self.op("review-template")["checklist"]["TEST-1"]["receipt"],
                         summary["checks"]["TEST-1"]["receipt"])
        template = self.op("review-template")
        self.assertEqual(template["checklist"]["FAULT-1"]["receipt"], summary["checks"]["TEST-1"]["receipt"])
        key = next(k for k,h in template["changes"].items() if h["path"]=="stock.py")
        detail = self.op("trace",change=key)
        self.assertEqual(detail["candidate"].splitlines(), PRODUCT.splitlines())
        self.assertEqual(detail["original"], "")
        self.assertFalse((self.work/"TRACEABILITY.md").exists())
        self.assertEqual(self.review(info, True)["phase"], "acceptance")
        self.assertEqual(self.op("summary")["phase"], "acceptance")
        self.op("trace",write=True)
        path = self.work/"TRACEABILITY.md"
        saved = path.read_bytes()
        write(path,saved+b"edited")
        with self.assertRaisesRegex(ValueError,"TRACEABILITY"):
            self.op("accept")
        self.assertEqual(path.read_bytes(),saved+b"edited")
        self.assertEqual(self.op("status")["phase"],"acceptance")
        write(path,saved)
        self.assertEqual(self.op("accept")["state"], "ACCEPTED")
        self.assertEqual(self.op("summary")["state"], "ACCEPTED")
        (self.work/"retrospective.md").write_text("已測試三種庫存條件。",encoding="utf8")
        self.assertEqual(self.op("retro")["state"], "COMPLETE")
        self.assertEqual(self.op("status")["state"], "COMPLETE")
        self.assertEqual(self.op("summary")["state"], "COMPLETE")
        (self.root/"stock.py").write_text(PRODUCT+"\n",encoding="utf8")
        self.assertEqual(self.op("status")["state"], "UNVERIFIED")
        stale = self.op("summary")
        self.assertEqual(stale["state"], "UNVERIFIED")
        self.assertNotIn("receipt", stale["checks"]["TEST-1"])
        self.assertNotIn("implementation-review", stale["reviews"])
        self.assertEqual(stale["missing"], ["TEST-1"])

    def test_mechanical_review_list_cannot_substitute_for_judgment(self):
        self.manual()
        state = self.prepare()
        template = self.op("review-template")
        self.assertEqual(template["subject"], state["revision"])
        self.assertNotIn("verdict",template)
        required = template["checklist"]
        self.assertEqual(set(required), {"ARCH-CASES","ARCH-C1","ARCH-C2","ARCH-C3","REQ-1","REQ-2","AC-1","TASK-1","TEST-1","SRC-1","SRC-2","SRC-3","BE-1","FE-1","DB-1","CLAIM-1","CLAIM-2","CLAIM-3","CASE-UI","RULE-01","RULE-02","RULE-03","PROBE-01","TERM-001","TERM-002","ALIAS-001","TECH-001"})
        self.assertNotIn("judgment", required["TASK-1"])
        self.assertEqual(required["AC-1"]["links"], ["REQ-1","REQ-2"])
        notes = synthetic_notes(self.work,required)
        cloned = {k:dict(row, judgment=f"{k} 均已看過") for k,row in notes.items()}
        for coverage in (required, {k:"已查核" for k in required}, cloned):
            with self.assertRaises(ValueError):
                self.review(state,coverage=coverage)
        for bad in (dict(file="plan.json",quote="不存在的引用"),
                    dict(file="plan.json",quote='"id": "TASK-1",'),
                    dict(file="../secret.txt",quote="test"),dict(file="plan.json",quote="TASK-1")):
            notes["TASK-1"]["evidence"] = bad
            with self.assertRaises(ValueError):
                self.review(state,coverage=notes)
        for field in ("derivation","limits","challenges"):
            with self.assertRaises(ValueError):
                self.review(state,**{field:"TODO"})
        self.assertEqual(len(journal(self.work)),1)
        self.assertEqual(self.review(state)["state"],"READY")
        self.assertIn("plan.json",read_json(self.work/journal(self.work)[-1]["proof"])["reference_hashes"])

    def test_cross_revision_closure_requires_evidence_and_nonblockers_can_wait(self):
        self.manual()
        old = self.prepare()
        issue = dict(id="PC-1",severity="P1",blocking=True,trigger="庫存不足",impact="部分扣帳",
                     evidence="TASK-1",resolution="增加拒絕情境")
        wording = dict(issue,id="PC-2",severity="P2",blocking=False,trigger="數量說明不足")
        self.review(old, verdict="FAIL", findings=[issue,wording])
        self.assertEqual(self.op("summary")["state"],"BLOCKED")
        self.plan["tasks"][0]["action"] = "增加拒絕情境並檢查兩倉餘額"
        new = self.prepare()
        self.assertNotEqual(old["revision"],new["revision"])
        self.assertEqual(new["changeset"]["edited"], ["TASK-1"])
        self.assertEqual(set(self.op("review-template")["open_findings"]), {"PC-1","PC-2"})
        with self.assertRaisesRegex(ValueError,"PC-1"):
            self.review(new)
        with self.assertRaisesRegex(ValueError,"沿用"):
            self.review(new, verdict="FAIL", findings=[dict(issue,id="PC-3")])
        with self.assertRaisesRegex(ValueError,"降級"):
            self.review(new,findings=[dict(issue,severity="P2",blocking=False)])
        fix = dict(fix="加入拒絕情境",verification="核對不足時兩倉餘額不變",
                   evidence=dict(file="plan.json",quote="未修改的文字"))
        with self.assertRaisesRegex(ValueError,"引文"):
            self.review(new,resolutions={"PC-1":fix})
        fix["evidence"]["quote"] = self.plan["tasks"][0]["action"]
        self.assertEqual(self.review(new,resolutions={"PC-1":fix})["state"], "READY")
        self.assertEqual(list(self.op("status",brief=True)["open_findings"]["plan-review"]), ["PC-2"])
        self.assertFalse(self.op("summary")["can_begin"])

    def test_brief_resume_and_summary_do_not_promote_decisions_or_change_files(self):
        self.manual()
        self.ledger["decisions"] += [scope("Q-04 選擇定期補漏")]
        ready = self.review(self.prepare())
        write(self.work/"FOLLOW-UP.md","4/4 已回覆".encode())
        before = {f:file_hash(f) for f in self.work.rglob("*") if f.is_file()}
        with patch("workflow.run_product",side_effect=AssertionError), patch("workflow.write",side_effect=AssertionError):
            brief = self.op("status",brief=True)
            self.assertIn("Q-04 選擇定期補漏",brief["decisions"])
            self.assertEqual(brief["follow_up"], "FOLLOW-UP.md")
            self.assertEqual((brief["target"],brief["can_begin"]), ("plan",False))
            self.assertNotIn("runs",brief)
            self.assertEqual(self.op("summary")["state"],"PLAN READY")
            self.assertEqual(self.op("status",explain=True)["changed_inputs"],[])
            self.assertEqual(self.op("revision-template")["base"],ready["revision"])
        self.assertEqual(before,{f:file_hash(f) for f in self.work.rglob("*") if f.is_file()})
        self.op("authorize",revision=ready["revision"],source="reply",quote="請實作")
        self.assertTrue(self.op("summary")["can_begin"])
        self.assertIn("尚未開工",self.op("summary")["message"])
        self.op("begin",revision=ready["revision"])
        self.assertEqual(self.op("status",brief=True)["target"],"implementation")

    def test_explain_scope_and_invalid_draft_before_replanning(self):
        self.manual()
        self.start()
        self.assertEqual(self.op("preflight",task="TASK-1",path=["stock.py"])["outside"],[])
        self.assertEqual(self.op("preflight",task="TASK-1",path=["Enums.cs"])["state"],"BLOCKED")
        self.code()
        write(self.root/"KeyVersionRecord.cs",b"class Record {}")
        self.plan["tasks"][0]["action"] += " 改介面"
        write(self.work/"plan.json",encode(self.plan))
        write(self.work/"context.md",b"new scope")
        info = self.op("status",explain=True)
        self.assertEqual(info["state"],"BLOCKED")
        self.assertEqual(info["target"],"implementation")
        self.assertFalse(info["authorization_valid"])
        self.assertFalse(info["can_begin"])
        self.assertEqual(info["scope"]["app"]["outside"],["KeyVersionRecord.cs"])
        self.assertEqual(info["revision_changes"]["edited"],["TASK-1"])
        self.assertEqual(info["revision_changes"]["affected"]["TEST"],["TEST-1"])
        self.assertIn("context.md",info["changed_inputs"])
        self.assertIn("plan.json",info["changed_inputs"])
        self.assertIn("replan",info["next"])
        self.assertEqual(self.op("summary")["state"],"BLOCKED")
        self.assertEqual(self.op("revision-template")["changes"],info["revision_changes"])
        self.assertEqual(self.op("status",brief=True)["missing"],["TEST-1"])
        with self.assertRaises(ValueError):
            self.op("preflight",task="TASK-1",path=["stock.py"])

    def test_legacy_begin_without_authorization_never_changes_resume_target(self):
        from delivery import append
        self.manual()
        ready = self.review(self.prepare())
        append(self.work,journal(self.work),"begin",revision=ready["revision"],request="請實作")
        for invalid_input in (False, True):
            if invalid_input:
                write(self.work/"context.md",b"stale")
            for view in (self.op("status",brief=True), self.op("status",explain=True), self.op("summary")):
                self.assertEqual(view["state"],"BLOCKED")
                self.assertEqual(view["target"],"plan")
                self.assertFalse(view["can_begin"])
                self.assertTrue(view["unconfirmed_start"])
                self.assertIn("重新規劃後須確認授權",view["blockers"][-1])

    def test_status_views_do_not_recover_pending_publication_or_corrupt_history(self):
        self.manual()
        self.prepare()
        marker = self.work/".plan-pending.json"
        write(marker,b"{}")
        for view in (self.op("summary"),self.op("status",brief=True),self.op("status",explain=True)):
            self.assertEqual(view["state"],"BLOCKED")
            self.assertIn("中斷",view["reason"])
            self.assertEqual(marker.read_bytes(),b"{}")
        marker.unlink()
        write(self.work/"progress.jsonl",b"not json\n")
        self.assertEqual(self.op("summary")["state"],"BLOCKED")

    def test_only_deferred_observations_can_be_planned(self):
        ac = self.manual()
        ac.pop("after_implementation")
        self.assertEqual(self.prepare()["state"], "BLOCKED")
        ac["after_implementation"] = True
        status = self.prepare()
        self.assertEqual(status["specification"], "UNVERIFIED")
        self.assertEqual(self.review(status)["state"], "READY")
        report = read_json(self.v/"results.json")
        next(r for r in report["checks"] if r["engine"]=="manual")["detail"] = "實證檔變更"
        self.assertTrue(readiness(self.ledger, report)[1])

    def test_follow_up_replies_preserve_blocked_plan_until_replanned_and_reviewed(self):
        skill = Path(install(self.root)["destination"])
        self.manual(human=True)
        self.ledger["questions"]=[question("AC-1 要核對哪一種畫面？")]
        blocked = self.prepare()
        self.assertEqual(blocked["state"], "BLOCKED")
        plan = self.work / "PLAN.md"
        draft = plan.read_bytes()
        sheet = self.work / "FOLLOW-UP.md"
        self.assertFalse(sheet.exists())

        # Only the agent edits the sheet. Even a fully answered copy cannot approve a plan.
        replies = (skill / "assets/follow-up.md").read_bytes()
        for answer in ("A-01 已提供倉庫清單", "Q-01 核對兩倉餘額畫面"):
            replies += ("\n" + answer + "\n").encode()
            write(sheet, replies)
            self.assertEqual(self.op("status"), blocked)
            self.assertEqual(plan.read_bytes(), draft)
        with self.assertRaisesRegex(ValueError, "阻擋"):
            self.review(blocked)

        decision = "Q-01 依倉管回覆，AC-1 核對兩倉餘額畫面"
        self.ledger["questions"].clear()
        self.ledger["decisions"].append(scope(decision))
        self.ledger["acceptance"][0]["manual"] = "實作後核對兩倉餘額畫面"
        revised = self.prepare()
        self.assertNotEqual(revised["revision"], blocked["revision"])
        self.assertEqual(revised["state"], "PENDING")
        self.assertEqual(self.review(revised)["state"], "READY")
        self.assertIn(decision, plan.read_text("utf-8"))
        self.assertEqual(sheet.read_bytes(), replies)

    def test_human_receipt_and_source_freshness(self):
        self.manual(human=True)
        self.start()
        self.code()
        info = self.op("status")
        with self.assertRaises(ValueError):
            self.op("accept")
        record = self.work / "observed.txt"
        record.write_text("correct",encoding="utf8")
        data = dict(id="TEST-1", by="fixture", subject=info["subject"], observed="correct",
                    file=record.name, sha256=file_hash(record), result="PASS")
        write(self.work/"manual.json", encode(data))
        with self.assertRaisesRegex(ValueError,"人工觀測"):
            self.op("observe",file="manual.json")
        data["observations"]=[dict(claim=k,case="CASE-UI",observed="觀測 "+k,result="PASS")
                              for k in self.plan["tasks"][0]["claims"]]
        write(self.work/"manual.json",encode(data))
        info = self.op("observe",file="manual.json")
        entry, = self.op("trace")["feature_map"]["CASE-UI"]["evidence"]
        self.assertEqual(entry["artifact"], dict(file=record.name, sha256=file_hash(record)))
        self.assertEqual({v["observed"] for v in entry["observations"]}, {v["observed"] for v in data["observations"]})
        self.review(info,True)
        self.assertEqual(self.op("accept")["state"],"ACCEPTED")
        record.write_text("changed",encoding="utf8")
        self.assertIn("TEST-1",self.op("status")["missing"])
        self.assertNotIn("artifact", self.op("trace")["feature_map"]["CASE-UI"]["evidence"][0])
        self.assertEqual(self.op("summary")["checks"]["TEST-1"]["result"],"UNVERIFIED")

    def test_bugfix_ui_needs_baseline_and_control(self):
        ac = self.manual(human=True)
        self.ledger.update(kind="bugfix", sources=["request.json","old.txt"])
        (self.work/"old.txt").write_text("old observation")
        ac.update(role="reproduce", baseline="old.txt", before="wrong")
        with self.assertRaises(ValueError):
            reconcile(self.ledger)
        self.ledger["acceptance"].append(dict(ac, id="AC-2", case_id="CASE-P",role="preserve", before="ok", then="ok"))
        self.ledger["claims"].append(dict(self.ledger["claims"][0],id="CLAIM-P",req=ac["req"],ac="AC-2",cases=["CASE-P"]))
        self.ledger["rules"][0]["claims"].append("CLAIM-P")
        self.plan["tasks"][0]["claims"]=self.plan["tasks"][0]["claims"]+["CLAIM-P"]
        d=self.ledger["development"]["backend"][0]
        d["ac"].append("AC-2")
        d["bindings"]["response"].append("CLAIM-P")
        self.plan["summary_cases"].append("CASE-P")
        self.plan["checks"][0]["cases"].append("CASE-P")
        self.plan["checks"][0]["assertions"].append(dict(claims=["CLAIM-P"],tests=["CASE-P"],observe="正常"))
        self.plan["tasks"][0]["ac"].append("AC-2")
        self.plan["checks"][0]["ac"].append("AC-2")
        self.start()
        self.ledger["acceptance"][1]["before"] = "wrong"
        with self.assertRaises(ValueError):
            reconcile(self.ledger)

    def test_changed_source_allowed_only_in_declared_scope(self):
        self.manual()
        self.ledger.update(kind="refactor", sources=["request.json","../../../stock.py"])
        self.ledger["acceptance"][0].update(role="preserve",baseline="../../../stock.py",
                                             before="same",then="same")
        (self.root/"stock.py").write_text("before")
        self.start()
        self.code()
        self.assertEqual(self.op("status")["phase"], "verification")
        (self.root/"surprise.py").write_text("drift")
        with self.assertRaisesRegex(ValueError,"超出"):
            self.op("status")

    def test_multirepo_consumer(self):
        self.manual()
        for d in ("service","consumer"):
            (self.root/d).mkdir()
        self.plan["repos"][0]["path"]="service"
        self.plan["repos"].append(dict(id="client",path="consumer",mode="verify",ac=["AC-1"],impact="API caller"))
        self.plan["checks"].append(dict(self.plan["checks"][0],id="TEST-2",repo="client"))
        self.code(self.root/"consumer")
        self.start()
        self.code(self.root/"service")
        half = self.op("test",only="TEST-1")
        self.assertEqual(half["missing"],["TEST-2"])
        ok = self.op("test",only="TEST-2")
        self.assertEqual(ok["phase"],"implementation-review")
        (self.root/"consumer/stock.py").write_text("unexpected")
        with self.assertRaisesRegex(ValueError,"client"):
            self.op("status")

    def test_orphans_dependencies_and_path_bounds(self):
        for field, value in (("ac", ["bad"]),("paths",["../x"]),("paths",[".git/config"]),
                             ("depends",["TASK-1"]),("repo","unknown")):
            copy = deepcopy(self.plan)
            copy["tasks"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(self.work,copy,self.ledger)
        for name in ("/absolute","../x", "C:/temp", ".", "a//b", "con.txt", "a\\b"):
            with self.assertRaises(ValueError):
                child(self.root,name)

    def test_no_silent_overwrite(self):
        self.manual()
        pending = self.prepare()
        (self.work/"PLAN.md").write_text("human draft")
        with self.assertRaisesRegex(ValueError,"PLAN.md"):
            self.review(pending)
        with self.assertRaises(ValueError):
            self.op("example")

    def test_no_implementation_without_review_and_authorization(self):
        self.manual()
        info = self.prepare()
        with self.assertRaises(ValueError):
            self.op("begin",revision=info["revision"],request="please build")
        for args in (dict(subject="stale"), dict(coverage={}), dict(mode="self",reason=""),
                     dict(findings=[dict(id="F",severity="P1",trigger="x",impact="y",
                                        evidence="z",resolution="pending",blocking=False)])):
            with self.assertRaises(ValueError):
                self.review(info,**args)
        self.review(info)
        with self.assertRaises(ValueError):
            self.op("begin",revision=info["revision"],request="")
        with self.assertRaises(ValueError):
            self.op("begin",revision="different",request="please build")

    def test_decisions_do_not_grant_permission_and_revision_must_match(self):
        self.manual()
        self.plan["request"] = "我想要實作一個功能是.net sdk的金鑰和設定檔的自動輪替機制"
        import intake
        write(self.work/"request.json",encode(intake.collect(self.root,self.plan["request"],[])))
        self.plan["source_map"]=[dict(id="SRC-1",quote=self.plan["request"],req=["REQ-1","REQ-2"])]
        self.ledger["decisions"] = [scope(label,n) for n,label in enumerate(["Q-01 A", "Q-02 A", "Q-03 對稱金鑰", "Q-04 CTS 推送版本通知"])]
        for rule in self.ledger["rules"]:
            rule.update(source="SRC-1",quote=self.plan["request"])
        pending = self.prepare()
        revision = pending["revision"]
        with self.assertRaises(ValueError):
            self.op("authorize", revision=revision, source="reply", quote="請實作")
        ready = self.review(pending)
        self.assertEqual((ready["target"], ready["can_begin"]), ("plan", False))
        with self.assertRaises(ValueError):
            self.op("begin", revision=revision, request="Implement approved .NET SDK key/config rotation plan")
        for quote in [self.plan["request"], "Q-04 CTS 推送版本通知", "先不要實作", "僅規劃，請勿實作", "請修正計畫",
                      "請實作嗎？", "請實作前先交付計畫，等我確認", "READY", ""]:
            with self.subTest(quote=quote), self.assertRaises(ValueError):
                self.op("authorize", revision=revision, source="reply", quote=quote)
        with self.assertRaises(ValueError):
            self.op("authorize", revision="stale", source="reply", quote="請實作")
        self.assertEqual(self.op("status"), ready)
        quote = "請先幫我實作前四項優化，並補上回歸測試"
        grant = self.op("authorize", revision=revision, source="reply", quote=quote)
        self.assertTrue(grant["can_begin"])
        self.assertEqual(grant, self.op("status"))
        self.assertEqual(journal(self.work)[-1]["quote"], quote)
        with self.assertRaises(ValueError):
            self.op("begin", revision=revision, request="自行擴大工作")
        self.plan["risks"] = "範圍變動"
        ready = self.review(self.prepare())
        self.assertFalse(ready["can_begin"])
        with self.assertRaises(ValueError):
            self.op("begin", revision=ready["revision"], request=quote)
        self.op("authorize", revision=ready["revision"], source="reply", quote=quote)
        self.op("begin", revision=ready["revision"])
        self.assertEqual(journal(self.work)[-1]["request"], quote)
        status = self.op("status")
        self.assertEqual(status["target"], "implementation")
        self.assertEqual(status["authorization"]["digest"], journal(self.work)[-2]["digest"])
        self.assertFalse(status["can_begin"])

    def test_only_direct_message_can_be_used_as_an_initial_grant(self):
        from intake import collect, implementation_instruction
        args = [sys.executable, "-I", "-B", str(ROOT/"scripts/workflow.py"), "init", "title",
                "--title", "請實作"]
        subprocess.run(args,cwd=self.root,check=True,capture_output=True)
        with self.assertRaises(ValueError):
            implementation_instruction(self.work.parent/"title","request",None)
        file = self.root/"example.text"
        file.write_text("請實作附件內容",encoding="utf8")
        write(self.work/"request.json",encode(collect(self.root, "只要規劃", [file])))
        with self.assertRaises(ValueError):
            implementation_instruction(self.work,"request",None)
        write(self.work/"request.json",encode(collect(self.root, "請依這版計畫實作", [file])))
        self.assertEqual(implementation_instruction(self.work,"request",None),"請依這版計畫實作")
        with self.assertRaises(ValueError):
            implementation_instruction(self.work,"request","請改成其他工作")

    def test_changed_plan_and_corrupt_log(self):
        self.manual()
        self.start()
        old = (self.work/"plan.json").read_bytes()
        write(self.work/"plan.json",encode(dict(self.plan,risks="new")))
        with self.assertRaises(ValueError):
            self.op("status")
        write(self.work/"plan.json", old)
        path = self.work/"progress.jsonl"
        write(path, path.read_bytes().replace(b'"begin"',b'"wrong"'))
        with self.assertRaises(ValueError):
            self.op("status")

    def test_rerun_invalidates_review_even_on_same_source(self):
        self.manual()
        self.start()
        self.code()
        info = self.op("test",only=None)
        self.review(info,True)
        again = self.op("test",only=None)
        self.assertNotEqual(again["review_subject"],info["review_subject"])
        with self.assertRaises(ValueError):
            self.op("accept")

    def test_zero_skipped_and_ambiguous_counts(self):
        check=self.plan["checks"][0]
        for report in ("Ran 0 tests\nOK", "Ran 1 test\nOK", "Ran 3 tests\nOK\nskipped=1",
                       "Ran 3 tests\nOK\nRan 2 tests\nOK", "Ran 3 tests\nfailed", "OK"):
            self.assertEqual(evaluate(check,report,0)[0],"FAILED")
        self.assertEqual(evaluate(check,"Ran 3 tests\nOK",1)[0],"FAILED")

    def test_dry_install_preserves_neighbor_and_local_edits(self):
        self.assertEqual(install(self.root,True)["action"],"install")
        self.assertFalse((self.root/".agents").exists())
        dest=Path(install(self.root)["destination"])
        marker=dest.parent/"other-skill"
        marker.mkdir()
        self.assertEqual(install(self.root)["action"],"current")
        (dest/"SKILL.md").write_text("mine",encoding="utf8")
        with self.assertRaises(ValueError):
            install(self.root)
        self.assertTrue(marker.is_dir())

    def test_greenfield_initialization_and_status_pure(self):
        cmd=[sys.executable,"-I","-B",str(ROOT/"scripts/workflow.py")]
        subprocess.run(cmd+["init","new-one","--title","新功能"],cwd=self.root,check=True,capture_output=True)
        before=snapshot({"project":self.root})
        data=json.loads(subprocess.check_output(cmd+["status","new-one"],cwd=self.root))
        self.assertEqual(data["phase"],"discovery")
        self.assertEqual(before,snapshot({"project":self.root}))
        self.assertFalse((self.root/".verify-requirements").exists())

    def test_fresh_python_bytecode_required(self):
        self.manual()
        self.start()
        self.code()
        stock = self.root / "stock.py"
        py_compile.compile(str(stock), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        stat = stock.stat()
        stock.write_text(PRODUCT.replace("a-n", "a+n"), encoding="utf8")
        os.utime(stock, ns=(stat.st_atime_ns,stat.st_mtime_ns))
        self.assertEqual(self.op("test",only=None)["state"],"FAILED")

    def test_replan_after_product_changes_keeps_origin(self):
        self.manual()
        self.start()
        self.code()
        self.plan["risks"]="revised"
        self.ledger["sources"].append("../../../stock.py")
        write(self.work/"plan.json",encode(self.plan))
        info=self.prepare()
        self.review(info)
        self.op("authorize",revision=info["revision"],source="reply",quote="請實作")
        self.op("begin",revision=info["revision"])
        self.assertEqual(self.op("test",only=None)["phase"],"implementation-review")

    def test_revisions_have_separate_review_limits(self):
        self.manual()
        for i in range(4):
            self.plan["risks"]=str(i)
            self.assertEqual(self.review(self.prepare())["state"],"READY")

    def test_allowed_rename_survives_original_source_removal(self):
        self.manual()
        self.ledger["sources"]=["request.json","../../../old.py"]
        self.plan["tasks"][0]["paths"].append("old.py")
        (self.root/"old.py").write_text(PRODUCT)
        self.start()
        (self.root/"old.py").rename(self.root/"stock.py")
        self.assertEqual(self.op("status")["changes"]["app"],["old.py","stock.py"])

    def test_preflight_refuses_started_or_legacy_projects(self):
        self.manual()
        self.assertEqual(self.op("preflight")["state"],"READY")
        self.start()
        with self.assertRaises(ValueError):
            self.op("preflight")
        (self.work/"progress.jsonl").unlink()
        (self.work/"plan.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.op("preflight")

    def test_independent_checks_continue_on_missing_service_but_stop_on_input_change(self):
        self.manual()
        unit = self.plan["checks"][0]
        self.plan["checks"].insert(0,dict(unit,id="TEST-SQL",requires=["testcontainers"]))
        self.start()
        self.code()
        unavailable = dict(result="UNVERIFIED",reason="Docker unavailable",count=0)
        from delivery import run_product
        success = run_product(unit,self.root)
        with patch("workflow.run_product",side_effect=[unavailable,success]) as run:
            state = self.op("test",only=None)
            self.assertEqual(run.call_count,2)
            self.assertEqual(state["missing"],["TEST-SQL"])
            self.assertEqual(self.op("summary")["checks"]["TEST-1"]["result"],"PASS")
            self.assertEqual(self.op("summary")["checks"]["TEST-SQL"]["reason"],"Docker unavailable")

        def edit(*args):
            write(self.root/"stock.py", b"changed")
            return dict(unavailable)

        with patch("workflow.run_product",side_effect=edit) as run:
            self.op("test",only=None)
            self.assertEqual(run.call_count,1)

    def test_interrupted_publication_recovers_without_overwriting_edits(self):
        self.manual()
        with patch("workflow.append",side_effect=OSError("interruption")), self.assertRaises(OSError):
            self.prepare()
        self.assertEqual(self.op("plan")["state"],"PENDING")
        with patch("workflow.append",side_effect=OSError("interruption")), self.assertRaises(OSError):
            self.review(self.op("status"))
        (self.work/"PLAN.md").write_text("human")
        with self.assertRaisesRegex(ValueError,"額外變更"):
            self.op("plan")

    def test_incomplete_receipt_cannot_be_postponed(self):
        self.manual()
        write(self.v/"evidence.json",encode({"AC-1":{"by":"tester","result":"fail","observed":"broken"}}))
        self.assertEqual(self.prepare()["state"],"BLOCKED")

    def test_preplan_status_returns_to_earliest_gap(self):
        self.manual()
        self.ledger["questions"]=[question("問")]
        write(self.v/"ledger.json",encode(self.ledger))
        self.assertEqual(self.op("status")["phase"],"discovery")
        self.ledger["questions"]=[]
        self.ledger["acceptance"][0]["req"]=["bad"]
        write(self.v/"ledger.json",encode(self.ledger))
        report,doc=generate(self.work,90)
        publish(self.work,report,doc)
        self.assertEqual(self.op("status")["phase"],"specification")

    def test_pending_spec_invalidates_product_gate(self):
        self.manual()
        self.start()
        self.code()
        self.review(self.op("test",only=None),True)
        (self.v/".publish-pending.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"規格發布中斷"):
            self.op("accept")

    def test_git_snapshot_tracks_untracked_and_staged(self):
        repo=self.root/"git"
        repo.mkdir()
        subprocess.run(["git","init","-q"],cwd=repo,check=True)
        self.code(repo)
        subprocess.run(["git","add","stock.py"],cwd=repo,check=True)
        self.assertEqual(set(snapshot({"repo":repo})["repo"]),{"stock.py","test_stock.py"})
        (repo/"stock.py").unlink()
        self.assertEqual(set(snapshot({"repo":repo})["repo"]),{"test_stock.py"})

    def test_git_subdirectory_scope_build_churn_and_tracked_output(self):
        repo = self.root/"product"
        repo.mkdir()
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)
        git("init", "-q")
        (repo/".gitignore").write_text("bin/\nobj/\n")
        (repo/"src/bin").mkdir(parents=True)
        (repo/"src/obj").mkdir()
        (repo/"src/bin/tracked.cs").write_text("1")
        (repo/"src/程式.cs").write_text("a", encoding="utf8")
        (self.root/"sibling.txt").write_text("outside")
        git("add", "-f", "product/src/bin/tracked.cs")
        git("add", "product/src/程式.cs", "product/.gitignore")
        git("-c", "user.email=test@example.org", "-c", "user.name=Fixture", "commit", "-qm", "base")
        self.code(repo)
        files = snapshot({"app":repo})
        self.assertEqual(set(files["app"]), {".gitignore","stock.py","test_stock.py","src/程式.cs","src/bin/tracked.cs"})
        (repo/"src/bin/output.dll").write_bytes(b"compiled")
        (repo/"src/obj/restore.json").write_text("{}")
        self.assertEqual(files, snapshot({"app":repo}))
        (repo/"src/程式.cs").write_text("b")
        self.assertNotEqual(files, snapshot({"app":repo}))
        (repo/"src/bin/tracked.cs").unlink()
        self.assertNotIn("src/bin/tracked.cs", snapshot({"app":repo})["app"])
        with tempfile.TemporaryDirectory() as folder:
            other = Path(folder).resolve()/"linked"
            git("worktree", "add", "--detach", str(other))
            self.assertTrue((other/".git").is_file())
            (other/"product/src/bin/generated").write_bytes(b"x")
            self.assertEqual(set(snapshot({"linked":other/"product"})["linked"]), {".gitignore","src/程式.cs","src/bin/tracked.cs"})
        with patch("workspace.subprocess.run",side_effect=FileNotFoundError("git")):
            with self.assertRaises((ValueError, OSError)):
                snapshot({"repo":repo})
        with patch("workspace.subprocess.run",side_effect=[
                subprocess.CompletedProcess([],0,b"true"),subprocess.CompletedProcess([],1,b"")]):
            with self.assertRaisesRegex(ValueError,"Git"):
                snapshot({"repo":repo})

    def test_artifacts_must_be_explicit_and_bounded_without_git(self):
        self.manual()
        (self.root/"bin").mkdir()
        (self.root/"bin/customer.py").write_text("source")
        (self.root/"out").mkdir()
        (self.root/"out/build.dll").write_bytes(b"compiled")
        repo = self.plan["repos"][0]
        repo["artifact_dirs"] = ["out/"]
        self.start()
        (self.root/"out/build.dll").write_bytes(b"new")
        self.assertEqual(self.op("status")["phase"], "implementation")
        (self.root/"bin/customer.py").write_text("changed")
        with self.assertRaisesRegex(ValueError, "超出"):
            self.op("status")
        for name in ("../", "./", "stock.py", "docs/specs/", ".harness/", ".harness/specs/"):
            repo["artifact_dirs"] = [name]
            with self.assertRaises(ValueError):
                validate(self.work,self.plan,self.ledger)

    def test_legacy_git_subdirectory_replan_preserves_old_snapshot(self):
        from replan import compare, product_origin
        from workspace import hash_object
        product = self.root/"product"
        product.mkdir()
        self.plan["repos"][0]["path"] = "product"
        subprocess.run(["git","init","-q",str(self.root)],check=True)
        (product/".gitignore").write_text("bin/\nobj/\n")
        roots = {"app":product}
        base = snapshot(roots)
        base["app"].update({"src/bin/old.dll":"binary","src/obj/old.json":"cache","src/other.cs":"removed"})
        legacy = dict(base=base, plan=self.plan)
        revision = hash_object(legacy)
        events = [dict(event="plan",revision=revision,frozen="old"),dict(event="begin",revision=revision)]
        with patch("replan.archived",return_value=legacy):
            original, scope = compare(self.work,events,self.plan,roots,snapshot(roots))
            self.assertEqual(scope["impact"]["app"]["artifacts"],["src/bin/old.dll","src/obj/old.json"])
            self.assertEqual(scope["impact"]["app"]["outside"],["src/other.cs"])
            projected = product_origin(dict(origin=original["base"],replan=scope))
            self.assertNotIn("src/bin/old.dll",projected["app"])
            self.assertIn("src/other.cs",projected["app"])
            self.assertEqual(hash_object(legacy),revision)
            (product/".gitignore").write_text("bin/\nobj/\nsrc/\n")
            with self.assertRaisesRegex(ValueError,"忽略規則"):
                compare(self.work,events,self.plan,roots,snapshot(roots))
