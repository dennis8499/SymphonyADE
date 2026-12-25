"""V3 input, independent contracts, evidence and delivery. Every product is disposable."""
from argparse import Namespace
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

import development
import intake
import traceability
from review_fixtures import question, scope, member_solution
from reconcile import read_json, reconcile
from report import encode, write
from verify import existing, generate, publish
from workflow import workflow
from workspace import coverage_ids, validate
from review_fixtures import synthetic_notes, member_changes


def docx():
    out = BytesIO()
    with ZipFile(out, "w") as f:
        f.writestr("word/document.xml", """<w:document
          xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body><w:p><w:r><w:t>會員名稱</w:t></w:r></w:p>
          <w:tbl><w:tr><w:tc><w:p><w:r><w:t>必填</w:t></w:r></w:p></w:tc>
          <w:tc><w:p><w:r><w:t>100 字</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
          </w:body></w:document>""")
    return out.getvalue()


def pdf(blank=False):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    out = BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=320, height=320)
    if not blank:
        font = DictionaryObject({NameObject(k):NameObject(v) for k, v in
                                 {"/Type":"/Font","/Subtype":"/Type1","/BaseFont":"/Helvetica"}.items()})
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        data = DecodedStreamObject()
        data.set_data(b"BT /F1 12 Tf 24 150 Td (Limit 100) Tj ET")
        page[NameObject("/Contents")] = data
    writer.write(out)
    return out.getvalue()


class Intake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Harness import ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_email_masking_and_source_offsets(self):
        value = "甲.乙+tag@example.org、a@b.co and no@domain; token=secret"
        result = intake.collect(self.root, value, [])
        self.assertEqual(result["request"], "〔電子郵件〕、〔電子郵件〕 and no@domain; token=〔已隱去〕")
        intake.validate(result, result, self.root)
        self.assertEqual(intake.mask_email("09 words without an address"), "09 words without an address")

    def test_input_limit_is_checked_before_masking(self):
        with patch("intake.clean", side_effect=AssertionError("masking oversized input")):
            with self.assertRaisesRegex(ValueError, "過長"):
                intake.collect(self.root, "a" * 500_001, [])
        program = ("import sys; sys.path.insert(0, sys.argv[1]); import intake; "
                   "assert len(intake.collect(__import__('pathlib').Path.cwd(), 'a' * 500000, [])['request']) == 500000")
        result = subprocess.run([sys.executable, "-I", "-B", "-c", program, str(SKILL / "scripts")],
                                cwd=self.root, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf8", "replace"))

    def test_masking_large_email_candidates(self):
        program = (
            "import sys; sys.path.insert(0, sys.argv[1]); import intake; "
            "value = 'a' * 249990 + '@' + 'b' * 249990; "
            "assert intake.clean(value) == value; "
            "assert intake.clean(value + '.co') == '〔電子郵件〕'"
        )
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", program,
                                 str(SKILL / "scripts")], cwd=self.root, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf8", "replace"))

    def test_all_formats_order_locations_redaction_and_form_controls(self):
        data = {"notes.txt": b"\xef\xbb\xbfno write\r\non error", "甲.md":"# 需求\n- 儲存".encode(),
                "req.docx":docx(), "sheet.pdf":pdf(), "page.html":"""<h1>編輯</h1>
                <script>unwanted()</script><style>ignored</style>
                <input name="displayName" required maxlength="100" onclick="unwanted()">
                <select name="status"><option value="A">啟用</option></select><button>送出</button>
                <table><tr><td>欄位</td><td>長度</td></tr></table>""".encode()}
        for name, raw in data.items():
            write(self.root/name, raw)
        with patch("bootstrap.prepare", return_value=sys.executable):
            request = intake.collect(self.root, "a@example.org\n說明", list(data))
        intake.validate(request, request, self.root)
        self.assertEqual([s["name"] for s in request["sources"]], ["輸入文字", *data])
        for part in ("no write\non error", "# 需求\n- 儲存", "會員名稱\n必填 | 100 字", "Limit 100",
                     "name=displayName required maxlength=100", "value=A", "啟用", "送出", "欄位 | 長度"):
            self.assertIn(part, request["request"])
        for part in ("a@example.org", "unwanted", "ignored"):
            self.assertNotIn(part, request["request"])
        labels, = intake.locate(request, [{"quote": request["request"]}])
        self.assertIn("表2列1", labels)
        self.assertIn("sheet.pdf 頁1行1", labels)
        write(self.root/"甲.md", b"edited")
        with self.assertRaisesRegex(ValueError,"重新匯入"):
            intake.validate(request, request, self.root)

    def test_cli_preview_then_change_rejected_before_writing(self):
        cmd = [sys.executable, "-I","-B",SKILL/"scripts/workflow.py"]
        flags = ["x","--request-stdin","--request-file","a.md","--request-file","b.html"]
        write(self.root/"a.md",b"hello")
        write(self.root/"b.html",b"<b>world</b>")
        def run(op, *args):
            return subprocess.run([*cmd,op,*flags,*args], input="中文\n第二行".encode(),
                                  cwd=self.root, capture_output=True)
        before = json.loads(run("preview").stdout)
        self.assertEqual(before["request"],"中文\n第二行\nhello\nworld")
        write(self.root/"b.html",b"changed")
        self.assertEqual(run("init","--preview-hash",before["sha256"]).returncode,2)
        self.assertFalse((self.root/".harness").exists())
        self.assertEqual(run("init").returncode,0)
        work = self.root/".harness/specs/x"
        self.assertEqual(read_json(work/"plan.json")["request"], "中文\n第二行\nhello\nchanged")
        self.assertEqual(read_json(work/"verification/ledger.json")["version"], 6)

    def test_invalid_files_and_no_text(self):
        with patch("bootstrap.prepare",return_value=sys.executable):
            for path, value in (("x.txt",b" "),("bad.docx",b"zip"),("a.pdf",pdf(True)),
                                ("frame.html",b"<script>document.write(1)</script>"),("a.exe",b"123")):
                write(self.root / path, value)
                with self.subTest(path=path), self.assertRaises(ValueError):
                    intake.collect(self.root, "ok", [path])
        with self.assertRaises(ValueError):
            intake.collect(self.root, "\n", [])

    def test_external_file_snapshot_is_portable(self):
        project = self.root/"project"
        project.mkdir()
        source = self.root/"external.txt"
        write(source,b"external")
        request = intake.collect(project,None,[source])
        self.assertNotIn("path",request["sources"][0])
        source.unlink()
        intake.validate(request, request, project)


class V3(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Harness v3 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root/".harness/specs/example"
        self.op("member-example")
        self.plan = read_json(self.work/"plan.json")
        self.ledger = read_json(self.work/"verification/ledger.json")
        self.dev = self.ledger["development"]
        self.ac = self.ledger["acceptance"][0]

    def op(self, command, **opts):
        return workflow(self.root,Namespace(command=command,work="example",**opts))

    def save(self):
        write(self.work/"plan.json", encode(self.plan))
        write(self.work/"verification/ledger.json", encode(self.ledger))

    def verify(self):
        self.save()
        self.assertEqual(self.op("baseline")["observations"]["member"]["count"],3)
        result, spec = generate(self.work,90)
        publish(self.work,result,spec)
        self.assertEqual(result, existing(self.work))
        return result

    def check(self):
        reconcile(self.ledger)
        return {r["id"]:r for r in development.checks(self.work,self.ledger)}

    def review(self, info, omit=None):
        ids = coverage_ids(self.plan,self.ledger)
        record = dict(subject=info["revision"], by="fixture", mode="self", reason="test",
                      verdict="PASS", summary="test",derivation="100",challenges="101",
                      limits="test",coverage=synthetic_notes(self.work,ids-{omit}),findings=[])
        write(self.work/"review.json",encode(record))
        return self.op("review-plan",file="review.json")

    def test_traceability_case_edits_removals_and_renames_include_old_and_new_links(self):
        old = dict(plan=deepcopy(self.plan), ledger=deepcopy(self.ledger))
        self.assertFalse(traceability.difference(old,self.plan,self.ledger)["affected"])
        case = self.ac["examples"][0]
        case["risk"] += " 新的風險"
        impact = traceability.difference(old,self.plan,self.ledger)
        self.assertEqual(impact["edited"],[case["id"]])
        self.assertEqual(impact["affected"]["TASK"], ["TASK-1","TASK-2","TASK-3"])
        self.assertEqual(impact["affected"]["REQ"], ["REQ-1","REQ-2"])
        self.assertNotIn("FE",impact["affected"])
        self.assertEqual(impact["affected"]["CLAIM"],["CLAIM-1","CLAIM-4","CLAIM-5","CLAIM-8"])
        self.assertNotIn("CASE-13",impact["affected"]["CASE"])
        self.assertNotIn("FAULT-3",impact["affected"]["FAULT"])
        for group in ("BE","DB","TEST","AC","MUT","CASE"):
            self.assertTrue(impact["affected"][group])
        previous = case["id"]
        case["id"] = "CASE-NEW"
        self.plan["interfaces"] += " 新的介面"
        impact = traceability.difference(old,self.plan,self.ledger)
        self.assertIn(previous, impact["removed"])
        self.assertIn("CASE-NEW",impact["added"])
        self.assertIn("plan.json#/interfaces",impact["global_fields"])
        self.assertIn(previous,impact["affected"]["CASE"])
        self.assertIn("CASE-NEW",impact["affected"]["CASE"])

    def test_real_engines_publish_review_protect_and_invalidate(self):
        result = self.verify()
        self.assertEqual(result["status"],"VERIFIED",result["checks"])
        self.assertEqual({r["engine"] for r in result["checks"]},
                         {"reconcile","contract","z3","hypothesis","crosshair","mutation","semantics","architecture"})
        self.assertEqual(len([r for r in result["checks"] if r.get("killed_by")]),11)
        state = self.op("plan")
        self.assertEqual(state["state"],"PENDING")
        for missing in ("FE-1","BE-1","DB-1"):
            with self.assertRaisesRegex(ValueError,"審查依據"):
                self.review(state,missing)
        ready = self.review(state)
        self.assertEqual(ready["state"],"READY")
        data = read_json(self.work/"scenarios.json")
        self.assertEqual(data["version"],6)
        self.assertEqual(data["scenarios"][2]["development"], ["BE-1","DB-1"])
        self.assertIn("輸入文字 L1",(self.work/"PLAN.md").read_text("utf8"))
        for file in development.FILES:
            path = self.work/file
            saved = path.read_bytes()
            for value in ("正式版",state["revision"],"CASE-04","REQ-1","TEST-1","TASK-1",
                          "FE-1.displayName","BE-1.displayName","DB-1.display_name","最長 100"):
                self.assertIn(value,saved.decode())
            write(path, saved+b"edit")
            with self.assertRaisesRegex(ValueError,file):
                self.op("begin",revision=state["revision"],request="run")
            write(path,saved)
        with patch("workflow.handoff.check_feature",side_effect=AssertionError("status ran parser")), \
             patch("verify.run_engine",side_effect=AssertionError("status ran model")):
            self.assertEqual(self.op("status"),ready)
        self.dev["backend"][0]["reason"]="調整說明"
        self.save()
        with self.assertRaisesRegex(ValueError,"變動"):
            self.op("status")

    def test_shrunk_db_returns_51_chars_even_for_storage_only(self):
        field = self.dev["database"][0]["fields"][0]
        field["storage"]="NVARCHAR(50)"
        row = self.check()["DB-1"]
        self.assertEqual(row["counterexample"][0]["input"],"A"*51)
        field["max_length"]=50
        result = self.verify()
        self.assertEqual(result["status"], "FAILED")
        errors = {r["id"]:r for r in read_json(self.work/"verification/counterexamples.json")["failures"]}
        self.assertEqual(errors["DB-1"]["counterexample"][0]["length"],51)
        state = self.op("plan")
        self.assertEqual(state["state"],"BLOCKED")
        self.assertEqual(state["contracts"]["DB-1"],"FAILED")
        with self.assertRaisesRegex(ValueError,"阻擋"):
            self.review(state)

    def test_common_wrong_design_is_caught_by_oracle_and_models(self):
        for layer in self.dev.values():
            layer[0]["fields"][0]["max_length"]=50
        self.dev["database"][0]["fields"][0]["storage"]="VARCHAR(50)"
        self.assertEqual([r["status"] for r in self.check().values()],["FAILED"]*3)
        report = self.verify()
        failed = {r["engine"] for r in report["checks"] if r["status"]=="FAILED"}
        self.assertTrue({"z3","hypothesis","contract","crosshair"} <= failed,report)

    def test_name_type_required_enum_null_and_physical_type(self):
        for layer, key, changes in (("frontend","FE-1",{"name":"other"}),
                                    ("backend","BE-1",{"type":"integer","required":True,"name":"displayName"}),
                                    ("frontend","FE-1",{"required":False}),
                                    ("backend","BE-1",{"enum":["A","B"]}),
                                    ("database","DB-1",{"nullable":True}),
                                    ("database","DB-1",{"storage":"INT"})):
            fields = self.dev[layer][0]["fields"]
            original = fields[0]
            fields[0] = changes if "type" in changes else dict(original,**changes)
            with self.subTest(changes=changes):
                row = self.check()[key]
                self.assertEqual(row["status"], "FAILED")
                if "enum" in changes:
                    self.assertNotIn(row["counterexample"][0]["input"], changes["enum"])
            fields[0] = original

    def test_enum_witness_distinguishes_real_contracts_in_both_directions(self):
        rule = self.ac["contracts"][0]
        field = self.dev["backend"][0]["fields"][0]
        for left, right in ((None, ["A","B"]), (["A","B"], None), (["A","B"], ["A","C"]),
                            (["A","B"], ["B","A"])):
            with self.subTest(left=left, right=right):
                for spec, values in ((rule, left), (field, right)):
                    if values is None:
                        spec.pop("enum", None)
                    else:
                        spec["enum"] = values
                row = self.check()["BE-1"]
                if left and right and set(left) == set(right):
                    self.assertEqual(row["status"], "PASS")
                    continue
                self.assertEqual(row["status"], "FAILED")
                issue, = row["counterexample"]
                self.assertEqual(issue["property"], "enum")
                value = issue["input"]
                self.assertIsInstance(value, str)
                self.assertLessEqual(rule["min_length"], len(value))
                self.assertLessEqual(len(value), rule["max_length"])
                self.assertNotEqual(left is None or value in left, right is None or value in right)

    def test_enum_witness_obeys_remaining_domain_and_reports_exhaustion(self):
        for domain, values in (
                (dict(type="string", min_length=2, max_length=2), ["AA","AB"]),
                (dict(type="integer", min=-3, max=-1), [-3,-1]),
                (dict(type="integer", max=-10), [-10]),
                (dict(type="number", min=0.25, max=0.5), [0.25,0.5]),
                (dict(type="boolean"), [True])):
            with self.subTest(domain=domain):
                field = dict(domain, required=True)
                issue, = development.difference(field, dict(field, enum=values))
                value = issue["input"]
                development.check_domain(dict(field, enum=[value]), "witness")
                self.assertNotIn(value, values)
        for domain, values in ((dict(type="boolean"), [False,True]),
                               (dict(type="integer", min=0, max=1), [0,1]),
                               (dict(type="string", max_length=0), [""])):
            with self.subTest(domain=domain):
                issue, = development.difference(dict(domain, enum=values), domain)
                self.assertNotIn("input", issue)
                self.assertTrue(issue["reason"])

    def test_mapped_enum_and_non_bijective_conversion(self):
        rule = self.ac["contracts"][0]
        rule.pop("min_length")
        rule.pop("max_length")
        conversion = dict(type="integer",required=True,enum=[1,2],reason="狀態代碼")
        rule.update(enum=["A","B"],conversions={"DB-1":conversion})
        for key in ("frontend","backend"):
            self.dev[key][0]["fields"]=[dict(name="displayName",type="string",required=True,enum=["A","B"])]
        self.dev["database"][0]["fields"]=[dict(name="display_name",type="integer",required=True,
                                                  enum=[1,2],storage="INTEGER",default="無",nullable=False)]
        self.assertTrue(all(r["status"]=="PASS" for r in self.check().values()))
        conversion["enum"]=[1]
        with self.assertRaisesRegex(ValueError,"一對一"):
            self.check()

    def test_no_db_and_reused_api_in_a_second_repo(self):
        self.dev["database"]=[dict(id="DB-1",mode="na",name="資料表",reason="此情境無持久化")]
        del self.ac["contracts"][0]["targets"]["DB-1"]
        self.ledger["claims"] = self.ledger["claims"][:-1]
        self.dev["backend"][0].update(mode="reuse",repo="api",reason="沿用既有 API")
        server = self.root/"api"
        server.mkdir()
        write(server/"member.py",(self.work/"sample/member.py").read_bytes())
        self.ledger["sources"].append("../../../api/member.py")
        self.plan["repos"].append(dict(id="api",path="api",mode="verify",impact="現況",ac=["AC-1"]))
        self.plan["tasks"]=[dict(self.plan["tasks"][2],depends=[])]
        arch = self.plan["architecture"]
        for section in ("containers","components","relationships"):
            arch[section].pop()
        self.plan["tasks"][0].update(ac=["AC-1","AC-2"],claims=[c["id"] for c in self.ledger["claims"]])
        check = self.plan["checks"][0]
        check["assertions"]=[a for a in check["assertions"] if "CLAIM-8" not in a["claims"]]
        tests = {v for a in check["assertions"] for v in a["tests"]}
        check["case_tests"]={k:[n for n in ns if n in tests] for k,ns in check["case_tests"].items()}
        check["minimum"]=len(tests)
        faults=[f for f in check.pop("faults") if f["claim"]!="CLAIM-8"]
        self.plan["checks"].append(dict(check,id="TEST-2",repo="api",faults=faults))
        self.save()
        validate(self.work,self.plan,self.ledger)
        self.assertTrue(all(r["status"]=="PASS" for r in self.check().values()))
        self.plan["checks"].pop()
        with self.assertRaises(ValueError):
            validate(self.work,self.plan,self.ledger)

    def test_missing_evidence_symbol_task_and_layer(self):
        self.dev["backend"][0]["symbol"]="nonexistent_symbol"
        self.assertEqual(self.check()["BE-1"]["status"],"UNVERIFIED")
        self.plan["tasks"][1]["paths"]=["unrelated.py"]
        with self.assertRaisesRegex(ValueError,"修改位置"):
            validate(self.work,self.plan,self.ledger)
        self.dev["database"]=[]
        with self.assertRaisesRegex(ValueError,"不可空白"):
            self.check()

    def test_source_conflict_waits_for_decision(self):
        self.ledger["questions"]=[question("原型 50 字，規格書 100 字，應採何者？")]
        self.assertEqual(self.verify()["status"],"WAITING_DECISION")
        self.assertEqual(self.op("plan")["state"],"BLOCKED")

    def test_stale_or_forged_design_evidence(self):
        result = self.verify()
        original = deepcopy(result)
        next(r for r in result["checks"] if r["id"]=="FE-1")["detail"]="unverified text"
        write(self.work/"verification/results.json",encode(result))
        with self.assertRaisesRegex(ValueError,"開發契約"):
            existing(self.work)
        write(self.work/"verification/results.json",encode(original))
        write(self.work/"sample/profile.html",b"changed")
        with self.assertRaisesRegex(ValueError,"變動"):
            existing(self.work)

    def test_ui_only_and_manual_observation_still_publish_all_layers(self):
        self.dev["database"]=[dict(id="DB-1",mode="na",name="資料表",reason="不涉及持久化")]
        self.dev["backend"]=[dict(id="BE-1",mode="na",name="後端",reason="純瀏覽器狀態")]
        for key in ("contracts","check","mutations","examples"):
            self.ac.pop(key)
        self.ac.update(no_fields="僅調整按鈕顯示",manual="實機觀察按鈕",after_implementation=True,
                       case_id="CASE-UI",risk="未顯示")
        self.ledger["acceptance"] = [self.ac]
        self.ledger["requirements"] = self.ledger["requirements"][:2]
        self.ledger["claims"] = [dict(self.ledger["claims"][6],cases=["CASE-UI"],req=self.ac["req"])]
        self.ledger["decisions"]=[]
        self.plan["request"]="靜態頁面應顯示儲存按鈕。"
        self.plan["source_map"]=[dict(id="SRC-1",quote=self.plan["request"],req=self.ac["req"])]
        write(self.work/"request.json",encode(intake.collect(self.root,self.plan["request"],[])))
        self.ledger["rules"]=[dict(self.ledger["rules"][0],quote=self.plan["request"],claims=["CLAIM-7"])]
        from semantics import candidates
        self.ledger["probes"]=[dict(id=p["id"],kind=p["kind"],target=p["target"],case="CASE-UI",rule="RULE-01")
                               for p in candidates(self.plan["request"],self.ledger)]
        self.dev["frontend"][0]["fields"]=[]
        self.plan["tasks"]=[dict(self.plan["tasks"][2],depends=[])]
        self.plan["summary_cases"] = ["CASE-UI"]
        arch = self.plan["architecture"]
        for section in ("containers","components","relationships"):
            arch[section] = arch[section][:1]
        check = self.plan["checks"][0]
        check.pop("case_tests")
        check.pop("runtime")
        check.update(ac=["AC-1"],cases=["CASE-UI"],kind="human",faults=[],
                     assertions=[dict(claims=["CLAIM-7"],tests=["CASE-UI"],observe="觀測按鈕")])
        self.assertEqual(self.verify()["status"],"UNVERIFIED")
        info = self.op("plan")
        self.assertEqual(info["pending"], ["AC-1"])
        self.assertIn("不涉及持久化",(self.work/"DB-TABLES.md").read_text("utf8"))
        self.assertIn("不適用",(self.work/"BACKEND.md").read_text("utf8"))
        self.assertIn("待實作後實測",(self.work/"FRONTEND.md").read_text("utf8"))

    def test_cross_layer_scenarios_reach_product_acceptance(self):
        self.verify()
        pending = self.op("plan")
        required = self.op("review-template")["checklist"]
        self.assertEqual(set(required),coverage_ids(self.plan,self.ledger))
        self.assertEqual(required["BE-1"]["source"],"verification/ledger.json#/development/backend/0")
        self.assertIn("AC-1",required["TEST-1"]["links"])
        ready = self.review(pending)
        self.assertFalse(ready["can_begin"])
        with self.assertRaises(ValueError):
            self.op("authorize",revision=ready["revision"],source="request")
        self.op("authorize",revision=ready["revision"],source="reply",quote="請實作範例")
        self.op("begin",revision=ready["revision"])
        sample = self.work/"sample"
        red = self.op("test",only=None,stage="red")
        self.assertEqual(red["state"],"RECORDED",red)
        self.assertEqual(red["runs"]["TEST-1"]["red"]["result"],"FAILED")
        self.assertEqual(self.op("summary")["state"],"UNVERIFIED")
        self.assertEqual(self.op("status")["missing"],["TEST-1"])
        self.assertEqual(self.op("test",only=None)["state"],"FAILED")
        self.assertEqual(self.op("summary")["state"],"BLOCKED")
        for name in ("member.py","profile.html","schema.sql","test_current.py"):
            path=sample/name
            write(path,member_solution(name,path.read_bytes()))
        for name, old, new in (("member.py",'form.get("displayName")','str(form.get("displayName"))'),
                               ("member.py","(name, member_id)","(name, 1)"),
                               ("member.py","with db:","if True:"),
                               ("member.py","(name, member_id)","(name[0]*len(name), member_id)"),
                               ("schema.sql","NOT NULL CHECK (length(display_name) BETWEEN 1 AND 100)",""),
                               ("profile.html","<button>",'<button type="button">'),
                               ("profile.html","required","")):
            path=sample/name
            saved=path.read_bytes()
            self.assertIn(old.encode(), saved)
            write(path,saved.replace(old.encode(),new.encode()))
            self.assertEqual(self.op("test",only=None)["state"],"FAILED")
            write(path,saved)
        green = self.op("test",only=None,stage="green")
        self.assertEqual(green["state"],"RECORDED",green)
        self.assertEqual(self.op("summary")["checks"]["TEST-1"]["result"],"UNVERIFIED")
        self.assertEqual(self.op("status")["missing"],["TEST-1"])
        with self.assertRaises(ValueError):
            self.op("accept")
        done = self.op("test",only=None)
        self.assertEqual(done["phase"],"implementation-review",done)
        actual = self.op("summary")["checks"]["TEST-1"]
        self.assertEqual(actual["cases"],{c:"PASS" for c in self.plan["checks"][0]["cases"]})
        self.assertEqual(actual["count"],actual["passed"])
        runs = done["runs"]["TEST-1"]
        self.assertEqual(set(runs),{"red","green","final"})
        self.assertNotEqual(runs["red"]["subject"],done["subject"])
        receipt = read_json(self.work/runs["final"]["proof"])
        self.assertEqual(receipt["subject"],done["subject"])
        self.assertEqual(len(receipt["case_results"]),19)
        self.assertEqual(receipt["case_results"]["CASE-01"]["accept_profile.Product.test_sql_CASE-01"],"Passed")
        self.assertEqual(read_json(self.work/"scenarios.json")["scenarios"][0]["tests"]["TEST-1"],
                         list(receipt["case_results"]["CASE-01"]))
        record=read_json(self.work/"review.json")
        record.update(subject=done["review_subject"])
        write(self.work/"tested.json",encode(record))
        with self.assertRaisesRegex(ValueError,"收據"):
            self.op("review-implementation",file="tested.json")
        record["coverage"] = synthetic_notes(self.work,record["coverage"],done["subject"])
        self.assertEqual(len(receipt["fault_results"]),8)
        self.assertEqual(self.op("trace")["metrics"]["evidence"],[8,8])
        trace = self.op("trace")
        self.assertEqual(trace["metrics"]["runtime"], [8, 8])
        features = trace["feature_map"]
        self.assertEqual(set(features), set(receipt["case_results"]))
        self.assertIn("輸入 100 字", features["CASE-04"]["steps"])
        self.assertEqual(features["CASE-15"]["feature"], "拒絕空白名稱")
        self.assertEqual({o["channel"]:o["observed"] for e in features["CASE-15"]["evidence"]
                          for o in e["observations"]},
                         {"錯誤訊息":"INVALID_NAME", "API 狀態":422, "SQLite 寫入次數":0, "兩筆原值均未變更":True})
        template = self.op("review-template")
        self.assertEqual(template["changes"],done["change_inventory"])
        key = next(k for k,h in template["changes"].items() if h["path"]=="member.py")
        detail = self.op("trace",change=key)
        self.assertIn("50",detail["original"])
        self.assertIn("100",detail["candidate"])
        write(self.work/"tested.json",encode(record))
        with self.assertRaisesRegex(ValueError,"CHANGE"):
            self.op("review-implementation",file="tested.json")
        from review_fixtures import example_map
        record["code_map"] = example_map(self.work,done)
        record["changes"] = member_changes(done)
        write(self.work/"tested.json",encode(record))
        self.op("review-implementation",file="tested.json")
        self.assertEqual(self.op("accept")["state"],"ACCEPTED")
        self.assertFalse(self.op("trace")["gaps"])
        self.assertIn("CLAIM-6",(self.work/"TRACEABILITY.md").read_text("utf8"))
        with (sample/"member.py").open("a",encoding="utf8") as stream:
            stream.write("\n# new candidate\n")
        self.assertEqual(self.op("status")["missing"],["TEST-1"])
        with self.assertRaises(ValueError):
            self.op("accept")

    def test_empty_project_with_imported_spec_and_new_file(self):
        from baseline import check_baselines
        from workspace import snapshot
        spec = self.root/"requirements.md"
        write(spec,self.plan["request"].encode())
        write(self.work/"request.json",encode(intake.collect(self.root,None,[spec])))
        self.plan["repos"][0].update(path=".",baseline=dict(kind="new",reason="首次建立"))
        self.ledger["requirements"][-1]["source"]=self.ledger["decisions"][0]["id"]
        self.ledger["sources"]=["request.json"]
        for layer in self.dev.values():
            layer[0].update(mode="new")
        self.save()
        roots=validate(self.work,self.plan,self.ledger)
        check_baselines(self.work,self.plan,self.ledger,snapshot(roots))
        self.assertTrue(all(r["status"]=="PASS" for r in self.check().values()))
        write(spec,b"changed")
        with self.assertRaisesRegex(ValueError,"重新匯入"):
            self.check()

    def test_publication_restart_and_preserve_edits(self):
        self.verify()
        def stop(path, data):
            if path.name=="DB-TABLES.md":
                raise OSError("interrupted")
            write(path,data)
        with patch("workflow.write",side_effect=stop), self.assertRaises(OSError):
            self.op("plan")
        file = self.work/"BACKEND.md"
        raw = file.read_bytes()
        write(file,b"human")
        with self.assertRaisesRegex(ValueError,"BACKEND.md"):
            self.op("plan")
        write(file,raw)
        self.assertEqual(self.op("plan")["state"],"PENDING")
        self.assertTrue(all((self.work/f).exists() for f in development.FILES))
