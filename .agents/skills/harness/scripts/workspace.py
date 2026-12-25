"""Validation of plan inputs and local product snapshots. No project code is loaded."""
from __future__ import annotations

import os
import ntpath
from pathlib import Path, PureWindowsPath
import re
import subprocess
import product_results
import layout

from reconcile import read_json, require, text, reconcile, scenarios, mutations
from report import digest, encode, file_hash

SKILL = Path(__file__).resolve().parents[1]
SNAPSHOT_VERSION = 2
SKIP = {".git", ".hg", ".svn", ".venv", ".verify-requirements", "__pycache__",
        ".pytest_cache", ".hypothesis", "node_modules", ".mypy_cache", ".ruff_cache"}


def reserved_component(name):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved()


def identifier(s):
    require(text(s) and re.fullmatch(r"[\w][\w.-]{0,79}", s) and
            not s.endswith(".") and not reserved_component(s), f"無效代號 {s}")
    return s


def child(base, rel, *, dot=False):
    """Paths in the portable plan use /, with a single explicit workspace root."""
    require(text(rel) and "\\" not in rel and ":" not in rel and "\x00" not in rel,
            f"路徑須相對於工作區 {rel}")
    if dot and rel == ".":
        return base
    require(all(part and part.rstrip(" .") == part and part.casefold() != ".git"
                and not reserved_component(part) for part in rel.split("/")),
            f"路徑含不允許的區段 {rel}")
    path = base / rel
    require(path.resolve() == path and path.is_relative_to(base), f"路徑越界或連結 {rel}")
    return path


def reserved(name):
    parts = [part.lower() for part in name.split("/")]
    return (bool(set(parts) & SKIP) or parts[0] == layout.HARNESS
            or "/".join(parts[:2]) == layout.LEGACY_SPECS
            or parts[:3] == [".agents", "skills", "harness"]
            or name.endswith((".pyc", ".pyo")))


def rows(data, key):
    result = {}
    items = data.get(key)
    require(isinstance(items, list) and items, f"{key} 不可空白")
    for item in items:
        require(isinstance(item, dict), f"{key} 必須為物件清單")
        name = identifier(item.get("id"))
        require(name not in result, f"{key} 重複編號 {name}")
        result[name] = item
    return result


def strings(items, label, empty=False):
    require(isinstance(items, list) and (empty or items) and all(map(text, items))
            and len(set(items)) == len(items), f"{label} 須有不重複的文字清單")
    return items


def fields(row, *keys):
    for k in keys:
        require(text(row.get(k)), f"{row.get('id', 'plan')} 缺少 {k}")


def matches(path, patterns):
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in patterns)


def validate_command(check, key):
    validate_dependencies(check, key)
    argv = check.get("argv")
    require(isinstance(argv, list) and argv and all(map(text, argv)), f"{key} 需要 argv")
    product_results.validate_mapping(check, key)
    if check.get("report") not in ("trx", "json"):
        fields(check, "success", "count")
        require(re.compile(check["count"]).groups == 1, f"{key} count 須有一組測試數量")
        require(not re.search(check["success"], ""), f"{key} 須能辨認成功輸出")
    timeout = check.get("timeout", 120)
    require(type(timeout) is int and 1 <= timeout <= 3600, f"{key} 逾時設定錯誤")
    require(type(check.get("minimum", 1)) is int and check.get("minimum", 1) >= 1,
            f"{key} 最少須有一項測試")


def validate_dependencies(item, key):
    names = strings(item.get("requires", []), f"{key} requires", empty=True)
    require(set(names) <= {"dotnet", "docker", "testcontainers", "sqlserver"}, f"{key} 未知的環境相依")


def coverage_ids(plan, ledger, implementation=False):
    ids = [item["id"] for item in ledger["requirements"] + ledger["acceptance"] + plan["tasks"]]
    if implementation or plan["version"] >= 2:
        ids.extend(c["id"] for c in plan["checks"])
    if plan["version"] >= 2:
        ids.extend(row["id"] for row in plan["source_map"])
        ids.extend(case["id"] for ac in ledger["acceptance"] for case in scenarios(ac))
        ids.extend(item["id"] for _, item in mutations(ledger))
    if plan["version"] == 6:
        from development import items
        from architecture import SECTIONS
        ids.extend(SECTIONS)
        ids.extend(i["id"] for _, i in items(ledger))
        ids.extend(c["id"] for c in ledger["claims"])
        ids.extend(i["id"] for i in ledger["language"]["items"])
        for section in ("rules","probes","questions","decisions"):
            ids.extend(item["id"] for item in ledger[section])
        ids.extend(f["id"] for check in plan["checks"] for f in check.get("faults", []))
    require(len(ids) == len(set(ids)), "來源、需求、驗收、情境、錯誤版本、任務、檢查編號須互異")
    return set(ids)


def validate_sources(plan, ledger):
    required = {r["id"] for r in ledger["requirements"]}
    mapped = set()
    offset = 0
    for key, entry in rows(plan, "source_map").items():
        fields(entry, "quote")
        require(plan["request"].startswith(entry["quote"], offset), f"{key} 與原話順序或文字不符")
        offset += len(entry["quote"])
        options = {"req", "excluded", "question", "context"} & entry.keys()
        require(len(options) == 1, f"{key} 原話須連結需求、確認排除、背景理由或待決事項")
        if "req" in entry:
            links = set(strings(entry["req"], key))
            require(links <= required, f"{key} 原話引用未知需求")
            mapped.update(links)
        elif "excluded" in entry:
            require(entry["excluded"] in {d["id"] for d in ledger["decisions"] if d["kind"]=="scope"}, f"{key} 缺少確認排除的決議")
        elif "context" in entry:
            fields(entry, "context")
        else:
            require(entry["question"] in {q["id"] for q in ledger["questions"]}, f"{key} 缺少待決問題")
    require(offset == len(plan["request"]), f"原話有未對照內容，從第 {offset + 1} 字開始")
    for req in ledger["requirements"]:
        require(req["id"] in mapped or req["source"] in [d["id"] for d in ledger["decisions"]] + ledger["sources"],
                f"{req['id']} 缺少原話、決議或現況來源")


def validate_cases(plan, ledger, repos, tasks, checks):
    validate_sources(plan, ledger)
    coverage_ids(plan, ledger, True)
    owner = {c["id"]: ac["id"] for ac in ledger["acceptance"] for c in scenarios(ac)}
    covered = {key: set() for key in repos}
    assigned = {}
    for key, check in checks.items():
        ids = set(strings(check.get("cases"), f"{key} cases"))
        require(ids <= owner.keys() and {owner[i] for i in ids} == set(check["ac"]),
                f"{key} 情境與 AC 不符")
        covered[check["repo"]].update(ids)
        if check["kind"] == "auto":
            for case, names in check["case_tests"].items():
                for name in names:
                    require(assigned.setdefault((check["repo"], name), case) == case,
                            f"{key} 多個情境共用相同測試 {name}")
    for key, repo in repos.items():
        if repo["mode"] == "verify":
            expected = set(strings(repo.get("ac"), f"{key} 消費端 AC"))
            require(expected <= set(owner.values()), f"{key} 消費端引用未知驗收")
        else:
            expected = {a for t in tasks.values() if t["repo"] == key for a in t["ac"]}
        required = {case for c in ledger["claims"] if c["ac"] in expected and
                    (repo["mode"] == "verify" or any(c["id"] in t.get("claims",[]) and t["repo"]==key for t in tasks.values()))
                    for case in c["cases"]}
        require(required <= covered[key], f"{key} 缺少情境檢查 {sorted(required - covered[key])}")


def validate(work, plan, ledger, *, started=False):
    root = work.parents[2]
    require(isinstance(plan, dict) and type(plan.get("version")) is int and plan["version"] == 6,
            "僅支援 v6 計畫，請使用原版本續作或另建 v6 工作")
    fields(plan, "request", "audience", "outcome", "non_goals", "interfaces", "risks", "rollback")
    reconcile(ledger)
    require(plan["version"] == ledger.get("version", 1), "計畫與需求帳版本不同")
    require(text((work / "context.md").read_text("utf-8-sig")), "上下文不可空白")
    for source in ledger["sources"]:
        path = (work / source).resolve()
        require(not Path(source).is_absolute() and path.is_relative_to(root)
                and (started or (path.is_file() and path.stat().st_size)),
                f"缺少本機來源或來源越界 {source}")
    acs = {ac["id"]: ac for ac in ledger["acceptance"]}
    for ac in acs.values():
        if ledger["kind"] != "feature" and "manual" in ac:
            require(ac.get("role"), f"{ac['id']} 需要舊版角色")
        if ac.get("role") in ("preserve", "reproduce"):
            require(ac.get("baseline") in ledger["sources"], f"{ac['id']} 缺少舊版依據 baseline")
        if ac.get("after_implementation") is not None:
            require("manual" in ac and type(ac["after_implementation"]) is bool,
                    f"{ac['id']} 模型不能延期")
    repos = rows(plan, "repos")
    roots = {}
    for key, repo in repos.items():
        path = child(root, repo.get("path"), dot=True)
        require(path.is_dir() and repo.get("mode") in ("change", "verify"), f"{key} 路徑或角色錯誤")
        require(not any(path.is_relative_to(p) or p.is_relative_to(path) for p in roots.values()),
                f"{key} Repo 重疊")
        roots[key] = path
        fields(repo, "impact")
        artifact_dirs(path, repo)
    writable = {k for k, r in repos.items() if r["mode"] == "change"}
    tasks = rows(plan, "tasks")
    covered, changed, done = set(), set(), set()
    for key, task in tasks.items():
        validate_dependencies(task, key)
        ref = task.get("repo")
        require(ref in writable, f"{key} 不可修改只驗證或未知的 Repo")
        fields(task, "action", "deliverable")
        for p in strings(task.get("paths"), key):
            child(roots[ref], p.removesuffix("/"))
            require(not reserved(p), f"{key} 不可修改流程或環境路徑")
            require(not matches(p, repos[ref].get("artifact_dirs", [])), f"{key} 不可修改排除目錄")
        ids = set(strings(task.get("ac"), key))
        require(ids <= acs.keys(), f"{key} 引用未知 AC")
        deps = strings(task.get("depends"), key, empty=True)
        require(set(deps) <= done, f"{key} 依賴缺失、循環或順序錯誤")
        covered.update(ids)
        changed.add(ref)
        done.add(key)
    require(covered == acs.keys() and changed == writable, "驗收或修改庫缺少任務")
    checks = rows(plan, "checks")
    verified, tested = set(), set()
    for key, check in checks.items():
        ref = check.get("repo")
        require(ref in roots, f"{key} 未知 Repo")
        fields(check, "method", "threshold", "evidence")
        ids = set(strings(check.get("ac"), key))
        require(ids <= acs.keys(), f"{key} 引用未知 AC")
        kind = check.get("kind")
        require(kind in ("auto", "human"), f"{key} 無效驗收方式")
        if kind == "human":
            validate_dependencies(check, key)
        if kind == "auto":
            validate_command(check, key)
        verified.update(ids)
        tested.add(ref)
    require(verified == acs.keys() and tested == repos.keys(), "必要驗收或 Repo 缺少產品檢查")
    for t in tasks.values():
        local = {a for c in checks.values() if c["repo"] == t["repo"] for a in c["ac"]}
        require(set(t["ac"]) <= local, f"{t['id']} 所屬庫缺少對應驗收")
    if plan["version"] >= 2:
        validate_cases(plan, ledger, repos, tasks, checks)
    if plan["version"] == 6:
        import development
        import intake
        intake.validate(read_json(child(work, "request.json")), plan, root)
        development.validate_plan(ledger, repos, tasks, checks)
        import claims
        claims.validate_plan(ledger, plan, roots)
    return roots


def artifact_dirs(path, repo):
    dirs = strings(repo.get("artifact_dirs", []), "artifact_dirs", empty=True)
    for directory in dirs:
        require(directory.endswith("/") and not reserved(directory), "產物目錄須為相對路徑並以 / 結尾")
        target = child(path, directory[:-1])
        require(not target.exists() or target.is_dir(), f"產物路徑不是目錄 {directory}")
    return dirs


def git_worktree(path):
    """A configured root may be a directory *inside* a worktree."""
    marker = any((folder / ".git").exists() for folder in (path, *path.parents))
    try:
        probe = subprocess.run(["git", "--no-optional-locks", "-C", str(path),
                                "rev-parse", "--is-inside-work-tree"], capture_output=True,
                               timeout=30, env=dict(os.environ, LC_ALL="C"))
    except FileNotFoundError:
        require(not marker, f"無法檢查 Git 工作樹 {path}，請確認 git 可用")
        return False
    if probe.returncode and not marker and b"not a git repository" in probe.stderr:
        return False
    require(probe.returncode == 0 and probe.stdout.strip() == b"true",
            f"無法確認 Git 工作樹 {path}，請檢查目錄與 Git 權限")
    return True


def sources(path, exclude=()):
    """Include tracked, staged, unstaged and nonignored untracked files."""
    if git_worktree(path):
        require(not exclude, "Git 工作樹請使用 .gitignore，artifact_dirs 僅適用非 Git 目錄")
        proc = subprocess.run(["git", "--no-optional-locks", "-C", str(path), "ls-files",
                               "-z", "--cached", "--others", "--exclude-standard", "--", "."],
                              timeout=60, capture_output=True)
        require(proc.returncode == 0, f"Git 無法列出 {path} 的檔案，已停止建立快照")
        names = {s.decode("utf-8") for s in proc.stdout.split(b"\0") if s}
        for name in sorted(names):
            if reserved(name):
                continue
            file = child(path, name)
            if file.exists():
                require(file.is_file(), f"請分開指定子庫 {name}")
                yield name, file
    else:
        def fail(err):
            raise err
        for folder, dirs, files in os.walk(path, onerror=fail):
            here = Path(folder)
            dirs[:] = [d for d in dirs if not reserved((here/d).relative_to(path).as_posix())
                       and (here/d).relative_to(path).as_posix() + "/" not in exclude]
            for d in dirs:
                child(here, d)
            for f in files:
                name = (here/f).relative_to(path).as_posix()
                if not reserved(name):
                    yield name, child(path, name)


def snapshot(roots, plan=None):
    repos = rows(plan, "repos") if plan else {}
    return {key: {name: file_hash(source) for name, source in
                  sorted(sources(root, artifact_dirs(root, repos.get(key, {}))))}
            for key, root in roots.items()}


def delta(plan, before, after):
    changes = {}
    for key, old in before.items():
        new = after[key]
        paths = sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))
        allowed = [p for t in plan["tasks"] if t["repo"] == key for p in t["paths"]]
        outside = [p for p in paths if not matches(p, allowed)]
        require(not outside, f"{key} 有超出計畫的差異 {outside[:6]}，重新評估上下文")
        changes[key] = paths
    return changes


def hash_object(value):
    return digest(encode(value))


def require_v6(work):
    for path in ("plan.json", "verification/ledger.json"):
        obj = read_json(child(work, path))
        require(type(obj.get("version")) is int and obj["version"] == 6,
                f"{path} 僅支援 v6，請以原版續作或另建工作重新驗收")
    import guards
    guards.base(work, read_json(child(work,"plan.json")))


def load(work, *, started=False):
    plan = read_json(child(work, "plan.json"))
    ledger = read_json(child(work, "verification/ledger.json"))
    roots = validate(work, plan, ledger, started=started)
    return plan, ledger, roots
