"""Read-only, target-specific release decisions. No product commands or model execution."""
from argparse import Namespace
from pathlib import Path
import os

from changes import BaselineMissing
from delivery import journal, last
import tracing
import architecture
from reconcile import read_json, require
from report import file_hash
from workspace import child, snapshot, hash_object

TARGETS = ("plan","verify","accept","complete")
VERDICTS = ("PASS","FAIL","UNVERIFIED","WAITING_DECISION")


def response(work, target, code, status=None, reason=None, ids=()):
    status = status or {}
    return dict(schema=1, work=work, target=target, verdict=VERDICTS[code], exit_code=code,
                phase=status.get("phase","recheck"), state=status.get("state","BLOCKED"),
                revision=status.get("revision"),subject=status.get("subject"),
                reasons=[dict(code=reason,ids=list(ids))] if reason else [],
                next=(f"workflow.py status {work} --explain" if code and work else None))


def decide(target, status, events, trace):
    level = TARGETS.index(target)+1
    phase, state = status["phase"],status["state"]
    first = last(events, "plan")
    active = events[events.index(first):] if first else []
    approved = last(active, "plan-review")
    if state == "WAITING_DECISION" or (phase=="discovery" and status.get("questions")):
        return 3,"DECISION_REQUIRED",[q["id"] for q in status.get("questions",[]) if isinstance(q,dict) and "id" in q]
    if not approved or approved["verdict"]!="PASS":
        if state in ("FAILED","FAIL") or status.get("verification")=="FAILED":
            return 1,"PLAN_FAILED",[]
        return 2,"PLAN_PENDING",[]
    require(approved["revision"] == first["revision"] == status["revision"],"計畫版本無效")
    if trace["metrics"].get("architecture") != [len(architecture.SECTIONS)] * 2:
        return 2,"ARCHITECTURE_PENDING",[]
    if level==1:
        return 0,None,[]
    if phase=="plan-review":
        return (2,"BEGIN_REQUIRED",[]) if status["can_begin"] else (3,"AUTHORIZATION_REQUIRED",[])
    if status.get("failed") or state=="FAILED":
        return 1,"CHECK_FAILED",status.get("failed",[])
    if phase in ("implementation","verification") or status.get("missing") or status.get("no_changes"):
        return 2,"FINAL_MISSING",status.get("missing",[])+status.get("no_changes",[])
    proof = status.get("lint",{})
    if proof.get("state")=="NEEDS_REVIEW" and not status.get("static_reviewed"):
        if state=="FAIL":
            return 1,"STATIC_REJECTED",[]
        return 2,"STATIC_PENDING",[d["id"] for d in proof["diagnostics"]]
    if not status.get("review_subject") or proof.get("state") not in ("PASS","NEEDS_REVIEW"):
        return 2,"EVIDENCE_MISSING",[]
    required = ("sources","evidence","faults","language","decisions","runtime")
    if any(trace["metrics"][k][0]!=trace["metrics"][k][1] for k in required):
        return 2,"TRACE_GAP",[]
    if level == 2:
        return 0,None,[]
    if phase=="implementation-review" and state=="FAIL":
        return 1,"REVIEW_REJECTED",[]
    if not trace.get("code_map"):
        return 2,"CODE_MAP_PENDING",[]
    if phase!="retrospective" or state not in ("ACCEPTED","COMPLETE") or trace["gaps"]:
        return 2,"ACCEPT_REQUIRED",[]
    if level==4 and state!="COMPLETE":
        return 2,"RETRO_REQUIRED",[]
    return 0,None,[]


def stamp(work):
    """Observe actual receipt bytes on both sides, including the manual references."""
    plan = read_json(child(work,"plan.json"))
    roots = {r["id"]:child(work.parents[2],r["path"],dot=True) for r in plan["repos"]}
    files = {}
    for folder,dirs,names in os.walk(work, onerror=raise_io):
        current = Path(folder)
        dirs[:] = [d for d in dirs if d not in ("__pycache__",".git",".hypothesis")]
        for name in dirs + names:
            rel = (current/name).relative_to(work).as_posix()
            path = child(work,rel)
            if path.is_file() and path.suffix != ".pyc":
                files[rel] = file_hash(path)
    return hash_object([sorted(files.items()),snapshot(roots,plan)])


def raise_io(error):
    raise error


def check(work, args, inspect):
    before = stamp(work)
    events = journal(work)
    status = inspect(work,Namespace(command="status",work=work.name))
    trace = tracing.matrix(work,status)
    code,reason,ids = decide(args.target,status,events,trace)
    require(events==journal(work) and before==stamp(work),"查驗期間版本異動")
    return response(work.name,args.target,code,status,reason,ids)


def invalid(work, target, error):
    return response(work,target,2,reason="BASELINE_MISSING" if isinstance(error,BaselineMissing) else "INVALID_INPUT")
