"""Prepare the project's dedicated environment, then run the requirements verifier."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import layout

VERIFY = HERE / "verify.py"
LOCK = HERE / "verify.py.lock"
CS_LOCK = HERE / "csharp.py.lock"
UV_VERSION = "0.13.1"
OWNER = ".harness-environment-v2"
PY_FLAGS = ("-I", "-B", "-X", "utf8")
INSPECT = """
import json, sys
from importlib.metadata import distributions
print(json.dumps({
    'root': sys.prefix,
    'version': list(sys.version_info[:2]),
    'packages': {d.name.lower().replace('_', '-'): d.version for d in distributions() if d.name}
}))
"""


class SetupError(RuntimeError):
    pass


def run(stage, *args, data=None, timeout=180, disable_pip_config=False):
    # A parent shell's install destination must never redirect packages out of this venv.
    env = os.environ.copy()
    for name in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH", "PIP_TARGET", "PIP_PREFIX",
                 "PIP_USER", "PIP_ROOT", "UV_PROJECT_ENVIRONMENT", "UV_TARGET", "UV_PREFIX",
                 "UV_PYTHON", "UV_SYSTEM_PYTHON"):
        env.pop(name, None)
    if disable_pip_config:
        # pip.ini and pip.conf can set an install destination even inside a venv.
        env["PIP_CONFIG_FILE"] = os.devnull
    if env.get("UV_OFFLINE", "").lower() in ("1", "true", "yes"):
        env["PIP_NO_INDEX"] = "1"
    try:
        result = subprocess.run(args, input=data, capture_output=True, env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SetupError(f"{stage}　{error}") from error
    if result.returncode:
        detail = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        raise SetupError(f"{stage}（退出碼 {result.returncode}）\n{detail[-1600:]}")
    return result.stdout


def inspect_env(directory, python):
    info = json.loads(run("檢查 Python", python, *PY_FLAGS, "-c", INSPECT, timeout=30))
    if Path(info["root"]).resolve() != directory or not [3, 11] <= info["version"] <= [3, 14]:
        raise SetupError("虛擬環境位置或 Python 版本不符")
    return info["packages"]


def user_cache_root():
    """Keep executable environments outside repositories, under the user's home."""
    return Path.home().resolve() / ".harness" / "environments"


def trusted_python(project):
    project = project.resolve()
    executable = Path(sys.executable).absolute()
    base = Path(getattr(sys, "_base_executable", None) or sys.executable).resolve()
    if (executable.is_relative_to(project) or executable.resolve().is_relative_to(project)
            or Path(sys.prefix).resolve().is_relative_to(project) or base.is_relative_to(project)):
        raise SetupError("請使用工作區之外的可信 Python 啟動環境準備")
    return sys.executable


def environment_directory(project, lock=None):
    project = project.resolve()
    root = user_cache_root()
    if (root.resolve() != root or root.is_relative_to(project)
            or project.is_relative_to(root)):
        raise SetupError("使用者環境目錄不可位於工作區或其連結中")
    # A changed lock or Python installation gets a separate environment.
    base_python = Path(getattr(sys, "_base_executable", None) or sys.executable).resolve()
    identity = "\0".join((os.path.normcase(str(project)), str(base_python),
                          str(sys.version_info[:2]), hashlib.sha256((lock or LOCK).read_bytes()).hexdigest()))
    return root / hashlib.sha256(identity.encode("utf-8")).hexdigest()


def check_private_directory(path):
    if path.resolve() != path or not path.is_dir():
        raise SetupError(f"環境目錄為連結或無效 {path}")
    if os.name != "nt":
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise SetupError(f"環境目錄須由目前使用者擁有且不可供其他使用者寫入 {path}")


def checked_directory(project, *, create=False, lock=None):
    directory = environment_directory(project, lock)
    root = directory.parent
    if create:
        root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_private_directory(root.parent)
        root.mkdir(mode=0o700, exist_ok=True)
    for path in (root.parent, root, directory):
        if path.exists() or path.is_symlink():
            check_private_directory(path)
    if directory.exists() and not (directory / OWNER).is_file():
        raise SetupError(f"無法確認 {directory} 屬於此技能，已保留原目錄")
    return directory


def existing_python(project, lock=None):
    """Locate a previously prepared environment without creating or executing it."""
    trusted_python(project)
    directory = checked_directory(project, lock=lock)
    if not directory.exists():
        return None
    binary = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not binary.is_file():
        return None
    base_python = Path(getattr(sys, "_base_executable", None) or sys.executable).resolve()
    if not binary.resolve().is_relative_to(directory) and binary.resolve() != base_python:
        raise SetupError(f"直譯器指向環境之外 {binary}")
    return binary


def ensure_venv(project, lock=None):
    project = project.resolve()
    trusted_python(project)
    directory = checked_directory(project, create=True, lock=lock)
    binary = directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if directory.exists():
        try:
            existing_python(project, lock)
            return binary, inspect_env(directory, binary)
        except (SetupError, ValueError) as error:
            # Preserve the previous environment before rebuilding in the private cache.
            backup = directory.with_name(directory.name + f".broken-{time.time_ns()}")
            directory.rename(backup)
            print(f"{error}。原環境保留於 {backup}", file=sys.stderr)
    directory.mkdir(mode=0o700)
    (directory / OWNER).touch(exist_ok=False)
    run("建立虛擬環境，請確認 venv 和 ensurepip 可用", sys.executable, *PY_FLAGS,
        "-m", "venv", directory)
    return binary, inspect_env(directory, binary)


def ensure_uv(python, packages):
    uv = python.with_name("uv.exe" if os.name == "nt" else "uv")

    def local_executable():
        if not uv.resolve().is_relative_to(python.parent.parent.resolve()):
            raise SetupError(f"uv 路徑指向專用環境之外，請檢查 {uv}")
        return uv.is_file()

    expected = [b"uv", UV_VERSION.encode()]
    if local_executable() and packages.get("uv") == UV_VERSION:
        try:
            if run("檢查 uv", uv, "--version", timeout=15).split()[:2] == expected:
                return uv
        except SetupError:
            pass
    if "pip" not in packages:
        run("恢復虛擬環境內的 pip", python, *PY_FLAGS, "-m", "ensurepip", "--upgrade")
    run("安裝虛擬環境內的 uv", python, *PY_FLAGS, "-m", "pip", "install", "--no-input",
        "--disable-pip-version-check", "--no-user", "--force-reinstall", f"uv=={UV_VERSION}",
        disable_pip_config=True)
    if not local_executable():
        raise SetupError(f"安裝後找不到專用環境的 uv　{uv}")
    if run("確認 uv 版本", uv, "--version", timeout=15).split()[:2] != expected:
        raise SetupError("安裝的 uv 版本不符")
    return uv


def prepare(project, *, csharp=False):
    import tomllib

    lock = CS_LOCK if csharp else LOCK
    script = HERE / "csharp.py" if csharp else VERIFY
    with lock.open("rb") as stream:
        locked = tomllib.load(stream)
    expected = {pkg["name"]: pkg["version"] for pkg in locked["package"]}
    python, packages = ensure_venv(project, lock)
    uv = ensure_uv(python, packages)
    options = ("--python", python, "--no-python-downloads", "--no-config")
    requirements = run("核對 verify.py.lock，請確認技能檔案版本一致",
                       uv, "export", "--script", script, "--locked", "--format", "requirements.txt",
                       "--no-annotate", "--no-header", "--offline", "--no-cache", *options)

    def check():
        run("檢查套件相依性", uv, "pip", "check", "--offline", "--no-cache", *options)
        if csharp:
            if json.loads(run("載入 C# 語法解析器", python, *PY_FLAGS, script, data=b'["class C {}"]')) != [[["symbol","C",1,1]]]:
                raise SetupError("C# 解析器輸出錯誤")
            return
        run("載入 Z3、Hypothesis 和 CrossHair", python, *PY_FLAGS, "-c",
            "import z3, hypothesis, crosshair, pypdf; z3.Solver().check()", timeout=45)

    def matches(installed):
        return all(installed.get(name) == version for name, version in expected.items())

    repair = []
    if matches(packages):
        try:
            check()
            return python
        except SetupError:
            # A package can still have intact metadata when its module is broken.
            repair = ["--reinstall"]
    run("依鎖定檔安裝驗證套件", uv, "pip", "install", *options, *repair,
        "--require-hashes", "-r", "-", data=requirements)
    if not matches(inspect_env(python.parent.parent, python)):
        raise SetupError("安裝後的套件版本與鎖定檔不符")
    check()
    return python


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--setup-only", action="store_true", help="Prepare the current project only")
    mode.add_argument("--setup-csharp", action="store_true", help="Prepare optional C# syntax parser")
    mode.add_argument("--status", action="store_true", help="Read previous results without installation")
    parser.add_argument("--timeout", type=int, default=90, help="Wall-clock seconds per engine")
    parser.add_argument("work", nargs="?", type=Path, help=f"{layout.SPECS}/<work-id>")
    args = parser.parse_args(argv)
    if (args.setup_only or args.setup_csharp) == bool(args.work) or args.timeout <= 0:
        parser.error("provide a work directory or --setup-only, with a positive timeout")
    try:
        if not (3, 11) <= sys.version_info[:2] < (3, 15):
            raise SetupError("請使用 Python 3.11 至 3.14 啟動")
        if args.setup_csharp:
            print(f"READY {prepare(Path.cwd(), csharp=True)}")
            return 0
        work = layout.checked_work(args.work) if args.work else None
        if work and (work/"plan.json").exists():
            for path in ("plan.json","verification/ledger.json"):
                if json.loads((work/path).read_text("utf-8-sig")).get("version") != 6:
                    raise SetupError("僅支援 v6，舊工作請使用原版或另建 v6 工作")
            from workspace import require_v6
            require_v6(work)
        if work and (work/"plan.json").is_file() and not args.status:
            import inquiry
            inquiry.require_language(work)
        if args.status:
            return subprocess.call([sys.executable, *PY_FLAGS, VERIFY, "--status", work])
        python = prepare(work.parents[2] if work else Path.cwd())
        if args.setup_only:
            print(f"READY {python}")
            return 0
        return subprocess.call([python, *PY_FLAGS, VERIFY, "--timeout", str(args.timeout), work])
    except (OSError, ValueError, SetupError, KeyError, TypeError, AttributeError) as error:
        print(f"UNVERIFIED {error}\n請參閱 {HERE.parent / 'references' / 'installation.md'}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
