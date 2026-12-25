"""Compare a proposed task list with the first product and last approved scope."""
from __future__ import annotations

import subprocess

from delivery import archived, last
from reconcile import require
from report import file_hash
from workspace import SNAPSHOT_VERSION, git_worktree, hash_object, matches, rows


def _started_plan(work, events, start):
    event = last(events, "plan", revision=start["revision"])
    frozen = archived(work, event["frozen"])
    require(hash_object(frozen) == start["revision"], "開工證據版本不符")
    return frozen


def _roots(plan):
    return {key: (repo["path"], repo["mode"], sorted(repo.get("artifact_dirs", [])))
            for key, repo in rows(plan, "repos").items()}


def _legacy_outputs(root, original, current):
    """Only omit ignored .NET outputs from old filesystem scans, never change the receipt."""
    names = [n for n in original.keys() - current.keys()
             if {"bin", "obj"}.intersection(n.split("/")[:-1])]
    if not names or not git_worktree(root):
        return []
    require(all(original.get(n) == current.get(n) for n in original.keys() | current.keys()
                if n.split("/")[-1] == ".gitignore"), "忽略規則已變動，請先核對舊快照")
    probe = subprocess.run(["git", "--no-optional-locks", "-C", str(root),
                            "check-ignore", "-z", "--stdin"], input=("\0".join(names)+"\0").encode(),
                           capture_output=True, timeout=60)
    require(probe.returncode in (0, 1), "無法核對舊版 Git 產物")
    return sorted(set(names) & set(probe.stdout.decode().split("\0")))


def compare(work, events, plan, roots, base):
    starts = [e for e in events if e["event"] == "begin"]
    require(starts, "尚未開工，請使用 plan")
    first = _started_plan(work, events, starts[0])
    previous = _started_plan(work, events, starts[-1]) if len(starts) > 1 else first
    require(first["plan"].get("guard_base")==plan.get("guard_base"),"重新規劃無法變更回歸快照")
    require(_roots(first["plan"]) == _roots(previous["plan"]) == _roots(plan),
            "開工後不可更換 Repo、角色或排除目錄")
    roots_config = rows(plan, "repos")
    initial_repos = rows(first["plan"], "repos")
    require(plan["version"] == first["plan"]["version"] and
            all(repo.get("baseline") == initial_repos[key].get("baseline")
                for key, repo in roots_config.items()), "開工後不可改寫版本或原始基準")
    require(first.get("snapshot_version", 1) in (1, SNAPSHOT_VERSION), "未知的基準快照版本")
    origin = first["base"]
    impact = {}
    for key, original in origin.items():
        tasks = [t for t in plan["tasks"] if t["repo"] == key and roots_config[key]["mode"] == "change"]
        old = [p for t in previous["plan"]["tasks"] if t["repo"] == key for p in t["paths"]]
        new = sorted({p for t in tasks for p in t["paths"] if not matches(p, old)})
        current = base[key]
        artifacts = (_legacy_outputs(roots[key], original, current)
                     if first.get("snapshot_version", 1) == 1 else [])
        files = original.keys() | current.keys()
        changes = sorted(n for n in files - set(artifacts) if original.get(n) != current.get(n))
        approved, expanded, outside = [], [], []
        for name in changes:
            if matches(name, old) and any(matches(name, t["paths"]) for t in tasks):
                approved.append(name)
            elif any(name in t["paths"] for t in tasks):
                # An already modified file needs its own line, not a widened wildcard.
                expanded.append(name)
            else:
                outside.append(name)
        affected = [t for t in tasks if any(p in new for p in t["paths"])
                    or any(matches(n, t["paths"]) for n in changes)]
        ac = sorted({a for t in affected for a in t["ac"]})
        checks = [c["id"] for c in plan["checks"] if set(c["ac"]).intersection(ac)]
        impact[key] = dict(approved=approved, expanded=expanded, outside=outside, artifacts=artifacts,
                           added_paths=new, tasks=[t["id"] for t in affected], ac=ac, checks=checks)
    info = dict(original=starts[0]["revision"], previous=starts[-1]["revision"], impact=impact)
    info["proposal"] = hash_object([info, plan, base, file_hash(work/"verification/ledger.json"),
                                    file_hash(work/"context.md")])
    return first, info


def blockers(info):
    return [f"{key} 超出計畫，請逐檔核對任務或保留外部變更 {item['outside'][:6]}"
            for key, item in info["impact"].items() if item["outside"]]


def product_origin(frozen):
    """Use the same projected paths for every status/test/accept after a migration."""
    impact = frozen.get("replan", {}).get("impact", {})
    result = {}
    for key, original in frozen["origin"].items():
        excluded = set(impact.get(key, {}).get("artifacts", []))
        result[key] = {n: h for n, h in original.items() if n not in excluded}
    return result
