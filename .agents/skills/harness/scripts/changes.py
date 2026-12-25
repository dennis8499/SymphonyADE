"""Reconstruct the original worktree by content. Never infer the baseline from a moving HEAD."""
from __future__ import annotations

import difflib
import os
from pathlib import Path
import re
import subprocess

from claims import bound, evidence_links
from development import items
from reconcile import require, text
from report import digest, file_hash, write
from workspace import child, git_worktree, hash_object, matches, rows, strings


def sensitive(path, raw=b""):
    name = Path(path).name.lower()
    return (name.startswith((".env", "id_rsa", "id_ed25519", ".npmrc", ".pypirc", ".netrc"))
            or name.endswith((".pem",".pfx",".key",".p12",".kdbx",".jks"))
            or re.search(r"(?:^|[._-])(?:secrets?|credentials?|passwords?)(?:[._-]|$)", name)
            or re.search(br"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:\b(?:password|api[_-]?key|access[_-]?token)\s*[:=]\s*['\"][^'\"]+)", raw))


def binary(raw):
    if b"\x00" in raw:
        return True
    try:
        raw.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def cache_file(work, sha):
    require(re.fullmatch("[a-f0-9]{64}", sha), "原始指紋錯誤")
    base = Path(os.getenv("LOCALAPPDATA") or os.getenv("XDG_CACHE_HOME") or Path.home()/".cache").resolve()
    return child(base, "Harness/v6/"+digest(str(work).encode())+"/"+sha)


def git(root, *args):
    return subprocess.run(["git","--no-optional-locks","-C",str(root),*args],
                          capture_output=True,timeout=60,env=dict(os.environ,GIT_NO_LAZY_FETCH="1"))


def blob(root, oid):
    require(re.fullmatch("[a-f0-9]{40,64}",oid), "Git 物件編號無效")
    proc = git(root, "cat-file", "blob", oid)
    return proc.stdout if not proc.returncode else None


def record(work, plan, roots, origin, previous):
    """At begin, only approved original text needs a retrievable per-line baseline."""
    records = {repo: dict(previous.get(repo, {})) for repo in roots}
    for repo, root in roots.items():
        paths = [p for t in plan["tasks"] if t["repo"] == repo for p in t["paths"]]
        candidates = [p for p in origin[repo] if matches(p,paths) and p not in records[repo]]
        if not candidates:
            continue
        tracked = git_worktree(root)
        for path in candidates:
            sha = origin[repo][path]
            source = child(root,path)
            raw = source.read_bytes() if source.is_file() else None
            if raw is not None and digest(raw) != sha:
                raw = None
            if raw is not None and binary(raw):
                records[repo][path] = dict(kind="binary")
                continue
            if tracked:
                for spec in (":./"+path, "HEAD:./"+path):
                    probe = git(root,"rev-parse","--verify","--end-of-options",spec)
                    if probe.returncode:
                        continue
                    oid = probe.stdout.decode().strip()
                    body = blob(root,oid)
                    if body is not None and digest(body) == sha:
                        records[repo][path] = dict(kind="git",oid=oid)
                        break
                if path in records[repo]:
                    continue
            dest = cache_file(work,sha)
            if raw is None and dest.is_file():
                raw = dest.read_bytes()
            require(raw is not None and digest(raw) == sha, f"{repo}/{path} 缺少相符的首次開工基準 {sha}")
            require(not sensitive(path,raw), f"{repo}/{path} 不快取敏感內容，請縮小任務或提供相符 Git 基準")
            dest.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            if not dest.exists():
                write(dest,raw)
            require(file_hash(dest) == sha, f"{repo}/{path} 本機基準不符")
            records[repo][path] = dict(kind="local")
    return records


class BaselineMissing(ValueError):
    pass


def original(work, root, path, sha, record):
    if record["kind"] == "git":
        raw = blob(root,record["oid"])
    else:
        cache = cache_file(work,sha)
        raw = cache.read_bytes() if cache.is_file() else None
    if raw is None or digest(raw) != sha:
        raise BaselineMissing(f"{path} 缺少開工基準或內容已變動 {sha}")
    return raw


def inventory(work, plan, roots, origin, after, changes, records):
    result = {}
    for repo, paths in changes.items():
        for path in paths:
            before, now = origin[repo].get(path), after[repo].get(path)
            ref = records[repo].get(path)
            require(not before or ref, f"{repo}/{path} 缺少核准的基準")
            new = child(roots[repo],path).read_bytes() if now else b""
            require(not now or digest(new) == now, f"{path} 差異讀取時變動")
            opaque = binary(new) or bool(ref and ref["kind"] == "binary")
            old = original(work,roots[repo],path,before,ref) if before and not opaque else b""
            a,b = old.splitlines(True),new.splitlines(True)
            spans = [] if opaque else [op[1:] for op in difflib.SequenceMatcher(
                None,a,b,autojunk=False).get_opcodes() if op[0] != "equal"]
            for i,j,u,v in spans or [(0,0,0,0)]:
                entry = dict(repo=repo,path=path,before=before,after=now,binary=opaque,
                             operation="add" if not before else "delete" if not now else "edit",
                             old=[i+1,j-i],new=[u+1,v-u],
                             tasks=[t["id"] for t in plan["tasks"] if t["repo"] == repo and matches(path,t["paths"])])
                key = "CHANGE-"+hash_object(entry)[:24]
                require(key not in result, "差異編號重複")
                result[key] = entry
    return result


def inspect(work, roots, entry, records):
    """One exact, local text span. Never put source fragments into a published report."""
    repo, path = entry["repo"], entry["path"]
    require(not entry["binary"], "二進位變更請核對原檔指紋及用途")
    before = original(work, roots[repo], path, entry["before"], records[repo][path]) if entry["before"] else b""
    source = child(roots[repo], path)
    after = source.read_bytes() if source.is_file() else b""
    require((digest(after) if source.is_file() else None) == entry["after"], "差異讀取期間檔案已變動")
    require(not sensitive(path, before) and not sensitive(path, after), "敏感內容請在原處查閱")

    def span(raw, location):
        line, count = location
        return b"".join(raw.splitlines(True)[line-1:line-1+count]).decode("utf-8")

    return dict(original=span(before, entry["old"]), candidate=span(after, entry["new"]))


def validate_review(plan,ledger,inventory,review):
    """Programmatic coverage checks. Reviewers still judge the meaning of each hunk."""
    import reviewing
    table = review.get("changes")
    require(isinstance(table,dict) and table.keys() == inventory.keys(), "須逐段核對所有 CHANGE，含新增、刪除及測試")
    tasks = rows(plan,"tasks")
    designs = {i["id"]:i for _,i in items(ledger) if i["mode"] != "na"}
    tests = {(c["repo"],a["path"]) for c in plan["checks"] if c["kind"] == "auto" for a in c["assertions"]}
    claimed, done = set(), set()
    for claim in ledger["claims"]:
        key = claim["id"]
        note = review["coverage"][key]
        reviewing._reason(note.get("assertions"),key+" 斷言核對")
        reviewing._reason(note.get("implementation"),key+" 實作位置及受影響行為")
    for key, row in table.items():
        change = inventory[key]
        require(isinstance(row,dict), f"{key} 缺少判斷")
        for field in ("reason","impact"):
            reviewing._reason(row.get(field),key+" "+field)
        kind = row.get("kind")
        assigned = set(strings(row.get("tasks"),key))
        require(assigned <= set(change["tasks"]), f"{key} 任務路徑不符")
        linked = set(strings(row.get("claims"),key,empty=kind=="technical"))
        require(all(set(tasks[t]["claims"]) & linked for t in assigned) or kind=="technical",
                f"{key} 任務沒有相關承諾")
        require(linked <= {c for t in assigned for c in tasks[t]["claims"]}, f"{key} 任務沒有此承諾")
        repo,path = change["repo"],change["path"]
        if change["operation"] == "delete" and (repo,path) not in tests:
            require(kind == "remove" or (kind == "preserve" and row.get("renamed_to") and
                    any(h["repo"]==repo and h["path"]==row["renamed_to"] and h["operation"]=="add"
                        and h["after"]==change["before"] for h in inventory.values())),
                    f"{key} 刪除須有移除依據或逐位元相符的改名")
        if kind == "technical":
            reviewing._reason(row.get("unchanged"),key+" 無行為影響依據")
            continue
        if kind == "test":
            if (repo, path) not in tests:
                reviewing._reason(row.get("helper"), key+" 測試輔助檔影響")
                require(not any(i["repo"] == repo and i["path"] == path for i in designs.values()),
                        f"{key} 產品設計檔不可視為測試輔助檔")
            cases = set(strings(row.get("cases"),key))
            evidence = {(c,k) for check in plan["checks"] if check["repo"] == repo
                        for c,k,_,a in evidence_links(check)
                        if a.get("path") == path or text(row.get("helper"))}
            require({c for c,k in evidence if k in cases} >= linked and
                    {k for c,k in evidence if c in linked} >= cases,f"{key} 缺少測試與斷言對照")
        else:
            require(kind in ("behavior","remove","preserve") and (repo,path) not in tests,
                    f"{key} 行為未解釋或測試被當成產品")
            if kind == "remove":
                require(text(row.get("decision")) and row.get("decision") in {d["id"] for d in ledger["decisions"] if d["kind"]!="evidence"},f"{key} 缺少移除決議")
            if kind == "preserve":
                reviewing._reason(row.get("baseline"),key+" 保留依據")
            refs = set(strings(row.get("designs"),key))
            require(refs <= designs.keys(), f"{key} 未知設計")
            for d in refs:
                item = designs[d]
                require(item["repo"] == repo and item["mode"] != "reuse" and bound(item) & linked,
                        f"{key} 設計或承諾不符")
                require(item["path"] == path or (kind=="preserve" and row.get("renamed_to")==item["path"])
                        or (kind=="remove" and path in item.get("removed_paths",[])),f"{key} 差異路徑與設計不符")
                if item["path"] == path:
                    claimed.update((d,k) for k in linked & bound(item))
            require(linked <= set().union(*(bound(designs[d]) for d in refs)),f"{key} 額外行為沒有對應設計")
        done.update(assigned)
    missing = {(d,k) for d,item in designs.items() if item["mode"] != "reuse" for k in bound(item)} - claimed
    require(not missing, f"缺少產品實作對照 {sorted(missing)}")
    require(done == tasks.keys(), f"任務缺少實質變更 {sorted(tasks.keys()-done)}")
