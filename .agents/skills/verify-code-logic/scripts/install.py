"""Install the standalone skill in the user's library or one project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

SOURCE = Path(__file__).resolve().parents[1]
MARKER = ".verify-code-logic-install.json"


def manifest(folder):
    files = {}
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if path.resolve() != path:
            raise ValueError(f"套件含連結 {relative}")
        if ("__pycache__" in relative.parts or path.suffix in (".pyc", ".pyo")
                or relative.as_posix() == MARKER):
            continue
        if path.is_file():
            files[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def install(target=None, check=False):
    if target is None:
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").resolve()
        parent = home/"skills"
    else:
        root = target.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("請指定專案根目錄")
        parent = root/".agents"/"skills"
    dest = parent/"verify-code-logic"
    if dest.resolve() != dest or dest.is_relative_to(SOURCE) or SOURCE.is_relative_to(dest):
        raise ValueError("安裝路徑含連結或與來源重疊")
    expected = manifest(SOURCE)
    required = {"SKILL.md", "agents/openai.yaml", "scripts/logic.py", "scripts/requirements.lock",
                "scripts/engines.py", "references/execution.md", "assets/demo/checks/ledger.json",
                "scripts/complete.py","scripts/native/Index.cs","scripts/native/Index.java",
                "scripts/native/index.cjs","references/full.md","assets/full/verify-logic.json"}
    if not required <= expected.keys():
        raise ValueError("套件不完整")
    old = None
    action = "install"
    if dest.exists():
        old = manifest(dest)
        if old == expected:
            action = "current"
        elif (dest/MARKER).is_file() and json.loads((dest/MARKER).read_text("utf-8")) == old:
            action = "update"
        else:
            raise ValueError(f"已保留自訂安裝，請核對 {dest}")
    result = dict(action=action, check=check, destination=str(dest))
    if check or action == "current":
        return result
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".verify-install-") as temp:
        staged = Path(temp)/"skill"
        for name in expected:
            target_file = staged/name
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE/name, target_file)
        if manifest(staged) != expected:
            raise ValueError("複製內容不符")
        (staged/MARKER).write_text(json.dumps(expected), encoding="utf-8")
        if old is not None:
            if manifest(dest) != old:
                raise ValueError("安裝期間目的地已變動")
            backup = parent.parent/"verify-code-logic-backups"/uuid.uuid4().hex
            if backup.resolve() != backup:
                raise ValueError("備份目錄含連結")
            backup.parent.mkdir(parents=True, exist_ok=True)
            dest.rename(backup)
            result["backup"] = str(backup)
        try:
            staged.rename(dest)
        except OSError:
            if old is not None:
                backup.rename(dest)
            raise
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, help="只安裝到指定專案的 .agents/skills")
    parser.add_argument("--check", action="store_true", help="只預覽")
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.target, args.check), ensure_ascii=False))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
