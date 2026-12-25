"""6.2 A → B with independent reports and real in-memory SQLite transactions."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import notification_fixture as fixture
import test_workflow as tw
from test_gate import run
import challenges
import delivery
import glossary
import guards
import static_checks
from workspace import hash_object


class Regression(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="harness-guard-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.catalog = self.root/guards.CATALOG

    def test_R01_R02_R03_R04_R05_R06_R07_R08_R09_R12_workflow(self):
        a = fixture.Notification(self.root)
        a.launch(a.prepare())
        self.assertEqual(a.op("test",only=None,stage="red")["state"],"RECORDED")
        red = delivery.archived(a.work,tw.journal(a.work)[-1]["proof"])
        self.assertEqual(red["case_results"][a.case][fixture.METHOD],"Failed")
        with self.assertRaises(ValueError):
            a.op("guard",publish=fixture.RULE)
        a.fix()
        info = a.op("test",only=None)
        proof = delivery.archived(a.work,tw.journal(a.work)[-1]["proof"])
        self.assertEqual((proof["count"],proof["fault_results"][a.fault]["result"]),(37,"PASS"))
        self.assertTrue(proof["control_sha256"])
        roots = dict(member=a.repo)
        check = a.plan["checks"][0]
        fault = check["faults"][-1]
        for new in ('    import unittest\n    raise unittest.SkipTest("skip")',
                    '    raise RuntimeError("unexpected profile notification")',
                    '    return 200, name if len(name)==1 else ""',
                    '    return 422, name'):
            observed = challenges._attempt(a.work,a.plan,roots,tw.snapshot(roots,a.plan),check,dict(fault,new=new))
            self.assertFalse(observed.get("detected"))
        a.close(info)
        one,two = a.items
        for rows in ([one],[two],[one,one,two],[dict(one,source=one["source"].replace("plan-","implementation-")),two]):
            a.save(rows)
            with self.assertRaises(ValueError):
                a.op("retro")
            self.assertEqual(a.op("status")["state"],"ACCEPTED")
        a.save([dict(source=item["source"],kind="manual",reason="外部郵件由隔離人員抽查",
                     owner="練習測試員",evidence="人工觀測通知次數為零",recheck="每次更動寄送介面") for item in a.items])
        self.assertEqual(a.op("retro")["state"],"COMPLETE")
        with self.assertRaises(ValueError):
            a.op("guard",publish=fixture.RULE)
        a.save(a.items)
        self.assertEqual(a.op("gate",target="accept")["exit_code"],0)
        self.assertEqual(a.op("gate",target="complete")["exit_code"],2)
        with self.assertRaises(ValueError):
            a.op("guard",publish=fixture.RULE)
        a.op("retro")
        self.assertEqual(a.op("gate",target="complete")["exit_code"],0)
        # A clean Git object store is required, even when the current product is present.
        begin = delivery.last(tw.journal(a.work),"begin")
        record = begin["records"]["member"]["member.py"]
        self.assertEqual(record["kind"],"git")
        oid = record["oid"]
        blob = self.root/".git/objects"/oid[:2]/oid[2:]
        parked = blob.with_suffix(".offline")
        blob.rename(parked)
        try:
            for target in ("plan","verify","accept","complete"):
                code,data = run(self.root,"gate","A","--target",target)
                self.assertEqual((code,data["reasons"][0]["code"]),(2,"BASELINE_MISSING"))
        finally:
            parked.rename(blob)
        self.assertEqual(run(self.root,"gate","A","--target","complete")[0],0)
        preview = a.op("guard",publish=fixture.RULE)
        stale = a.op("guard",publish="REG-IO")["proposal"]
        submit = dict(publish=fixture.RULE,apply=preview["proposal"],quote=guards.CONSENT)
        for rejected in ("請實作",glossary.CONSENT,"不同意"):
            with self.assertRaises(ValueError):
                a.op("guard",**dict(submit,quote=rejected))
        self.assertFalse(self.catalog.exists())
        lock = self.catalog.with_suffix(".lock")
        lock.write_bytes(b"other")
        with self.assertRaises(FileExistsError):
            a.op("guard",**submit)
        self.assertEqual(lock.read_bytes(),b"other")
        lock.unlink()
        with patch("guards.write",side_effect=OSError), self.assertRaises(OSError):
            a.op("guard",**submit)
        self.assertFalse(lock.exists() or self.catalog.exists())
        self.assertEqual(a.op("guard",**submit)["state"],"UPDATED")
        self.assertEqual(a.op("guard",**submit)["state"],"UNCHANGED")
        with self.assertRaises(ValueError):
            a.op("guard",publish="REG-IO",apply=stale,quote=guards.CONSENT)
        self.assertEqual(len(guards.catalog(self.root)["publications"]),1)
        a.update(publish="REG-IO")
        b = fixture.Notification(self.root,"B")
        self.assertNotIn("import_rules",b.plan)
        bound = b.op("guard")
        link = next(r for r in bound["matches"] if r["id"]==fixture.RULE)
        self.assertEqual((link["origin"],link["check"],link["claim"],link["case"],link["fault"]),
                         ("A","TEST-2","CLAIM-10","CASE-02","FAULT-10"))
        self.assertFalse(bound["gaps"])
        a.update(retire=fixture.RULE,reason="合成測試結束")
        self.assertTrue(b.op("guard")["catalog_changed"])
        self.assertNotIn(fixture.RULE,[r["id"] for r in guards.seed(b.work.parent/"C",False)["entries"]])
        alt = deepcopy(b.plan)
        alt["tasks"] = [alt["tasks"][0]]
        self.assertFalse(guards.bindings(b.work,alt)["matches"])
        b.launch(b.prepare())
        handler = b.repo/"member.py"
        handler.write_bytes(b"import smtp.client\n"+handler.read_bytes())
        self.assertEqual(b.op("lint")["diagnostics"][0]["rule"],"REG-IO")
        b.fix()
        handler.write_bytes(handler.read_bytes().replace(fixture.OLD.encode(),fixture.BAD.encode()))
        failed = b.op("test",only=None)
        self.assertEqual(failed["state"],"FAILED")
        self.assertEqual(run(self.root,"gate","B","--target","verify")[0],1)
        self.assertTrue(fixture.member_changes(failed))
        with self.assertRaises(ValueError):
            b.op("accept")
        b.fix()
        self.assertEqual(b.op("test",only=None)["phase"],"implementation-review")
        trace = b.op("trace")
        self.assertIn(link,trace["guards"]["matches"])
        self.assertTrue(trace["claims"][b.claim]["faults"][0]["receipt"])
        self.assertEqual(b.op("gate",target="verify")["exit_code"],0)
        snap = b.work/guards.BASE
        original = snap.read_bytes()
        for changed in (None,b"{}"):
            if changed is None:
                snap.unlink()
            else:
                snap.write_bytes(changed)
            self.assertEqual(run(self.root,"gate","B","--target","verify")[0],2)
            snap.write_bytes(original)

    def test_R09_bad_import_controls(self):
        rule = dict(language="python",forbid="smtp")
        for pair in (["import sys","import smtp"],["import os","import sys"],
                     ["import smtp, smtp.client","import sys"],["import smtp","from . import smtp"]):
            with self.assertRaises(ValueError):
                static_checks.control(self.root,rule,pair)
        with self.assertRaises(ValueError):
            static_checks.control(self.root,rule,["import smtp, storage","import sys"],[dict(forbid="storage")])
        static_checks.control(self.root,rule,["from smtp.client import send","import smtp_tools"])

    def test_R10_R11_R12_paths_ambiguity_and_catalog(self):
        f = fixture.Notification(self.root)
        rule = dict(id=fixture.RULE,kind="test",repo="sample",source="decision/a/D-1",work="prev",
                    paths=["src/UI/","accept_profile.py"],proof="a"*64,active=True,version=1,
                    test=fixture.METHOD,path="accept_profile.py",failure=fixture.MESSAGE)
        base = tw.read_json(f.work/guards.BASE)
        base["entries"] = [rule]
        tw.write(f.work/guards.BASE,tw.encode(base))
        f.plan["guard_base"] = hash_object(base)
        task = f.plan["tasks"][1]
        for path,hit in (("src/UI/a.py",True),("src/",True),("src/UIX/a.py",False),("accept_profile.py",True)):
            task["paths"] = [path]
            self.assertEqual(bool(guards.bindings(f.work,f.plan)["matches"]),hit)
        for mode in ("method","fault","double","human","repo"):
            p = deepcopy(f.plan)
            c = p["checks"][0]
            if mode=="method":
                c["case_tests"][f.case].remove(fixture.METHOD)
            elif mode=="fault":
                c["faults"].pop()
            elif mode=="double":
                p["checks"].append(dict(c,id="TEST-3"))
            elif mode=="human":
                c["kind"]="human"
            else:
                c["repo"]="other"
            self.assertTrue(guards.bindings(f.work,p)["gaps"])
        f.plan.pop("import_rules")
        f.plan["repos"][0]["id"] = task["repo"] = "renamed"
        f.plan["tasks"] = [task]
        self.assertTrue(guards.bindings(f.work,f.plan)["gaps"])
        f.plan["repos"][0]["path"] = "other"
        self.assertFalse(guards.bindings(f.work,f.plan)["matches"])
        for rows in ([rule,rule],[dict(rule,kind="exec")],[dict(rule,argv=["touch","ran"])],
                     [dict(rule,paths=["../outside"])],[dict(rule,paths=[".git/"])]):
            with self.assertRaises(ValueError):
                guards.validate(self.root,rows)
        self.catalog.write_bytes(b"{")
        with self.assertRaises(ValueError):
            guards.seed(f.work.parent/"C",False)
        self.assertFalse((self.root/"ran").exists())

    def test_R12_symlink(self):
        (self.root/".harness").mkdir()
        try:
            self.catalog.symlink_to(self.root/"external")
        except OSError:
            self.skipTest("symlinks unavailable on host")
        with self.assertRaises(ValueError):
            guards.catalog(self.root)
