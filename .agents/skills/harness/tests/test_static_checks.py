"""Syntax fixtures and real CLI / pre-test / review boundaries."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_workflow as tw
from test_gate import run
import bootstrap
import static_checks as sc


class Syntax(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="harness-syntax-")
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.work = self.root/".harness/specs/demo"
        self.work.mkdir(parents=True)
        self.cs = bootstrap.existing_python(tw.ROOT.parents[1],bootstrap.CS_LOCK)

    def scan(self,source,path="api.py",old="",allow=(),symbol=None,rules=()):
        if path.endswith(".cs") and not self.cs:
            self.skipTest("run --setup-csharp first")
        data = source if isinstance(source,bytes) else source.encode()
        (self.root/path).write_bytes(data)
        plan = dict(checks=[],guard_base="base")
        tech = [dict(id=str(i),role="api",name=s) for i,s in enumerate(allow)]
        be = [dict(id="BE-1",repo="app",path=path,mode="change",technical=[r["id"] for r in tech],
                   symbol=symbol)] if symbol else []
        ledger = dict(language=dict(items=tech),development=dict(backend=be,frontend=[],database=[]))
        h = dict(repo="app",path=path,binary=False,tasks=["TASK-1"],before=bool(old),after=sc.digest(data))
        with patch("static_checks.original",return_value=old.encode()), patch.object(bootstrap,"existing_python",return_value=self.cs):
            return sc.scan(self.work,plan,ledger,{"app":self.root},{"x":h},{"app":{path:{}}},"subject",rules)

    def test_S01_python(self):
        code = ('# @router.get("/fake")\n"""@router.post("/fake")"""\n'
                'x = \'@app.get("/fake")\'\n@router.post(\n "/stock")\ndef receive(): pass\n')
        r = self.scan(code)
        d, = r["diagnostics"]
        self.assertEqual((d["line"],d["column"],d["level"]),(4,2,"FAIL"))
        self.assertIn("POST /stock",d["reason"])
        self.assertEqual(self.scan(code,allow=["POST /stock"],symbol="receive")["state"],"PASS")

    def test_S02_csharp(self):
        code = ('// app.MapGet("/fake", A);\n/* app.MapPost("/fake", A); */\n'
                'var s="app.MapDelete"; app.MapPost("/stock", Receive);\n'
                '[Route("members")] class Members { [HttpPatch("name")] public void Save() {} }')
        a,b = self.scan(code,"a.cs")["diagnostics"]
        self.assertIn("POST /stock",a["reason"])
        self.assertIn("PATCH /members/name",b["reason"])
        good = self.scan(code,"a.cs",allow=["POST /stock","PATCH /members/name"],symbol="Save")
        self.assertEqual(good["state"],"PASS")

    def test_S03_symbols_and_dto(self):
        for path,code in (("new.cs",'// Save\nclass BadDTO { string s = "Save"; }'),
                          ("new.py",'# Save\nclass BadDto: s="Save"')):
            bad = self.scan(code,path,allow=["POST /ok"],symbol="Save")
            self.assertEqual({d["rule"] for d in bad["diagnostics"]},{"SYMBOL","TECH"})
        self.assertEqual(self.scan('app.MapGet("/new", Run);',"new.cs")["state"],"FAIL")

    def test_S04_old_line_moved_and_duplicate(self):
        old = '@app.get("/old")\ndef read(): pass\n'
        self.assertEqual(self.scan("\n"+old,old=old)["state"],"PASS")
        self.assertEqual(len(self.scan(old+old,old=old,allow=["GET /old"],symbol="read")["diagnostics"]),1)
        self.assertEqual(self.scan(old,"moved.py")["state"],"FAIL")

    def test_S05_direct_imports(self):
        for language,path,prefix,code,legal in (
            ("python","a.py","storage","from storage.db import save","import storage_tools"),
            ("csharp","a.cs","Product.Storage","using DB = Product.Storage.Sql;","using Product.StorageTools;")):
            rules = [dict(id=k,repo="app",paths=[path],language=language,forbid=prefix) for k in ("local","shared")]
            result = self.scan(code,path,rules=rules)
            self.assertEqual([d["rule"] for d in result["diagnostics"]],["local","shared"])
            self.assertEqual(self.scan(legal,path,rules=rules)["state"],"PASS")
            self.assertEqual(self.scan(code,path,old=code,rules=rules)["state"],"PASS")

    def test_S06_dynamic(self):
        for path,code in (("a.py","@app.get(path)\ndef run(): pass"),
                          ("a.py",'@alias.post("/known")\ndef run(): pass'),
                          ("a.cs",'app.MapGet($"/{slug}", Run);'),
                          ("a.cs",'app.MapGroup("/v1").MapPost("/x", Save);'),
                          ("a.cs",'#if DEBUG\napp.MapGet("/dev", Run);\n#endif\n')):
            r = self.scan(code,path)
            self.assertEqual((r["state"],sc.LEVELS[r["state"]]),("NEEDS_REVIEW",2))

    def test_S08_fail_closed(self):
        self.assertEqual(self.scan(b"\xff")["state"],"UNVERIFIED")
        self.assertEqual(self.scan("def a(!!")["state"],"UNVERIFIED")
        self.assertEqual(self.scan("class Broken {","a.cs")["state"],"UNVERIFIED")
        for value in (subprocess.TimeoutExpired("fixture",1),subprocess.CompletedProcess([],0,b"{}")):
            with patch("static_checks.subprocess.run",side_effect=value if isinstance(value,Exception) else None,
                       return_value=value):
                self.assertEqual(self.scan("class A {}","a.cs")["state"],"UNVERIFIED")

    def test_S11_legacy(self):
        for ext,code in (("html",'<!-- <form action="/fake"> --><form action="/ok">'),
                         ("sql","-- CREATE TABLE bad\nCREATE TABLE people (id INT)"),
                         ("js",'// app.get("/fake", fn)\napp.get("/ok", fn)'),
                         ("ts",'/* app.get("/fake", fn) */router.get("/ok", fn)')):
            d, = self.scan(code,"a."+ext)["diagnostics"]
            self.assertEqual(d["rule"],"TECH")
            self.assertNotIn("fake",d["reason"])
        self.assertEqual(self.scan("app.get(path, fn)","a.ts")["state"],"NEEDS_REVIEW")


class Workflow(unittest.TestCase):
    def setUp(self):
        self.f = tw.Case()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_S07_dynamic_current_evidence(self):
        f = self.f
        f.plan["import_rules"]=[dict(id="ARCH",repo="app",paths=["stock.py"],language="python",forbid="storage")]
        f.start()
        f.code()
        path = f.root/"stock.py"
        path.write_text("from importlib import import_module\nmath = import_module('math')\n"+tw.PRODUCT,encoding="utf8")
        info = f.op("test",only=None)
        diag, = f.op("review-template")["static_review"]
        row = dict(judgment="逐案核對匯入 math 與調撥結果",test="TEST-1",case="CASE-01",
                   value="math",basis="ARCH",quote="test_CASE_01")
        for record in ({},{diag["id"]:dict(row,quote="old receipt")},{diag["id"]:dict(row,value="storage.db")}):
            with self.assertRaises(ValueError):
                f.review(info,True,static_review=record)
        self.assertEqual(f.op("gate",target="verify")["exit_code"],2)
        f.review(info,True,static_review={diag["id"]:row})
        self.assertEqual(f.op("gate",target="verify")["exit_code"],0)
        self.assertTrue(f.op("trace")["static_reviewed"])
        path.write_bytes(path.read_bytes()+b"\n")
        self.assertEqual(f.op("gate",target="verify")["exit_code"],2)

    def test_S08_S09_S12_preflight_and_cli(self):
        f = self.f
        f.plan["tasks"].append(dict(f.plan["tasks"][0],id="TASK-2",paths=["route.py","route.cs"]))
        f.start()
        f.code()
        path = f.root/"route.py"
        path.write_text('open("executed","w")\n@router.get("/extra")\ndef entry(): pass\n',encoding="utf8")
        self.assertEqual(f.op("lint",task="TASK-1")["state"],"PASS")
        rc,lint = run(f.root,"lint","demo")
        self.assertEqual(rc,1)
        self.assertEqual(lint,run(f.root,"lint","demo")[1])
        self.assertFalse((f.root/"executed").exists())
        with patch("workflow.run_product",side_effect=AssertionError) as execute:
            for only,stage in (("TEST-1","final"),(None,"green"),(None,"final")):
                with patch("static_checks.scan",wraps=sc.scan) as scan:
                    blocked = f.op("test",only=only,stage=stage)
                    self.assertEqual(blocked["lint"],lint)
                    scan.assert_called_once()
            self.assertEqual(f.op("gate",target="verify")["exit_code"],1)
            path.unlink()
            cs = f.root/"route.cs"
            cs.write_bytes(b"class A {}")
            for stage in ("green","final"):
                self.assertEqual(f.op("test",only=None,stage=stage)["state"],"UNVERIFIED")
            execute.assert_not_called()
        cs.unlink()
        path.write_bytes(b'class BadDTO: pass\n')
        product = f.root/"stock.py"
        product.write_bytes(tw.PRODUCT.replace("b + n","b").encode())
        self.assertEqual(f.op("test",only=None,stage="red")["state"],"RECORDED")
        self.assertNotEqual(f.op("gate",target="verify")["exit_code"],0)

    def test_S10_observation_changed(self):
        import workflow
        f = self.f
        f.manual(human=True)
        f.start()
        f.code()
        record = f.work/"observed.txt"
        record.write_bytes(b"correct")
        data = dict(id="TEST-1",by="fixture",subject=f.op("status")["subject"],observed="correct",
                    file=record.name,sha256=tw.file_hash(record),result="PASS",
                    observations=[dict(claim=k,case="CASE-UI",observed="觀測 "+k,result="PASS")
                                  for k in f.plan["tasks"][0]["claims"]])
        tw.write(f.work/"manual.json",tw.encode(data))
        real = workflow.human
        for path in (f.root/"stock.py",f.v/"guards-base.json"):
            raw = path.read_bytes()
            def change(*args):
                result = real(*args)
                path.write_bytes(raw+b" ")
                return result
            with patch("workflow.human",side_effect=change),self.assertRaises(ValueError):
                f.op("observe",file="manual.json")
            path.write_bytes(raw)
            self.assertNotEqual(f.op("gate",target="verify")["exit_code"],0)
        self.assertEqual(f.op("observe",file="manual.json")["lint"]["state"],"PASS")
