"""An isolated SQLite member exercise. No network, real users, or real approvals."""
import argparse
from pathlib import Path
import shutil
import subprocess

import test_workflow as tw
import glossary
import guards
import planning
from review_fixtures import member_changes

ASSETS = tw.ROOT/"assets/member"
RULE = "REG-NOTIFY"
MESSAGE = "unexpected profile notification"
METHOD = "accept_profile.Product.test_no_notification"
SENTENCE = "修改個人顯示名稱時不得發送通知。"
OLD = "    return 200, name"
BAD = "    notify(name)\n"+OLD
SPY = '''
def notify(name):
    """Local, deliberately inert transport."""
    return name


def request_notification(name):
    notify(name)
'''
TEST = '''
    def test_no_notification(self):
        from unittest.mock import patch
        import member
        calls = []
        name = next(r for r in CASES if r["id"] == "SELECTED")["args"][1]
        with patch.object(member, "notify", calls.append):
            member.request_notification(name)
            self.assertEqual(calls, [name], "disconnected recorder")
            calls.clear()
            self.assertEqual(update_profile(self.db, 1, {"displayName": ""})[0], 422)
            self.assertEqual(calls, [])
            result = update_profile(self.db, 1, {"displayName": name})
            self.assertEqual(result, (200, name))
            self.assertEqual(self.names()[1], name)
            self.assertEqual(len(calls), 0, "unexpected profile notification")

'''


def git(root,*args):
    subprocess.run(["git","-C",root,"-c","core.autocrlf=false","-c","user.name=Fixture",
                    "-c","user.email=fixture@example.invalid","-c","commit.gpgsign=false",*args],
                   check=True,capture_output=True)


class Notification(tw.Case):
    """Reuses the workflow test helpers but never runs as a discoverable TestCase."""
    def __init__(self,root,key="A",sample=False):
        super().__init__()
        self.root = root
        self.work = root/".harness/specs"/key
        self.v = self.work/"verification"
        self.repo = root/"sample"
        self.b = key=="B"
        self.case = "CASE-02" if self.b else "CASE-01"
        self.claim = "CLAIM-10" if self.b else "CLAIM-9"
        self.fault = "FAULT-10" if self.b else "FAULT-9"
        self.check = "TEST-2" if self.b else "TEST-1"
        self.plan = p = tw.read_json(ASSETS/"plan.json")
        self.ledger = l = tw.read_json(ASSETS/"ledger.json")
        p["request"] += SENTENCE
        p["summary_cases"].append(self.case)
        p["source_map"].append(dict(id="SRC-3",quote=SENTENCE,req=["REQ-1"]))
        p["tasks"][1]["claims"].append(self.claim)
        p["tasks"][1]["action"] += "，保留成功寫入並檢查不發通知"
        p["import_rules"] = [dict(id="REG-IO",repo="member",paths=["member.py"],language="python",forbid="smtp")]
        if self.b and any(r["id"]=="REG-IO" and r["active"] for r in guards.catalog(root)["entries"]):
            p.pop("import_rules")
        l["sources"].extend("../../../sample/"+name for name in ("profile.html","schema.sql","member.py"))
        l["requirements"][0]["text"] += SENTENCE
        l["rules"].append(dict(id="RULE-07",source="SRC-3",quote=SENTENCE,claims=[self.claim],
                               when="更新成功",then="通知零次",forbidden="發送通知"))
        l["probes"].append(dict(id="PROBE-90",kind="effect",rule="RULE-07",case=self.case,control="CASE-05"))
        l["claims"].append(dict(id=self.claim,ac="AC-1",req=["REQ-1"],cases=[self.case],
                                when="更新會員名稱成功",then="寫入且通知零次",forbidden="發送通知",
                                risk="external",method="先確認通知記錄器有效，再檢查寫入及呼叫次數"))
        backend = l["development"]["backend"][0]
        backend["logic"] += SENTENCE
        backend["bindings"]["logic"].append(self.claim)
        c = p["checks"][0]
        c.update(id=self.check,minimum=37,threshold="37 項具名測試全數通過，成功修改不得通知。",
                 evidence="逐案實測、通知記錄器與九組反例。")
        c["case_tests"][self.case].append(METHOD)
        c["assertions"].append(dict(claims=[self.claim],tests=[METHOD],path="accept_profile.py",
                                   quote=MESSAGE,observe="已儲存且通知呼叫次數為零",failure=MESSAGE))
        c["faults"].append(dict(id=self.fault,claim=self.claim,test=METHOD,path="member.py",
                                old=OLD,new=BAD,message=MESSAGE))
        base = tw.read_json(ASSETS/"language-base.json")
        if not self.b:
            assert not self.repo.exists() and not (root/".harness").exists()
            shutil.copytree(ASSETS/"sample",self.repo,ignore=shutil.ignore_patterns("__pycache__"))
            handler = self.repo/"member.py"
            handler.write_bytes((handler.read_text("utf8").replace(OLD,BAD)+SPY).encode())
            if not sample:
                (root/".harness").mkdir()
                base.pop("sample")
                base["publication"] = dict(work="fixture",quote=glossary.CONSENT)
                tw.write(root/glossary.CATALOG,tw.encode(base))
        test = (ASSETS/"sample/accept_profile.py").read_text("utf8")
        test = test.replace("../scenarios.json",f"../.harness/specs/{key}/scenarios.json")
        marker = "    def test_rollback(self):"
        (self.repo/"accept_profile.py").write_bytes(test.replace(marker,TEST.replace("SELECTED",self.case)+marker).encode())
        if not sample:
            if not self.b:
                git(root,"init","--quiet")
            git(root,"add","--","sample")
            git(root,"commit","--quiet","-m","synthetic "+key)
        if not sample:
            self.op("init")
        else:
            planning.initialize(self.work,p["request"],"feature",sample=True)
            tw.write(self.v/"language-base.json",tw.encode(base))
        l["language"]["base"] = glossary.stamp(tw.read_json(self.v/"language-base.json"))
        planning.save_plan(self.work,p)
        shutil.copytree(self.repo,self.work/"sample",ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("model.py","constraints.py","test_properties.py","mutants.py"):
            shutil.copyfile(ASSETS/name,self.v/name)
        tw.write(self.v/"ledger.json",tw.encode(l))
        tw.write(self.work/"context.md",("合成會員練習，sample 為本次輸入快照。SQLite 記憶體資料庫。"+SENTENCE).encode())

    def op(self,command,**kwargs):
        return tw.workflow(self.root,argparse.Namespace(command=command,work=self.work.name,
                          title=self.plan["request"],kind="feature",**kwargs))

    def prepare(self):
        self.op("baseline")
        report,spec = tw.generate(self.work,90)
        assert report["status"]=="VERIFIED",str([r for r in report["checks"] if r["status"]!="PASS"])[:1200]
        tw.publish(self.work,report,spec)
        info = self.op("plan")
        self.assertEqual(info["state"],"PENDING")
        return info

    def launch(self,info):
        issues = [dict(id=f"PC-{n}",severity="P1",blocking=True,trigger=trigger,impact="意外通知",
                       evidence="TASK-2",resolution="加入對照") for n,trigger in enumerate(("呼叫通知","匯入通訊模組"),1)]
        self.review(info,verdict="FAIL",findings=issues)
        fixes = {i["id"]:dict(fix="增加防護",verification="核對通知與匯入規則",
                 evidence=dict(file="plan.json",quote=value)) for i,value in zip(issues,(MESSAGE,SENTENCE if self.b else "REG-IO"))}
        self.review(info,resolutions=fixes)
        self.op("authorize",revision=info["revision"],source="reply",quote="請實作合成練習")
        self.op("begin",revision=info["revision"])

    def fix(self,solution=None):
        for name in ("member.py","profile.html","schema.sql","test_current.py"):
            path = self.repo/name
            raw = (self.work/"sample"/name).read_bytes()
            if not self.b:
                raw = tw.member_solution(name,raw).replace(BAD.encode(),OLD.encode())
            elif name=="member.py":
                raw = raw.replace(b'form.get("displayName")',b'form.get("displayName", None)')
            elif name=="profile.html":
                raw += b"\n<!-- displayName is preserved -->\n"
            elif name=="schema.sql":
                raw += b"\n-- retain the member name constraint\n"
            path.write_bytes(raw)
            if solution:
                tw.write(solution/name,raw)

    def close(self,state):
        changes = member_changes(state)
        for k,h in state["change_inventory"].items():
            if h["path"]=="member.py":
                changes[k]["claims"].append(self.claim)
        self.review(state,True,changes=changes)
        self.assertEqual(self.op("accept")["state"],"ACCEPTED")
        tw.write(self.work/"retrospective.md","回歸使用通知記錄器及禁止直接寄信的規則。".encode())
        sources = self.op("guard")["sources"]
        one,two = sorted(k for k,v in sources.items() if v)
        self.items = [dict(id=RULE,source=one,kind="test",repo="member",check=self.check,
                           paths=["member.py"],test=METHOD,claim=self.claim,case=self.case,fault=self.fault),
                      dict(id="REG-IO",source=two,kind="forbid_import",bad="bad.txt",good="good.txt")]
        tw.write(self.work/"bad.txt",b"import smtp.client\n")
        tw.write(self.work/"good.txt",b"import smtp_tools\n")

    def save(self,items):
        tw.write(self.work/"prevention.json",tw.encode(dict(schema=1,items=items)))

    def update(self,**args):
        proposal = self.op("guard",**args)["proposal"]
        return self.op("guard",**args,apply=proposal,quote=guards.CONSENT)
