"""Regression cases for long planning sessions. No customer data or live services."""
import argparse
import copy
from html import escape
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import intake
import semantics
import source_units
import development
from review_fixtures import synthetic_notes
from verify import generate, publish
from workspace import coverage_ids
from reconcile import read_json
from report import encode, write
from workflow import workflow


def question(key="Q-07"):
    return dict(id=key, kind="behavior", source="request.json", prompt="重傳時保留哪幾筆？",
                scenario="一筆已引用，一筆未引用", observed="設計中", impact="歷史查詢",
                options={"A":"保留有引用的資料", "B":"全部替換"}, recommend="A", reason="保留交易依據")


class Planning(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.work = self.root / ".harness/specs/demo"
        self.path = self.work / "verification/ledger.json"

    def op(self, command, **kwargs):
        return workflow(self.root, argparse.Namespace(command=command, work="demo", **kwargs))

    def save(self):
        write(self.path, encode(self.ledger))
        write(self.work / "plan.json", encode(self.plan))

    def start(self):
        self.op("member-example")
        self.ledger = read_json(self.path)
        self.plan = read_json(self.work / "plan.json")

    def submit(self, view, answers):
        packet = dict(work="demo", revision=view["revision"], answers=answers)
        write(self.work / "reply.json", encode(packet))
        return self.op("resolve", file="reply.json")

    def test_answered_questions_do_not_send_agent_back_to_discovery(self):
        self.start()
        self.ledger["questions"] = [dict(question(),kind="scope")]
        self.save()
        sheet = self.op("follow-up", write=True)
        self.assertEqual(self.op("status")["phase"], "discovery")
        reply = dict(id="Q-07", choice="A", source="reply", quote="Q-07 選 A")
        self.submit(sheet, [reply])
        status = self.op("status", brief=True)
        self.assertEqual(status["questions"], [])
        self.assertEqual(status["phase"], "specification")
        self.assertIn("Q-07", status["pending_decisions"])
        self.assertEqual(status["owner"], "agent")
        self.ledger["decisions"].append(dict(id="DEC-07", kind="scope", question="Q-07",
            choice="A", source=reply["quote"], text="排除已引用列的覆寫", reason="保留歷史"))
        self.save()
        for options in ({}, {"brief":True}, {"explain":True}):
            status = self.op("status", **options)
            self.assertEqual(status["phase"], "specification")
            self.assertFalse(status["questions"])
            self.assertFalse(status["can_begin"])
        self.assertFalse(self.op("summary")["questions"])

    def test_exact_original_and_free_reply(self):
        self.start()
        self.ledger["questions"] = [question(),question("Q-09")]
        self.save()
        sheet = self.op("follow-up", write=True)
        raw = "如果有引用就保留，如果沒有就統一替換"
        answers = [dict(id="Q-07", choice="custom", source="reply", quote=raw),
                   dict(id="Q-09", choice="A", source="reply", quote="- A 保留有引用的資料")]
        bad = copy.deepcopy(answers)
        bad[1]["quote"] = "A 全部替換"
        with self.assertRaises(ValueError):
            self.submit(sheet, bad)
        self.assertFalse((self.path.parent/"answers.json").exists())
        info = self.submit(sheet, answers)
        self.assertFalse(info["questions"])
        self.assertEqual([a["quote"] for a in info["answers"]], [a["quote"] for a in answers])
        self.assertIn(raw, (self.work/"FOLLOW-UP.md").read_text("utf8"))
        with self.assertRaises(ValueError):
            self.submit(sheet, answers)

    def test_typed_case_conflicts_and_bad_scope(self):
        self.start()
        ac = self.ledger["acceptance"][0]
        sample = ac["examples"][0]
        ac["examples"].append(dict(sample, id="CASE-NEW", expect=[True,False]))
        self.ledger["decisions"].append(dict(id="DEC-07",kind="scope",rule="RULE-1",
            case="CASE-NEW",source="request.json",text="保留引用列",reason="保留",quote="保留"))
        self.save()
        issues = self.op("doctor")["diagnostics"]
        self.assertIn("CASE_CONFLICT", {r["code"] for r in issues})
        self.assertIn("SCOPE_BEHAVIOR", {r["code"] for r in issues})
        self.assertEqual(self.op("preflight")["state"],"BLOCKED")
        self.assertTrue(any("CASE-NEW" in g and sample["id"] in g for g in self.op("explore")["gaps"]))

    def test_mixed_batch_must_distinguish_status_and_references(self):
        # Synthetic oracle only. The production policy is a separate decision.
        truth = [(False,False,[True,False]), (False,True,[True,False]),
                 (True,False,[False,True]), (True,True,[True,True])]
        examples = [dict(id=f"CASE-{i}",args=[ok,used],expect=out)
                    for i,(ok,used,out) in enumerate(truth)]
        ac = dict(id="AC-1",check="replace_batch",examples=examples)
        ledger = dict(acceptance=[ac])
        self.assertFalse(list(source_units.conflicts(ledger)))
        def apply(ok, refs):
            return [[not ok or used, ok] for used in refs]
        for ok, used, expected in truth:
            self.assertEqual(apply(ok,[used]),[expected])
        self.assertEqual(apply(True,[True,False]),[[True,True],[False,True]])
        self.assertEqual(apply(False,[True,False]),[[True,False],[True,False]])
        examples.append(dict(id="CASE-other",args=[1,1],expect=[0,0]))
        self.assertFalse(list(source_units.conflicts(ledger)))
        for e in examples:
            e["args"] = e["args"][:1]
        self.assertEqual(list(source_units.conflicts(ledger)),[("AC-1","CASE-2","CASE-3")])

    def test_17_language_approvals_then_only_changes(self):
        names = [f"名稱{i:02}" for i in range(17)]
        self.op("init",kind="feature",title="、".join(names))
        ledger = read_json(self.path)
        items = [dict(id="TERM-1",name=names[0],definition="顯示用名稱",context="查詢",
                      quote=names[0],source="request.json")]
        items.extend(dict(id=f"ALIAS-{i}",term="TERM-1",name=name,source="request.json",quote=name)
                     for i,name in enumerate(names[1:],1))
        ledger["language"].update(reviewed=True,items=items)
        write(self.path,encode(ledger))
        sheet = self.op("follow-up",write=True)
        answers = [dict(id=q["id"],choice="A",quote=q["id"]+" A 核定",source="reply")
                   for q in sheet["questions"]]
        self.assertEqual(len(answers),17)
        for invalid in ("???","A 退回","全部同意","A 或 B"):
            with self.assertRaises(ValueError):
                self.submit(sheet,[dict(answers[0],quote=invalid)])
        done = self.submit(sheet,answers)
        self.assertEqual(done["language"]["confirmed"],17)
        self.assertEqual([a["quote"] for a in done["answers"]],[a["quote"] for a in answers])
        self.assertFalse(done["questions"])
        items.append(dict(id="TECH-1",term="TERM-1",name="displayName",role="field",
                          owner="查詢表單",source="request.json",quote=names[0]))
        write(self.path,encode(ledger))
        sheet = self.op("follow-up",write=True)
        self.assertEqual([q["target"] for q in sheet["questions"]],["TECH-1"])
        key = sheet["questions"][0]["id"]
        self.submit(sheet,[dict(id=key,choice="A",quote="A 核定",source="reply")])
        items[-1].update(name="profileName")
        write(self.path,encode(ledger))
        sheet = self.op("follow-up",write=True)
        self.assertEqual([q["target"] for q in sheet["questions"]],["TECH-1"])
        self.assertNotEqual(sheet["questions"][0]["id"],key)
        self.assertEqual(sheet["language"]["confirmed"],17)

    def test_question_numbers_survive_reordering(self):
        self.op("init",kind="feature",title="必填文字欄位")
        ledger=read_json(self.path)
        ac=dict(id="AC-1",contracts=[dict(name=name,type="string",required=True) for name in ("甲","乙")],
                examples=[],check="name")
        ledger["acceptance"]=[ac]
        write(self.path,encode(ledger))
        def issued():
            return {q["target"]:q["id"] for q in self.op("follow-up",write=True)["questions"]
                    if q["kind"]=="space"}
        original = issued()
        self.assertEqual(len(original),2)
        ac["contracts"].reverse()
        write(self.path,encode(ledger))
        self.assertEqual(issued(),original)
        ac["contracts"][0]["name"]="丙"
        write(self.path,encode(ledger))
        new=issued()
        self.assertEqual(new["AC-1/甲"],original["AC-1/甲"])
        self.assertNotIn(new["AC-1/丙"],original.values())

    def test_legacy_rows_cannot_be_covered_by_a_heading_alone(self):
        self.start()
        old = "\nUAT-050\n|\n重新上傳\n|\n保留被引用的資料。\n|\nUAT-051 | 查詢 | 讀回"
        self.assertEqual("".join(part for _,_,part in source_units.units(old)),old)
        plan = dict(request=old,source_map=[dict(id="SRC-1",quote=old,context="全部原文")])
        self.assertIn("ALL_CONTEXT",{c for c,_,_ in source_units.issues(plan,self.ledger)})
        split=old.index("|")
        plan["source_map"]=[dict(id="SRC-1",quote=old[:split],req=["REQ-1"],cases=["CASE-01"]),
                            dict(id="SRC-2",quote=old[split:],context="說明")]
        self.assertEqual([r["state"] for r in source_units.uat_matrix(plan,self.ledger)],["missing","missing"])
        self.assertFalse(source_units.UAT.search("參照 UAT-050 即可"))
        self.assertEqual(source_units.UAT.findall("| UAT-050 | 上傳 |"),["UAT-050"])

    def test_doctor_groups_actionable_issues_without_writes(self):
        self.start()
        self.ledger["claims"][0]["risk"]="query"
        self.ledger["development"]={"frontend":[],"backend":[],"database":[]}
        space = next(p for p in self.ledger["probes"] if p["kind"]=="space")
        space.update(arg=" ",control="林")
        self.plan["checks"]=[]
        self.save()
        before = {p:p.read_bytes() for p in self.work.rglob("*") if p.is_file()}
        info = self.op("doctor")
        self.assertEqual(info["state"], "BLOCKED")
        self.assertFalse(info["can_begin"])
        codes = {i["code"] for i in info["diagnostics"]}
        self.assertTrue({"CLAIM_RISK","PROBE_ARG","PROBE_CONTROL","DESIGN_MISSING","CHECKS_MISSING"} <= codes,codes)
        for issue in info["diagnostics"]:
            self.assertTrue({"code","path","actual","expected","fix","owner"} <= issue.keys())
        self.assertEqual(before, {p:p.read_bytes() for p in self.work.rglob("*") if p.is_file()})
        self.assertIn("checks",self.op("preflight",compact=True)["blocked"]["planning"])
        self.assertNotIn("checks",self.op("preflight",environment=True)["blocked"]["planning"])

    def test_external_evidence_and_incomplete_input_stay_distinct(self):
        self.start()
        self.ledger["questions"]=[dict(id="A-01",source="request.json",prompt="請提供匯出範本",
                                       observed="缺檔",impact="欄位不可確認",scenario="資料匯出")]
        self.save()
        self.assertEqual(self.op("status",compact=True)["owner"],"external")
        self.assertEqual(self.op("doctor")["owners"],{"external":1})
        self.ledger["claims"][0].pop("id")
        self.save()
        damaged = self.op("doctor")
        self.assertEqual(damaged["state"],"BLOCKED")
        self.assertIn("INPUT",damaged["counts"])

    def test_html_and_snapshot_scaffold(self):
        html = "<h1>查詢與匯出</h1><table>\n" + "".join(
            f"<tr><td><p>UAT-{i:03}</p>\n</td><td><p>查詢第 {i} 筆</p>\n</td>"
            f"<td><p>讀回第 {i} 筆資料。</p></td></tr>\n" for i in range(1,60)) + "</table>"
        write(self.root/"需求(2).html",html.encode())
        write(self.root/"表格.sql",b"CREATE TABLE demo (id int)")
        write(self.root/"範本.xlsx",b"reference only")
        self.op("init",title="查詢",kind="feature",request_file=["需求(2).html","表格.sql"],
                context_file=["範本.xlsx"])
        raw = read_json(self.work/"request.json")
        self.assertEqual(len(raw["references"]),2)
        self.assertNotIn("CREATE TABLE",raw["request"])
        self.assertFalse(any(part.strip()=="|" for _,_,part in semantics.fragments(raw["request"])))
        before = self.path.read_bytes()
        draft = self.op("scaffold")
        self.assertEqual(draft["uat_count"],59)
        self.assertEqual("".join(r["quote"] for r in draft["plan"]["source_map"]),raw["request"])
        self.assertEqual(len(draft["ledger"]["acceptance"]),59)
        self.assertFalse((self.work/"SCAFFOLD.json").exists())
        self.op("scaffold", write=True)
        file = self.work/"SCAFFOLD.json"
        self.assertTrue(file.is_file())
        write(file,b"human edit")
        with self.assertRaisesRegex(ValueError,"保留"):
            self.op("scaffold",write=True)
        self.assertEqual(file.read_bytes(),b"human edit")
        self.assertEqual(self.path.read_bytes(),before)
        write(self.root/"表格.sql",b"changed")
        with self.assertRaisesRegex(ValueError,"變動"):
            self.op("explore")

    def test_compact_cli(self):
        self.op("init",kind="feature",title="必填名稱。" + "系統需求文件。" * 500)
        def run(*args):
            result = subprocess.run([sys.executable,"-I","-B","-X","utf8",SCRIPTS/"workflow.py",
                                     *args], cwd=self.root, capture_output=True, timeout=20)
            self.assertIn(result.returncode, (0,2),result.stderr)
            return json.loads(result.stdout)
        full = run("explore","demo")
        small = run("explore","demo","--compact")
        self.assertEqual([q["id"] for q in small["questions"]],["Q-01"])
        self.assertEqual(small["revision"],full["revision"])
        self.assertLess(len(encode(small)),len(encode(full)) // 2)
        for command in ("status","preflight","follow-up","doctor","scaffold"):
            self.assertFalse(run(command,"demo","--compact")["can_begin"])
        part = run("doctor","demo","--item","CHECKS_MISSING")
        self.assertEqual({d["code"] for d in part["diagnostics"]}, {"CHECKS_MISSING"})

    def test_review_with_59_html_rows_and_three_resumes(self):
        self.start()
        # Exercise 57 mappings to the existing member example and two explicit exclusions.
        cases = {e["id"]:e for ac in self.ledger["acceptance"] for e in ac["examples"]}
        pairs = [(c,cases[k]) for c in self.ledger["claims"] for k in c["cases"]]
        rows = {}
        html = ["<table>"]
        for i in range(1,60):
            key = f"UAT-{i:03}"
            claim, case = pairs[(i-1)%len(pairs)]
            rows[key] = claim, case
            steps = ["舊表單", "另案"] if i in (54,55) else [case.get("when",claim["when"]),claim["then"]]
            html.append("<tr>"+"".join(f"<td><p>{escape(v)}</p>\n</td>" for v in [key,*steps])+"</tr>")
        write(self.root/"驗收.html", ("\n".join(html)+"</table>").encode())
        before = self.plan["request"]
        raw = intake.collect(self.root, before, ["驗收.html"])
        write(self.work/"request.json", encode(raw))
        self.plan["request"] = raw["request"]
        self.plan["source_map"][-1]["quote"] += "\n"
        q = dict(question("Q-04"), kind="scope", prompt="UAT-054、UAT-055 是否納入？",
                 options={"A":"納入", "B":"排除"}, scenario="兩列舊表單", impact="測試範圍",
                 reason="保留現有表單")
        self.ledger["questions"].append(q)
        for line in raw["request"][len(before)+1:].splitlines(keepends=True):
            key = line.split(" | ")[0]
            src = dict(id="SRC-"+key, quote=line)
            self.plan["source_map"].append(src)
            if key in ("UAT-054","UAT-055"):
                src.update(question=q["id"])
                continue
            claim,case = rows[key]
            src.update(req=claim["req"], cases=[case["id"]])
            self.ledger["rules"].append(dict(id="RULE-"+key, source=src["id"], quote=line.strip(),
                    claims=[claim["id"]],when=case.get("when",claim["when"]),then=claim["then"],forbidden=claim["forbidden"]))
        self.save()
        self.assertEqual(self.op("doctor")["uat"],dict(mapped=57,pending=2))
        sheet = self.op("follow-up",write=True)
        self.assertEqual([q["id"] for q in sheet["questions"]],["Q-04"])
        self.submit(sheet,[dict(id="Q-04",choice="B",quote="Q-04 選 B",source="reply")])
        # Resume when answered but not yet reflected in the ledger.
        self.assertEqual(self.op("status",compact=True)["owner"],"agent")
        self.assertIn("ANSWER_LINK",self.op("doctor")["counts"])
        self.ledger["decisions"].append(dict(id="DEC-04",kind="scope",question="Q-04",choice="B",
                    source="Q-04 選 B", text="排除兩列舊表單", reason="另案處理"))
        for src in self.plan["source_map"]:
            if src.pop("question", None):
                src["excluded"]="DEC-04"
        missing = next(s for s in self.plan["source_map"] if s["id"]=="SRC-UAT-050")
        save = missing.pop("cases")
        self.save()
        # Resume with one missing row, not a fresh round of questions.
        self.assertEqual(self.op("status",compact=True)["questions"],[])
        self.assertEqual(self.op("doctor",item="UAT-050")["diagnostics"][0]["code"],"UAT_MISSING")
        self.assertIn("exploration",self.op("preflight")["blocked"]["planning"])
        missing["cases"] = save
        self.save()
        info=self.op("doctor")
        self.assertEqual(info["uat"],dict(mapped=57,excluded=2))
        self.assertEqual(info["diagnostics"],[])
        self.assertFalse(self.op("preflight")["blocked"]["planning"])
        self.op("baseline")
        report, doc = generate(self.work,90)
        self.assertEqual(report["status"],"VERIFIED",[c for c in report["checks"] if c["status"]!="PASS"])
        self.assertTrue({"z3","hypothesis","crosshair","mutation"} <= {c["engine"] for c in report["checks"]})
        publish(self.work,report,doc)
        info = self.op("plan")
        # Resume after publication. A review still has to cover this exact revision.
        self.assertFalse(self.op("status",compact=True)["can_begin"])
        review = dict(by="isolated fixture", mode="self", reason="合成測試資料", findings=[],
                      subject=info["revision"], verdict="PASS", derivation="合成需求",
                      challenges="合成反例", limits="僅用於測試", summary="測試用紀錄",
                      coverage=synthetic_notes(self.work,coverage_ids(self.plan,self.ledger)))
        write(self.work / "review.json", encode(review))
        final = self.op("review-plan",file="review.json")
        self.assertEqual(final["state"],"READY")
        self.assertFalse(final["can_begin"])
        self.assertEqual(self.op("summary")["state"],"PLAN READY")
        trace = self.op("trace",write=True)
        self.assertEqual(trace["revision"],info["revision"])
        self.assertEqual(len(trace["uat"]),59)
        for name in development.FILES | {"PLAN.md","scenarios.json","scenarios.feature","GLOSSARY.md","TRACEABILITY.md"}:
            self.assertGreater((self.work/name).stat().st_size,0)
        rendered=(self.work/"TRACEABILITY.md").read_text("utf8")
        self.assertIn("UAT-050",rendered)
        self.assertIn("DEC-04",rendered)


if __name__ == "__main__":
    unittest.main()
