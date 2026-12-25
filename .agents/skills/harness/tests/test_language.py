"""Exercise the public v6 workflow using synthetic replies in disposable projects."""
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import glossary
import inquiry
import traceability
from reconcile import read_json
from report import encode, write
from verify import generate
from workflow import workflow
from workspace import snapshot


class Language(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.catalog = self.root / glossary.CATALOG
        self.create("demo")

    def cmd(self, op, **opts):
        return workflow(self.root, Namespace(work=self.work.name, command=op, **opts))

    def create(self, name, op="init"):
        self.work = self.root / ".harness/specs" / name
        self.cmd(op, kind="feature", title="會員顯示名稱，原型稱暱稱，又稱會員名稱。")
        self.path = self.work / "verification/ledger.json"
        self.ledger = read_json(self.path)
        self.lang = self.ledger["language"]

    def inventory(self):
        self.lang.update(reviewed=True, items=[
            dict(id="TERM-1", context="會員管理", name="顯示名稱", definition="公開顯示的名字",
                 distinct=["登入帳號"], source="request.json", quote="顯示名稱"),
            dict(id="ALIAS-1", term="TERM-1", name="暱稱", source="request.json", quote="暱稱"),
            dict(id="ALIAS-2", term="TERM-1", name="會員名稱", source="request.json", quote="會員名稱"),
            dict(id="TECH-1", term="TERM-1", name="displayName", role="field",
                 owner="會員表單", source="request.json", quote="顯示名稱")])
        return self.save()

    def save(self):
        write(self.path, encode(self.ledger))
        return self.cmd("explore")["language"]

    def reply(self, count=None, choice="A"):
        info = self.cmd("follow-up")
        questions = info["language"]["questions"][:count]
        answers = [dict(id=q["id"], source="reply", choice=choice, quote=q["id"]+" 選 "+choice) for q in questions]
        packet = dict(work=self.work.name,revision=info["revision"],answers=answers)
        write(self.work/"input.json", encode(packet))
        return self.cmd("resolve",file="input.json")["language"]

    def test_draft_must_inventory_and_explain_no_domain(self):
        self.assertEqual(self.cmd("status",brief=True)["language"]["state"], "DRAFT")
        self.assertIn("language", self.cmd("preflight")["blocked"]["planning"])
        self.lang["reviewed"] = True
        self.assertEqual(self.save()["state"], "BLOCKED")
        self.lang["none"] = "合成測試，純格式整理"
        self.assertEqual(self.save()["state"], "READY")
        self.assertIsNone(self.cmd("glossary")["proposal"])

    def test_every_item_has_an_individual_revision_bound_decision(self):
        view = self.inventory()
        self.assertEqual((view["state"],len(view["pending"])), ("WAITING_DECISION",4))
        sheet = self.cmd("follow-up",write=True)
        body = (self.work/sheet["file"]).read_text("utf-8")
        for s in ["業務詞彙","業務別名","技術名稱","顯示名稱","會員名稱","暱稱","displayName"]:
            self.assertIn(s, body)
        partial = self.reply(2)
        self.assertEqual((partial["confirmed"],len(partial["questions"])),(2,2))
        with self.assertRaisesRegex(ValueError,"版本"):
            self.cmd("resolve",file="input.json")
        self.assertEqual(self.cmd("status",brief=True)["state"], "WAITING_DECISION")
        self.assertEqual(self.reply()["state"], "READY")
        self.assertFalse(self.cmd("glossary")["can_begin"])
        self.assertFalse(self.catalog.exists())
        self.lang["items"][0]["definition"] += "，隱藏姓氏"
        fresh = self.save()
        self.assertEqual(len(fresh["questions"]),4)
        self.assertTrue(set(view["pending"]).isdisjoint(fresh["pending"]))

    def test_sheet_and_glossary_share_meaning_and_distinctions(self):
        self.inventory()
        self.lang["items"][0].update(english="Display Name", definition="公開顯示的名字。")
        self.save()
        draft = self.cmd("follow-up", write=True)
        for body in [(self.work / draft["file"]).read_text("utf-8"), self.cmd("glossary")["markdown"]]:
            self.assertIn("英文名「Display Name」。公開顯示的名字。不可混用「登入帳號」。", body)
            self.assertNotIn("。。", body)

    def test_rejection_reopens_only_the_changed_alias(self):
        self.inventory()
        self.reply(1)
        rejected = self.reply(1,"B")
        self.assertEqual(rejected["state"],"BLOCKED")
        self.assertEqual(rejected["rows"][1]["state"],"rejected")
        self.lang["items"][1]["name"] = "對外暱稱"
        changed = self.save()
        self.assertEqual(changed["confirmed"],1)
        self.assertEqual(len(changed["pending"]),3)
        self.assertEqual(self.reply()["state"],"READY")

    def test_conflicts_separate_contexts_and_invalid_evidence(self):
        self.inventory()
        second = dict(self.lang["items"][0], id="TERM-2",definition="發票列印名稱")
        self.lang["items"].append(second)
        self.assertIn("衝突","".join(self.save()["gaps"]))
        second["context"]="發票"
        self.assertFalse(self.save()["gaps"])
        self.lang["items"][1]["name"] = "登入帳號"
        self.assertIn("不可混用","".join(self.save()["gaps"]))
        self.lang["items"][1].update(name="暱稱", quote="不存在")
        self.assertIn("引文","".join(self.save()["gaps"]))
        self.lang["items"][1]["approved"]=True
        with self.assertRaisesRegex(ValueError,"未知詞彙欄位"):
            self.save()

    def test_separate_publication_consent_reuse_and_snapshot_isolation(self):
        self.inventory()
        self.assertIsNone(self.cmd("glossary")["proposal"])
        self.reply()
        before = snapshot({"app":self.root})
        preview = self.cmd("glossary")
        self.assertEqual(len(preview["changes"]),4)
        with self.assertRaisesRegex(ValueError,"另行"):
            self.cmd("glossary",apply=preview["proposal"],quote="Q-01 選 A")
        self.assertFalse(self.catalog.exists())
        result = self.cmd("glossary",apply=preview["proposal"],quote=glossary.CONSENT)
        self.assertEqual(result["state"],"UPDATED")
        self.assertEqual(before, snapshot({"app":self.root}))
        self.assertIsNone(self.cmd("glossary")["proposal"])
        self.create("next")
        self.assertIn("ALIAS-1", self.cmd("glossary")["language"]["matches"])
        reused = self.inventory()
        self.assertEqual(reused["state"],"READY")
        self.assertTrue(all(r["state"]=="reused" for r in reused["rows"]))
        self.lang["items"][3]["name"] = "nickname"
        self.assertEqual(len(self.save()["pending"]),1)
        self.reply()
        pending=self.cmd("glossary")["proposal"]
        old = read_json(self.catalog)
        old["publication"]["work"]="concurrent"
        write(self.catalog,encode(old))
        with self.assertRaisesRegex(ValueError,"失效"):
            self.cmd("glossary",apply=pending,quote=glossary.CONSENT)
        self.assertEqual(read_json(self.catalog),old)
        self.assertEqual(self.cmd("explore")["language"]["state"],"READY")
        write(self.work/glossary.BASE,encode(old))
        with self.assertRaisesRegex(ValueError,"基準"):
            self.cmd("explore")

    def test_identically_spelled_fields_have_separate_owners_across_layers(self):
        self.create("member","member-example")
        self.assertEqual(self.save()["state"], "READY")
        backend = self.ledger["development"]["backend"][0]
        backend["technical"][0] = "TECH-001"
        self.assertIn("按各層擁有者分開核定", "".join(self.save()["gaps"]))

    def test_new_api_dto_symbol_enum_and_unapproved_mapping_block_existing_design(self):
        self.create("member","member-example")
        backend = self.ledger["development"]["backend"][0]
        backend.update(endpoint="PATCH /me/name", symbol="rename", names={"dto":["ProfileDto"]})
        backend["fields"][0]["enum"]=["active"]
        self.ledger["acceptance"][0]["contracts"][0]["term"]="TERM-002"
        errors = "".join(self.save()["gaps"])
        for label in ("PATCH /me/name","rename","ProfileDto","active","標準業務名稱"):
            self.assertIn(label,errors)
        self.assertEqual(self.cmd("preflight")["state"],"BLOCKED")

    def test_direct_execution_never_runs_model_or_creates_a_plan_while_pending(self):
        self.create("transfer","example")
        self.lang["items"].append(dict(id="ALIAS-002",term="TERM-001",name="轉倉",
                                      source="SRC-1",quote="調撥"))
        self.assertEqual(self.save()["state"],"WAITING_DECISION")
        with patch("verify.run_engine",side_effect=AssertionError("engine ran")):
            with self.assertRaisesRegex(ValueError,"WAITING_DECISION"):
                generate(self.work,1)
        for op in ("begin","authorize","plan"):
            with self.assertRaisesRegex(ValueError,"WAITING_DECISION"):
                self.cmd(op)
        for name in ("bootstrap.py","verify.py"):
            proc = subprocess.run([sys.executable,"-I","-B","-X","utf8", SCRIPTS/name,self.work],
                                  cwd=self.root, capture_output=True,timeout=20)
            self.assertEqual(proc.returncode,2)
            self.assertIn(b"WAITING_DECISION",proc.stdout+proc.stderr)
        for name in ("PLAN.md","development-spec.md","verification/results.json"):
            self.assertFalse((self.work/name).exists())
        self.assertFalse((self.root/".verify-requirements").exists())

    def test_revision_propagates_to_scenarios_designs_and_checks(self):
        self.create("member","member-example")
        plan = read_json(self.work/"plan.json")
        old = dict(ledger=deepcopy(self.ledger),plan=plan)
        self.lang["items"][0]["definition"] += "（限本人使用）"
        impact = traceability.difference(old,plan,self.ledger)
        self.assertEqual(impact["edited"],["TERM-001"])
        for kind in ("ALIAS","TECH","RULE","REQ","CLAIM","AC","CASE","FE","BE","DB","TASK","TEST"):
            self.assertTrue(impact["affected"][kind],kind)
        roots={"member":self.work/"sample"}
        self.assertFalse(glossary.product_gaps(old["ledger"],roots))
        write(self.work/"sample/member.py",b"def other(): pass")
        self.assertIn("update_profile","".join(glossary.product_gaps(old["ledger"],roots)))

    def test_direct_contract_declarations_and_new_route_detected_after_edit(self):
        content = ('<form method="post" action="/settings">'
                   '\nclass MemberDto:\n    pass\nCREATE TABLE orders (id INTEGER);')
        self.assertEqual(glossary.declared_names(content), {
            ("api","POST /settings"),("dto","MemberDto"),("table","orders")})
        self.create("transfer","example")
        write(self.root/"stock.py", b'@router.post("/stock")\ndef transfer(): pass')
        hunks = {"CHANGE-1":dict(repo="app",path="stock.py",before=None,after="sha",binary=False)}
        self.assertIn("POST /stock", "".join(glossary.product_gaps(
            self.ledger,{"app":self.root},self.work,hunks,{})))

    def test_wrong_source_and_manually_filled_sheet(self):
        self.inventory()
        draft=self.cmd("follow-up",write=True)
        sheet=self.work/draft["file"]
        original=sheet.read_text("utf-8")
        write(sheet, original.replace("＿＿＿＿","A",1).encode())
        q=draft["language"]["pending"][0]
        packet=dict(work="demo",revision=draft["revision"],answers=[
            dict(id=q,choice="B",quote="B",source=sheet.name)])
        write(self.work/"reply.json",encode(packet))
        with self.assertRaisesRegex(ValueError,"完整填答"):
            self.cmd("resolve",file="reply.json")
        packet["answers"][0].update(choice="A",quote="A")
        write(self.work/"reply.json",encode(packet))
        reply=self.cmd("resolve",file="reply.json")
        self.assertEqual(reply["language"]["confirmed"],1)
        self.assertEqual(reply["answers"][0]["decision"]["item"],"TERM-1")
        self.assertEqual(self.cmd("follow-up",write=True)["file"],"FOLLOW-UP.pending.md")

    def test_no_overwrite_on_shared_alias_conflict(self):
        self.inventory()
        self.reply()
        self.cmd("glossary",apply=self.cmd("glossary")["proposal"],quote=glossary.CONSENT)
        before = self.catalog.read_bytes()
        self.create("other")
        self.lang.update(reviewed=True,items=[
            dict(id="TERM-2",context="會員管理", name="暱稱",definition="僅限站內搜尋",
                 source="request.json",quote="暱稱")])
        self.save()
        self.reply()
        view=self.cmd("glossary")
        self.assertIsNone(view["proposal"])
        self.assertIn("衝突","".join(view["publication_gaps"]))
        self.assertEqual(self.catalog.read_bytes(),before)
