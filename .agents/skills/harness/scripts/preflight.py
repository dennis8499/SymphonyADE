"""Read-only setup and task diagnostics. Never invoke an argv taken from a plan."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from bootstrap import SetupError, existing_python
from reconcile import require
from workspace import child, matches, reserved, rows, validate_command, validate_dependencies


def _cache():
    if os.environ.get("UV_CACHE_DIR"):
        return Path(os.environ["UV_CACHE_DIR"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "uv/cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "uv"


def _writable(path):
    # A non-mutating estimate. The real write is performed only by bootstrap.
    while not path.exists() and path != path.parent:
        path = path.parent
    return path.is_dir() and os.access(path, os.W_OK)


def _dotnet(root):
    binary = shutil.which("dotnet")
    if not binary:
        return "找不到 dotnet SDK"
    exe = Path(binary).resolve()
    if exe.is_relative_to(root) or (os.name == "nt" and exe.suffix.lower() != ".exe"):
        return "未執行工作區或非系統的 dotnet，請核對 PATH"
    try:
        result = subprocess.run([str(exe), "--list-sdks"], cwd=exe.parent, timeout=5,
                                stdin=subprocess.DEVNULL, capture_output=True,
                                env=dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1",
                                         DOTNET_NOLOGO="1"))
    except (OSError, subprocess.TimeoutExpired):
        return "無法列舉 dotnet SDK，請核對 PATH 或執行權限"
    if result.returncode or not re.search(rb"(?m)^\d+\.\d+\.", result.stdout):
        return "找不到已安裝的 dotnet SDK"
    return None


def _docker():
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
        return "UNKNOWN", "使用自訂 Docker 端點，請另確認可用性"
    if os.name == "nt":
        available = any(Path(r"\\.\pipe" + "\\" + name).exists()
                        for name in ("docker_engine", "dockerDesktopLinuxEngine"))
    else:
        available = Path("/var/run/docker.sock").is_socket()
    if available:
        return "OK", "找到本機 Docker 端點，未啟動容器"
    return "BLOCKED", "找不到本機 Docker named pipe 或 socket，請核對服務與 Testcontainers 環境"


def task_scope(root, plan, key, paths):
    task = rows(plan, "tasks").get(key)
    require(task, f"未知任務 {key}")
    repo = rows(plan, "repos")[task["repo"]]
    require(repo["mode"] == "change", "只能檢查可修改的 Repo")
    base = child(root, repo["path"], dot=True)
    outside = []
    for name in paths:
        child(base, name)
        if reserved(name) or matches(name, repo.get("artifact_dirs", [])) or not matches(name, task["paths"]):
            outside.append(name)
    return dict(task=key, repo=task["repo"], allowed=task["paths"], outside=outside, ac=task["ac"])


def _uses_containers(root, repo, argv):
    for arg in argv:
        if arg.lower().endswith(".csproj"):
            try:
                path = child(child(root, repo["path"], dot=True), arg.replace("\\", "/").removeprefix("./"))
                if path.is_file() and path.stat().st_size < 1_000_000:
                    return b"testcontainers" in path.read_bytes().lower()
            except (ValueError, OSError):
                continue
    return False


def inspect(root, plan, ledger):
    probes = []
    blocked = {phase: [] for phase in ("planning", "implementation", "acceptance")}

    def note(phase, key, tool, level, detail):
        probes.append(dict(phase=phase, check=key, tool=tool, level=level, detail=detail))
        if level == "BLOCKED" and key not in blocked[phase]:
            blocked[phase].append(key)

    if (any(p.lower().endswith((".cs",".csproj")) for t in plan.get("tasks",[]) for p in t.get("paths",[]))
            or any(r.get("language")=="csharp" for r in plan.get("import_rules",[]))):
        import bootstrap
        try:
            ready = existing_python(root, bootstrap.CS_LOCK)
            note("implementation","csharp","parser","OK" if ready else "WARNING",
                 "C# 語法環境已準備" if ready else "如需分析 C#，先執行 bootstrap.py --setup-csharp")
        except (SetupError, OSError) as error:
            note("implementation","csharp","parser","WARNING",str(error))
    version = sys.version_info[:2]
    note("planning", "python", "python", "OK" if (3, 11) <= version <= (3, 14) else "BLOCKED",
         f"{sys.executable} ({version[0]}.{version[1]})，支援 Python 3.11 至 3.14")
    try:
        python = existing_python(root)
        note("planning", "venv", "venv", "OK" if python else "WARNING",
             "已找到使用者專用環境與直譯器" if python else "使用者專用環境尚未就緒，由 bootstrap 準備")
    except (SetupError, OSError) as error:
        note("planning", "venv", "venv", "BLOCKED", str(error))
    cache = _cache()
    usable = _writable(cache)
    note("planning", "uv-cache", "uv-cache", "OK" if usable else "WARNING",
         f"{cache} 可寫性初判通過" if usable else "快取可能無法寫入，安裝套件前請設定可寫的 UV_CACHE_DIR")

    local = {r["id"]: r for r in plan.get("repos", [])}
    commands = [("planning", "baseline/" + k, k, r["baseline"]) for k, r in local.items()
                if r.get("baseline", {}).get("kind") == "local"]
    commands += [("implementation", t["id"], t["repo"], t) for t in plan.get("tasks", [])
                 if t.get("requires")]
    commands += [("acceptance", c["id"], c["repo"], c) for c in plan.get("checks", [])]
    manual = {a["id"]: a.get("manual", "") for a in ledger.get("acceptance", [])}
    sdk, docker, advisory = None, None, False
    for phase, key, repo, spec in commands:
        validate_dependencies(spec, key)
        auto = spec.get("kind") in ("local", "auto")
        argv = spec.get("argv", []) if auto else []
        desc = " ".join([*argv, spec.get("method", ""), *(manual.get(a, "") for a in spec.get("ac", []))])
        required = set(spec.get("requires", []))
        if auto:
            try:
                validate_command(spec, key)
                note(phase, key, "report", "OK", spec.get("report", "console"))
            except (ValueError, re.error) as error:
                note("planning", key, "report", "BLOCKED", str(error))
        dotnet = argv and Path(argv[0]).stem.casefold() == "dotnet"
        if dotnet or "dotnet" in required:
            if sdk is None:
                sdk = _dotnet(root) or ""
            note(phase, key, "dotnet", "BLOCKED" if sdk else "OK", sdk or "已列出本機 SDK")
            if dotnet and "test" in argv and spec.get("report") not in ("trx", "json"):
                note(phase, key, "locale", "WARNING",
                     "中英文 dotnet 摘要與計數可能不同，建議改用 TRX 和 {results}")
            if spec.get("report") == "trx" and not any("trx" in arg.lower() for arg in argv):
                note(phase, key, "trx", "WARNING", "請確認測試執行器有輸出 TRX 至 {results}")
            if dotnet and repo in local and _uses_containers(root, local[repo], argv):
                advisory = True
        if argv and argv[0] not in ("{python}", "dotnet") and not dotnet and repo in local:
            base = child(root, local[repo]["path"], dot=True)
            found = ((base / argv[0]).is_file() if "/" in argv[0] or "\\" in argv[0]
                     else bool(shutil.which(argv[0])))
            if not found:
                note(phase, key, "executable", "BLOCKED", "找不到指定的測試程式或直譯器")
        if required.intersection({"docker", "testcontainers"}) or re.search(r"docker|testcontainers", desc, re.I):
            if docker is None:
                docker = _docker()
            note(phase, key, "docker", *docker)
        if "sqlserver" in required or re.search(r"\bSQL(?:\s*Server)?\b|SqlServer", desc, re.I):
            note(phase, key, "sqlserver", "UNKNOWN", "需另驗證 SQL 服務、測試資料及連線，預檢不存取資料庫")
    if advisory and docker is None:
        level, detail = _docker()
        note("acceptance", "Testcontainers", "docker", "OK" if level == "OK" else "WARNING",
             f"測試專案引用 Testcontainers。{detail}。請在相依的整合檢查宣告 requires")
    return dict(probes=probes, blocked=blocked)
