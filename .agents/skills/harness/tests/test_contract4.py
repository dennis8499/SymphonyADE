"""V4 obligations. Every negative control starts from an otherwise valid plan."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from argparse import Namespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from reconcile import read_json, reconcile
from workspace import validate
from workflow import workflow
import product_results
import changes
from review_fixtures import member_changes
from report import encode, write


class Contract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.work = self.root/".harness/specs/demo"
        self.op("member-example")
        self.plan = read_json(self.work/"plan.json")
        self.ledger = read_json(self.work/"verification/ledger.json")
        self.check = self.plan["checks"][0]

    def op(self, command, **kw):
        return workflow(self.root, Namespace(command=command, work="demo", **kw))

    def test_required_tests_cannot_be_replaced_by_counts(self):
        validate(self.work,self.plan,self.ledger)
        names = [n for tests in self.check["case_tests"].values() for n in tests]
        for name in ("accept_profile.Product.test_form","test_current.Profile.test_api",
                     "test_current.Profile.test_form","test_current.Profile.test_constraint"):
            with self.subTest(name=name):
                observed = [f"{s.split('.')[-1]} ({s}) ... ok" for s in names if s != name]
                observed.append("test_extra (Other.test_extra) ... ok")
                proof = product_results.summarize(self.check,None,"\n".join(observed),0)
                self.assertEqual(proof["result"],"FAILED")

    def test_legacy_refused_without_writing(self):
        for v in (1,2,3,4,5):
            write(self.work/"plan.json",encode(dict(self.plan,version=v)))
            with self.assertRaisesRegex(ValueError,"v6"):
                self.op("baseline")
            self.assertFalse((self.work/"evidence").exists())
            with self.assertRaises(ValueError):
                reconcile(dict(self.ledger,version=v))

    def test_orphans_and_missing_rollback(self):
        validate(self.work,self.plan,self.ledger)
        self.assertEqual(self.plan["version"],6)
        for edit in (
            lambda p,l: l["claims"].pop(),
            lambda p,l: l["claims"][5].update(risk="standard"),
            lambda p,l: l["claims"][2].update(risk="standard"),
            lambda p,l: l["claims"][0].update(cases=["CASE-unknown"]),
            lambda p,l: l["development"]["backend"][0]["bindings"].pop("transaction"),
            lambda p,l: p["tasks"][0].update(claims=[]),
            lambda p,l: p["checks"][0]["assertions"].clear(),
            lambda p,l: p["checks"][0]["faults"].clear(),
            lambda p,l: p["checks"][0]["faults"][0].update(path="accept_profile.py"),
            lambda p,l: p["checks"][0]["faults"][0].update(message="other"),
            lambda p,l: p["checks"][0]["faults"].append(dict(p["checks"][0]["faults"][0],id="FAULT-99")),
        ):
            p,l=deepcopy((self.plan,self.ledger))
            edit(p,l)
            with self.assertRaises(ValueError):
                validate(self.work,p,l)

    def test_approved_path_does_not_explain_an_extra_notification_or_deletion(self):
        inventory = {"CHANGE-"+str(i):dict(repo="member",path=path,tasks=["TASK-"+str(i)],operation="edit")
                     for i,path in enumerate(["schema.sql","member.py","profile.html"],1)}
        record = dict(changes=member_changes(dict(change_inventory=inventory)),
                      coverage={c["id"]:dict(implementation="fixture "+c["id"],assertions="test "+c["id"])
                                for c in self.ledger["claims"]})
        def validate_review():
            changes.validate_review(self.plan,self.ledger,inventory,record)
        validate_review()
        inventory["CHANGE-extra"] = dict(inventory["CHANGE-2"],old=[8,0],new=[8,1])
        with self.assertRaisesRegex(ValueError,"CHANGE"):
            validate_review()
        note = dict(reason="notify()",impact="unexpected email",kind="behavior",tasks=["TASK-2"],
                    claims=["CLAIM-7"],designs=["FE-1"])
        record["changes"]["CHANGE-extra"] = note
        with self.assertRaisesRegex(ValueError,"承諾"):
            validate_review()
        note.update(kind="technical",claims=[],unchanged="TODO")
        with self.assertRaisesRegex(ValueError,"無行為影響"):
            validate_review()
        note.update(kind="test",helper="fixture",claims=["CLAIM-1"],cases=["CASE-04"])
        with self.assertRaisesRegex(ValueError,"輔助檔"):
            validate_review()
        inventory["CHANGE-extra"].update(operation="delete")
        note.update(kind="technical",unchanged="cleanup")
        with self.assertRaisesRegex(ValueError,"刪除"):
            validate_review()
        note.update(kind="remove",designs=["BE-1"])
        with self.assertRaisesRegex(ValueError,"決議"):
            validate_review()
