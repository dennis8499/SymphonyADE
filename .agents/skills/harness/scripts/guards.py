"""Freeze declarative regression obligations. A project catalog never supplies executable code."""
from datetime import datetime, timezone
import re

from delivery import archived, last, final_proofs
from reconcile import read_json, require, text
from report import encode, file_hash, write
from workspace import child, fields, hash_object, identifier, matches, reserved, strings

CATALOG = ".harness/guards.json"
BASE = "verification/guards-base.json"
CONSENT = "同意更新專案回歸規則"


def paths(root, names):
    for path in strings(names, "paths"):
        child(root, path.removesuffix("/"))
        require(not reserved(path) and not any(c in path for c in "*?[]"), f"規則路徑無效 {path}")


def import_rule(rule):
    require(rule["language"] in ("python", "csharp") and
            re.fullmatch(r"[^\W\d]\w*(?:\.[^\W\d]\w*)*", rule["forbid"]), "禁止匯入的語言或前綴無效")


def validate(root, entries):
    require(isinstance(entries, list), "規則清單無效")
    seen = set()
    for row in entries:
        key = identifier(row["id"])
        require(key not in seen, f"重複規則 {key}")
        seen.add(key)
        base = child(root, row["repo"], dot=True)
        paths(base, row["paths"])
        fields(row, "source", "work", "proof")
        identifier(row["work"])
        require(type(row["version"]) is int and row["version"] > 0 and type(row["active"]) is bool
                and re.fullmatch("[0-9a-f]{64}", row["proof"]), "規則版本或證據無效")
        keys = {"id", "kind", "repo", "paths", "source", "work", "proof", "version", "active"}
        if row["kind"] == "test":
            keys.update(("path", "test", "failure"))
            fields(row, "path", "test", "failure")
            paths(base, [row["path"]])
            require(matches(row["path"], row["paths"]), f"{key} 測試檔未納入範圍")
        else:
            require(row["kind"] == "forbid_import", f"{key} 未知規則")
            keys.update(("language", "forbid"))
            import_rule(row)
        require(row.keys() == keys, f"{key} 不接受額外欄位或外部命令")


def catalog(root):
    path = child(root, CATALOG)
    if not path.exists():
        return dict(schema=1, entries=[], publications=[])
    data = read_json(path)
    require(data.keys() == {"schema", "entries", "publications"} and data["schema"] == 1
            and isinstance(data["publications"], list), "無法辨識回歸目錄")
    validate(root, data["entries"])
    history = {}
    for item in data["publications"]:
        fields(item, "work", "proposal", "quote", "time")
        require(set(item)=={"work","quote","proposal","change","time","reason"}
                and re.fullmatch("[0-9a-f]{64}", item["proposal"]), "共用歷程格式錯誤")
        require(item["quote"] == CONSENT, "回歸規則缺少共用同意")
        entry = item["change"]
        validate(root, [entry])
        key = entry["id"]
        require((entry["active"] and item["reason"] is None and item["work"]==entry["work"]) or
                (not entry["active"] and text(item["reason"]) and key in history and history[key]["active"]
                 and entry==dict(history[key],active=False,version=history[key]["version"]+1)), "發布或退役紀錄錯誤")
        require(entry["version"] == history.get(key, {}).get("version", 0)+1, "共用歷程不連續")
        history[key] = entry
    require({r["id"]: r for r in data["entries"]} == history, "共用規則與歷程不符")
    return data


def seed(work, sample):
    current = catalog(work.parents[2]) if not sample else dict(schema=1, entries=[], publications=[])
    return dict(schema=1, sample=sample, catalog=hash_object(current),
                entries=[e for e in current["entries"] if e["active"]])


def base(work, plan):
    path = child(work, BASE)
    require(plan.get("guard_version") == 1 and path.is_file(), "缺少 6.2 規則快照，請以原版續作或另建工作")
    saved = read_json(path)
    require(set(saved)=={"schema","sample","catalog","entries"} and type(saved["sample"]) is bool
            and all(r["active"] for r in saved["entries"]), "回歸規則快照格式異常")
    require(saved["schema"] == 1 and hash_object(saved) == plan.get("guard_base"), "規則快照不符")
    validate(work.parents[2], saved["entries"])
    return saved


def candidates(plan, entry, repo):
    for check in plan.get("checks", []):
        if check["repo"] != repo or check["kind"] != "auto":
            continue
        name = entry["test"]
        for f in check.get("faults", []):
            if f["message"] != entry["failure"] or f["test"] != name:
                continue
            for a in check["assertions"]:
                if (name in a["tests"] and a["path"] == entry["path"] and f["claim"] in a["claims"]
                        and a.get("failure") == entry["failure"]):
                    for case, names in check["case_tests"].items():
                        if name in names:
                            yield dict(check=check["id"], case=case, claim=f["claim"],
                                       test=name, fault=f["id"])


def bindings(work, plan):
    frozen = base(work, plan)
    root = work.parents[2]
    repos = {r["id"]: r for r in plan["repos"]}
    found, gaps, rules = [], [], []
    ids = {e["id"] for e in frozen["entries"]}
    for rule in plan.get("import_rules", []):
        key = identifier(rule["id"])
        require(key not in ids and set(rule) == {"id","repo","paths","language","forbid"},
                f"{key} 匯入規則重複或格式錯誤")
        ids.add(key)
        paths(child(root, repos[rule["repo"]]["path"], dot=True), rule["paths"])
        import_rule(rule)
        rules.append(rule)
    for e in frozen["entries"]:
        owner = child(root, e["repo"], dot=True)
        targets = [child(owner, p.removesuffix("/")) for p in e["paths"]]
        hit = set()
        for k, repo in repos.items():
            folder = child(root, repo["path"], dot=True)
            scope = [child(folder, p.removesuffix("/")) for t in plan["tasks"]
                     if t["repo"] == k for p in t["paths"]]
            if repo["mode"] == "verify":
                scope.append(folder)
            if any(x.is_relative_to(y) or y.is_relative_to(x) for x in scope for y in targets):
                hit.add(k)
        if not hit:
            continue
        item = dict(id=e["id"], kind=e["kind"], version=e["version"], origin=e["work"], source=e["source"])
        found.append(item)
        if len(hit) != 1 or child(root, repos[next(iter(hit))]["path"], dot=True) != owner:
            gaps.append(f"{e['id']} 請核對規則所屬 Repo")
            continue
        repo, = hit
        item["repo"] = repo
        if e["kind"] == "forbid_import":
            rules.append(dict(e, repo=repo))
        else:
            options = list(candidates(plan, e, repo))
            if len(options) != 1:
                gaps.append(f"{e['id']} {e['test']} 需要唯一的本版 CASE、斷言與 FAULT，目前 {len(options)} 筆")
            else:
                item.update(options[0])
    return dict(matches=found, gaps=gaps, rules=rules)


def sources(events, work, ledger, revision):
    opened, resolved = {}, {}
    for event in events:
        stage = event["event"]
        if stage not in ("plan-review", "implementation-review"):
            continue
        record = archived(work, event["proof"])
        for f in record["findings"]:
            key = stage, f["id"]
            name, required = opened.get(key, (f"{stage}/{event['digest']}/{f['id']}", False))
            require(type(f.get("recurring", False)) is bool, "recurring 應為布林值")
            opened[key] = name, required or f["blocking"] or f["severity"] in ("P0","P1") or f.get("recurring", False)
        for k in record.get("resolutions", {}):
            name, required = opened.pop((stage,k))
            resolved[name] = required
    for d in ledger["decisions"]:
        if d["kind"] == "behavior":
            resolved[f"decision/{revision}/{d['id']}"] = False
    return resolved


def prevention(work, events, status, plan, ledger, *, evaluate=False):
    """All automatic entries need a live control. Read-only callers never re-run the parser."""
    needed = sources(events, work, ledger, status["revision"])
    path = child(work, "prevention.json")
    data = read_json(path) if path.is_file() else dict(schema=1, items=[])
    require(data.keys() == {"schema","items"} and data["schema"] == 1 and isinstance(data["items"], list),
            "prevention.json 格式錯誤")
    checks = {c["id"]: c for c in plan["checks"]}
    current = events[events.index(last(events, "plan")):]
    receipts = final_proofs(current, status.get("subject"), checks)
    entries, handled, files = {}, set(), {}
    for row in data["items"]:
        source, kind = row["source"], row["kind"]
        require(source in needed and source not in handled, f"未知或重複處置 {source}")
        handled.add(source)
        if kind == "manual":
            fields(row, "reason", "evidence", "owner", "recheck")
            require(set(row) == {"source","kind","reason","evidence","owner","recheck"}, "人工處置不可冒充自動證據")
            continue
        key = identifier(row["id"])
        require(key not in entries, "回歸編號重複")
        allowed = {"id","kind","source","replaces"}
        allowed.update(("check","repo","fault","test","claim","paths","case") if kind=="test" else ("bad","good"))
        require(row.keys() <= allowed,"回顧處置欄位錯誤")
        if kind == "test":
            check = checks[row["check"]]
            repo = row["repo"]
            fault, = [f for f in check["faults"] if f["id"] == row["fault"]]
            anchor, = [a for a in check["assertions"] if row["test"] in a["tests"]
                       and row["claim"] in a["claims"] and a.get("failure") == fault["message"]]
            entry = dict(path=anchor["path"], test=row["test"], failure=fault["message"])
            option, = candidates(plan, entry, repo)
            require(all(row[k] == v for k,v in option.items()), f"{key} 本版對應錯誤")
            proof = archived(work, receipts[check["id"]])
            require(proof["result"] == "PASS" and proof.get("control_sha256")
                    and proof["fault_results"][fault["id"]]["result"] == "PASS", f"{key} 反例無效")
            scope = sorted(set(strings(row["paths"],key)) | {fault["path"],anchor["path"]})
        else:
            require(kind=="forbid_import", f"未知處置 {kind}")
            rule, = [r for r in plan["import_rules"] if r["id"] == key]
            repo, scope = rule["repo"], rule["paths"]
            entry = dict(language=rule["language"], forbid=rule["forbid"])
            pair = []
            for field in ("bad","good"):
                sample = child(work,row[field])
                raw = sample.read_bytes()
                require(raw.strip(), "缺少匯入對照片段")
                files[row[field]] = hash_object(raw.decode("utf-8-sig"))
                pair.append(raw.decode("utf-8-sig"))
            if evaluate:
                import static_checks
                other = [r for r in bindings(work,plan)["rules"] if r["id"]!=key
                         and r["language"]==rule["language"] and r["repo"]==repo
                         and (any(matches(p,r["paths"]) for p in scope) or any(matches(p,scope) for p in r["paths"]))]
                static_checks.control(work.parents[2], rule, pair, other)
        owner, = [r["path"] for r in plan["repos"] if r["id"] == repo]
        entry.update(id=key, kind=kind, repo=owner, paths=scope, work=work.name, source=source,
                     proof=hash_object([status["review_subject"],row,files]),version=1,active=True)
        validate(work.parents[2], [entry])
        entries[key] = dict(entry=entry, replaces=row.get("replaces"))
    pending = [s for s, required in needed.items() if required and s not in handled]
    return dict(sources=needed, missing=pending, entries=entries, files=files,
                digest=file_hash(path) if path.is_file() else None)


def project(work, args, read_status):
    from delivery import journal
    plan = read_json(child(work,"plan.json"))
    ledger = read_json(child(work,"verification/ledger.json"))
    root = work.parents[2]
    frozen = base(work, plan)
    publish, retire = getattr(args,"publish",None), getattr(args,"retire",None)
    apply, quote = getattr(args,"apply",None), getattr(args,"quote",None)
    reason = getattr(args,"reason",None)
    require((apply is None and quote is None) or (text(apply) and text(quote)), "套用時須提供預覽摘要及同意原話")
    require(not (publish and retire) and bool(apply) == bool(quote) and (not reason or retire),
            "發布或退役請指定單一操作，套用時附本次同意原話")
    if apply:
        require((publish or retire) and quote == CONSENT, "需另行取得明確指示「同意更新專案回歸規則」")
    def preview():
        current = catalog(root)
        info = bindings(work, plan)
        active = [e for e in current["entries"] if e["active"]] if not frozen["sample"] else []
        info.update(work=work.name, state="READY", changes=[], proposal=None,active=active,
                    catalog_changed=hash_object(current)!=frozen["catalog"])
        if apply and any(p["proposal"] == apply and p["work"] == work.name
                         and p["change"]["id"] == (publish or retire) and p["change"]["active"] == bool(publish)
                         and p.get("reason") == reason for p in current["publications"]):
            info.update(state="UNCHANGED",proposal=apply)
            return info, current
        if not retire:
            status = read_status()
            events = journal(work)
            info["sources"] = sources(events, work, ledger, status.get("revision",""))
            if status["state"] in ("ACCEPTED","COMPLETE"):
                actions = prevention(work, events, status, plan, ledger)
                info["prevention"] = actions
                info["can_publish"] = status["state"]=="COMPLETE" and not frozen["sample"]
                info["gaps"].extend(actions["missing"])
            if not publish:
                return info, current
            require(status["state"] == "COMPLETE" and not info["gaps"], "完成回顧與同版驗收後才能發布")
        require(not frozen["sample"] and not read_json(child(work,"verification/language-base.json")).get("sample"),
                "練習工作不可發布或退役")
        key = identifier(publish or retire)
        old = {r["id"]:r for r in current["entries"]}.get(key)
        if retire:
            require(text(reason) and old and old["active"], "退役須指定啟用中的規則與原因")
            new = dict(old,active=False,version=old["version"]+1)
        else:
            item = actions["entries"].get(key)
            require(item, "沒有對應的自動處置")
            require(item["replaces"] == (dict(version=old["version"],digest=hash_object(old)) if old else None),
                    "取代規則須指定目前版本與摘要")
            new = dict(item["entry"],version=old["version"]+1 if old else 1,
                       proof=hash_object([last(events,"retrospective")["digest"],item["entry"]["proof"]]))
        info.update(state="PREVIEW",changes=[dict(before=old, after=new)],
                    proposal=hash_object([current,work.name,new,reason]))
        return info, current

    info, _ = preview()
    if not apply or info["state"] == "UNCHANGED":
        return info
    require(info["proposal"] == apply, "提案已失效，請重新預覽")
    dest = child(root, CATALOG)
    lock = dest.with_suffix(".lock")
    lock.touch(exist_ok=False)
    try:
        info, data = preview()
        if info["state"] == "UNCHANGED":
            return info
        require(info["proposal"] == apply, "鎖內提案已失效")
        change = info["changes"][0]["after"]
        data["entries"] = [e for e in data["entries"] if e["id"] != change["id"]] + [change]
        data["publications"].append(dict(work=work.name, quote=quote, proposal=apply, change=change,
                                         time=datetime.now(timezone.utc).isoformat(), reason=reason))
        write(dest,encode(data))
        return dict(info,state="UPDATED",catalog_changed=True)
    finally:
        lock.unlink(missing_ok=True)
