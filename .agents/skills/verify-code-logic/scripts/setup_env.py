"""Prepare only this skill's pinned interpreter. scan/status never call prepare()."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HOME = Path.home().resolve() / ".verify-code-logic"
LOCK = Path(__file__).resolve().with_name("requirements.lock")
FLAGS = ["-I", "-B", "-X", "utf8"]
PROBE = """
import json,sys
from importlib.metadata import distributions
import z3, hypothesis, crosshair
assert z3.Solver().check() == z3.sat
print(json.dumps([sys.prefix, {v.name.lower().replace('_','-'):v.version for v in distributions()}]))
"""


def prepare():
    if not (3, 11) <= sys.version_info[:2] < (3, 15):
        raise ValueError("請用 Python 3.11 至 3.14 啟動")
    key = str(Path(sys.executable).resolve()) + sys.version
    fingerprint = hashlib.sha256(key.encode() + LOCK.read_bytes()).hexdigest()
    folder = HOME / "venvs" / fingerprint[:20]
    if folder.resolve() != folder:
        raise ValueError("專用 Python 環境不可經由目錄連結")
    marker = folder / ".verify-code-logic"
    binary = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "PIP_", "UV_"))
           and k != "VIRTUAL_ENV"}
    env["PIP_CONFIG_FILE"] = os.devnull
    if os.environ.get("UV_OFFLINE") == "1":
        env.update(UV_OFFLINE="1", PIP_NO_INDEX="1")

    def call(cmd, timeout=180):
        proc = subprocess.run(cmd, cwd=folder, env=env, capture_output=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
        if proc.returncode:
            raise RuntimeError(proc.stderr[-1200:] or "無法建立驗證環境")
        return proc.stdout

    if not folder.exists():
        folder.mkdir(mode=0o700, parents=True)
        marker.write_text(fingerprint, encoding="ascii")
    if not marker.is_file() or marker.read_text("ascii") != fingerprint:
        raise ValueError(f"請先檢查既有目錄 {folder}")
    if not binary.is_file():
        call([sys.executable, *FLAGS, "-m", "venv", str(folder)])

    def ready():
        prefix, versions = json.loads(call([binary, *FLAGS, "-c", PROBE], 30))
        if Path(prefix).resolve() != folder:
            raise ValueError("Python 環境不符")
        for requirement in LOCK.read_text("utf-8").splitlines():
            if "==" in requirement:
                name, version = requirement.split()[0].split("==")
                if versions.get(name) != version:
                    raise RuntimeError(f"{name} 版本不符")

    try:
        ready()
    except RuntimeError:
        uv = shutil.which("uv", path=env.get("PATH"))
        install = ([uv, "pip", "install", "--no-config", "--python", binary] if uv else
                   [binary, *FLAGS, "-m", "pip", "install", "--disable-pip-version-check", "--no-input"])
        call([*install, "--require-hashes", "-r", LOCK])
        ready()
    return str(binary)


if __name__ == "__main__":
    try:
        print(prepare())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
