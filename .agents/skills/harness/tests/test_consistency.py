"""V4 real filesystem baselines and deliberately misleading evidence."""
from copy import deepcopy
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))

import changes
import product_results
from delivery import observations
from report import digest, encode, write
from workspace import snapshot


class Consistency(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base/"project"/"nested"
        self.root.mkdir(parents=True)
        self.work = self.base/".harness/specs/example"
        self.roots = {"app": self.root}
        self.plan = dict(tasks=[dict(id="TASK-1",repo="app",paths=["stock.py","photo.bin"],claims=["CLAIM-1"])])
        env = patch.dict(os.environ,LOCALAPPDATA=str(self.base/"cache"))
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root/"stock.py"
        write(self.source,b"one\nunchanged\ntwo\n")
        write(self.root/"other.py",b"not in approved scope")
        write(self.root/"photo.bin",b"\x00\xff")

    def record(self):
        self.before = snapshot(self.roots,None)
        return changes.record(self.work,self.plan,self.roots,self.before,{})

    @unittest.skipUnless(shutil.which("git"),"Git unavailable")
    def test_git_subfolder_index_head_and_uncommitted_text(self):
        def git(*args):
            return subprocess.check_output(["git","-C",str(self.root.parent),"-c","core.autocrlf=false",
                    "-c","commit.gpgSign=false","-c","user.name=Fixture","-c","user.email=fixture@example.org",
                    *args],stderr=subprocess.STDOUT).decode().strip()
        git("init","-q")
        original = self.source.read_bytes()
        git("add","nested/stock.py")
        idx = self.record()["app"]["stock.py"]
        self.assertEqual(idx,dict(kind="git",oid=git("rev-parse",":nested/stock.py")))
        git("commit","-qm","synthetic baseline")
        write(self.source,b"staged")
        git("add","nested/stock.py")
        write(self.source,original)
        self.assertEqual(self.record()["app"]["stock.py"],idx)
        self.assertFalse((self.base/"cache/Harness").exists())
        write(self.source,b"unstaged")
        rec = self.record()["app"]["stock.py"]
        self.assertEqual(rec,dict(kind="local"))
        self.assertEqual(changes.original(self.work,self.root,"stock.py",digest(original),idx),original)

    def test_non_git_scope_distinct_hunks_binary_and_lost_baseline(self):
        records = self.record()
        self.assertEqual(records["app"],{"stock.py":{"kind":"local"},"photo.bin":{"kind":"binary"}})
        sha = self.before["app"]["stock.py"]
        cache = changes.cache_file(self.work,sha)
        self.assertEqual([cache],[p for p in (self.base/"cache").rglob("*") if p.is_file()])
        write(self.source,b"edit\nunchanged\ntwo\nnotify()\n")
        write(self.root/"photo.bin",b"\x00new")
        def inventory():
            return changes.inventory(self.work,self.plan,self.roots,self.before,snapshot(self.roots,None),
                                     {"app":["stock.py","photo.bin"]},records)
        diff = inventory()
        self.assertEqual(inventory(),diff)
        self.assertEqual([v["new"] for v in diff.values()],[[1,1],[4,1],[1,0]])
        self.assertTrue(list(diff.values())[-1]["binary"])
        extra = list(diff.values())[1]
        self.assertEqual(changes.inspect(self.work,self.roots,extra,records),dict(original="",candidate="notify()\n"))
        self.assertEqual(changes.inspect(self.work,self.roots,list(diff.values())[0],records)["original"],"one\n")
        self.assertEqual(changes.record(self.work,self.plan,self.roots,self.before,records),records)
        write(cache,b"unrelated")
        with self.assertRaisesRegex(ValueError,"基準"):
            inventory()
        cache.unlink()
        with self.assertRaisesRegex(ValueError,"基準"):
            inventory()

    def test_sensitive_local_text_never_cached(self):
        write(self.source,b'password="synthetic-value"')
        with self.assertRaisesRegex(ValueError,"敏感"):
            self.record()
        self.assertFalse((self.base/"cache/Harness").exists())

    def test_human_case_coverage_and_result(self):
        check = dict(assertions=[dict(claims=["CLAIM-1"],tests=["CASE-1","CASE-2"])])
        proof = dict(result="PASS",observations=[
            dict(claim="CLAIM-1",case="CASE-1",observed="shows member",result="PASS"),
            dict(claim="CLAIM-1",case="CASE-2",observed="blocks submission",result="PASS")])
        observations(check,proof)
        for edit in (lambda rows:rows.pop(),lambda rows:rows[1].update(case="CASE-1"),
                     lambda rows:rows[0].update(result="FAILED"),lambda rows:rows[1].update(observed="")):
            bad = deepcopy(proof)
            edit(bad["observations"])
            with self.assertRaises(ValueError):
                observations(check,bad)

    def test_json_target_must_be_assertion_not_skip_or_error(self):
        check = dict(report="json",case_tests={"CASE-1":["API","Form"]})
        fault = dict(test="API",message="wrong user")
        source = [dict(name="API",outcome="Failed",failure_kind="assertion",message="wrong user"),
                  dict(name="Form",outcome="Passed")]
        def detected(rows,code=1):
            write(self.root/"results.json",encode(rows))
            return product_results.detected(check,self.root,"",{"exit":code},fault)
        self.assertTrue(detected(source))
        self.assertFalse(detected(source,2))
        for edit in (lambda r:r[0].update(failure_kind="error"),lambda r:r[0].update(message="offline"),
                     lambda r:r[1].update(outcome="NotExecuted"),lambda r:r.pop(),
                     lambda r:r[0].update(outcome="Passed")):
            bad = deepcopy(source)
            edit(bad)
            self.assertFalse(detected(bad))

    def test_trx_assertion_message_and_complete_counters(self):
        check = dict(report="trx",case_tests={"CASE-1":["API"]})
        fault = dict(test="API",message="wrong user")
        body = ('<TestRun><Results><UnitTestResult testName="API" outcome="Failed">'
                '<Output><ErrorInfo><Message>Assert.Equal failed: wrong user</Message></ErrorInfo></Output>'
                '</UnitTestResult></Results><ResultSummary outcome="Failed">'
                '<Counters total="1" passed="0" failed="1"/></ResultSummary></TestRun>')
        def detected(text):
            write(self.root/"receipt.trx",text.encode())
            return product_results.detected(check,self.root,"",{"exit":1},fault)
        self.assertTrue(detected(body))
        for message in ("Assert failed: wrong user", "Assert.Equal() Failure: wrong user",
                        "Assert.AreEqual failed. Expected wrong user",
                        "NUnit.Framework.AssertionException : wrong user",
                        "Microsoft.VisualStudio.TestTools.UnitTesting.AssertFailedException: wrong user"):
            with self.subTest(message=message):
                self.assertTrue(detected(body.replace("Assert.Equal failed: wrong user", message)))
        for message in ("System.InvalidOperationException : Unexpected status: wrong user",
                        "System.InvalidOperationException: 未預期的結果 wrong user",
                        "System.IO.IOException: Assert.Equal failed: wrong user",
                        "System.Exception: wrong user\nAssert failed: wrong user",
                        "Expected wrong user", "預期 wrong user", "wrong user"):
            with self.subTest(message=message):
                self.assertFalse(detected(body.replace("Assert.Equal failed: wrong user", message)))
        self.assertFalse(detected(body.replace("Assert.Equal","IOException")))
        self.assertFalse(detected(body.replace("wrong user","timeout")))
        self.assertFalse(detected(body.replace('failed="1"', 'failed="1" timeout="1"')))
        with self.assertRaises(ValueError):
            detected(body.replace('total="1"','total="2"'))
