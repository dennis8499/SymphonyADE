"""End-to-end 6.2 gate matrix. All instructions and reviews use synthetic projects."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_workflow as tw
import gate

CLI = tw.ROOT / "scripts/workflow.py"
EXPECTED = ["3333","2222","1111","0333","0222","0111","0222","0022",
            "0011","0022","0002","0000","2222"]


def run(root, *args):
    result = subprocess.run([sys.executable,"-I","-B","-X","utf8",CLI,*args],
                            cwd=root,capture_output=True,timeout=90)
    if result.stderr:
        raise AssertionError(result.stderr.decode("utf8","replace"))
    return result.returncode, json.loads(result.stdout)


class Matrix(unittest.TestCase):
    def setUp(self):
        self.f = tw.Case()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def row(self, index, work="demo"):
        f = self.f
        path = f.work.parent / work
        before = gate.stamp(path)
        for target,expected in zip(gate.TARGETS,EXPECTED[index-1]):
            with self.subTest(case=f"G{index:02}",target=target):
                rc,data = run(f.root, "gate",work,"--target",target)
                self.assertEqual(rc,int(expected),data)
                self.assertEqual((data["schema"],data["work"],data["target"],data["exit_code"],
                                  data["verdict"]),(1,work,target,rc,gate.VERDICTS[rc]))
                self.assertTrue({"phase","state","revision","subject","reasons","next"} <= data.keys())
                self.assertEqual(bool(data["reasons"]),bool(rc))
                self.assertEqual(bool(data["next"]),bool(rc))
                if os.environ.get("HARNESS_MATRIX_LOG"):
                    with Path(os.environ["HARNESS_MATRIX_LOG"]).open("a",encoding="utf8") as log:
                        print(json.dumps(dict(case=index,exit=rc,response=data)),file=log)
        self.assertEqual(gate.stamp(path),before)

    def test_G01_G13_cli_matrix_and_invalidation(self):
        f = self.f
        tw.workflow(f.root,argparse.Namespace(command="retry-example",work="open"))
        self.row(1,"open")
        for work in ("open","demo"):
            for argv in (["status",work,"--brief"],["summary",work]):
                self.assertEqual(run(f.root,*argv)[0],0)
        info = f.prepare()
        self.row(2)
        f.review(info,verdict="FAIL")
        self.row(3)
        f.review(info)
        self.row(4)
        f.op("authorize",revision=info["revision"],source="reply",quote="請實作")
        self.row(5)
        f.op("begin",revision=info["revision"],request="請實作")
        f.code()
        product = f.root/"stock.py"
        product.write_text(tw.PRODUCT.replace("b + n","b"),encoding="utf8")
        f.op("test",only=None,stage="red")
        self.row(5)
        f.op("test",only=None)
        self.row(6)
        product.write_text(tw.PRODUCT+"\nif False:\n    @router.post(PATH)\n    def entry(): pass\n",encoding="utf8")
        dynamic = f.op("test",only=None)
        self.assertEqual(dynamic["lint"]["state"],"NEEDS_REVIEW")
        self.assertTrue(f.op("review-template")["static_review"])
        self.row(7)
        f.code()
        f.op("test",only=None,stage="green")
        self.row(5)
        tested = f.op("test",only=None)
        self.row(8)
        f.review(tested,True,verdict="FAIL")
        self.row(9)
        f.review(tested,True)
        self.row(10)
        f.op("accept")
        self.row(11)
        retro = f.work/"retrospective.md"
        retro.write_bytes(b"checked stock")
        f.op("retro")
        self.row(12)
        invoke = subprocess.run
        def git_only(argv,**kwargs):
            self.assertEqual(argv[0],"git")
            return invoke(argv,**kwargs)
        with patch("workflow.run_product",side_effect=AssertionError), patch("subprocess.run",side_effect=git_only):
            self.assertEqual(f.op("gate",target="complete")["exit_code"],0)
        retro.write_bytes(b"altered")
        self.row(11)
        retro.write_bytes(b"checked stock")
        product.write_text(tw.PRODUCT+"# new change\n",encoding="utf8")
        self.row(5)
        f.code()
        for path in (f.work/"plan.json",f.v/"guards-base.json"):
            saved = path.read_bytes()
            path.write_bytes(saved+b" ")
            self.row(13)
            path.write_bytes(saved)
        self.row(12)
        with patch("gate.stamp",side_effect=["old","new"]), self.assertRaises(ValueError):
            f.op("gate",target="complete")
        f.op("test",only=None)
        self.row(8)

    def test_G13_invalid_arguments(self):
        for args in ((),("demo",),("absent","--target","verify"),("demo","--target","wrong")):
            rc,result = run(self.f.root,"gate",*args)
            self.assertEqual((rc,result["exit_code"],result["verdict"]),(2,2,"UNVERIFIED"))

    def test_X04_multirepo_subdirectory_dirty_and_partial(self):
        f = self.f
        f.manual()
        for folder in ("service","consumer"):
            (f.root/folder).mkdir()
        subprocess.run(["git","init","--quiet"],cwd=f.root,check=True)
        subprocess.run(["git","init","--quiet"],cwd=f.root/"consumer",check=True)
        f.plan["repos"][0]["path"]="service"
        f.plan["repos"].append(dict(id="client",path="consumer",mode="verify",ac=["AC-1"],impact="API caller"))
        f.plan["checks"].append(dict(f.plan["checks"][0],id="TEST-2",repo="client"))
        f.code(f.root/"consumer")
        f.start()
        f.code(f.root/"service")
        f.op("test",only="TEST-1")
        self.row(5)
        f.op("test",only="TEST-2")
        self.row(8)
        source = f.root/"consumer/stock.py"
        saved = source.read_bytes()
        source.write_bytes(b"unexpected")
        self.row(13)
        source.write_bytes(saved)
        self.row(8)
        import delivery
        log = f.work/delivery.LOG
        log.write_bytes(log.read_bytes()+b"broken")
        self.row(13)
