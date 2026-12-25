"""Install one portable skill. No dependencies, global edits or network access."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

SOURCE = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE / "scripts"))
import layout

MARK = ".harness-install.json"


def manifest(folder):
    hashes = {}
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if "__pycache__" in rel.parts or path.suffix == ".pyc" or rel.as_posix() == MARK:
            continue
        if path.resolve() != path:
            raise ValueError(f"套件含連結 {rel}")
        if path.is_file():
            hashes[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def install(target, check=False):
    root = target.resolve(strict=True)
    dest = root / ".agents" / "skills" / "harness"
    if not root.is_dir() or dest.resolve() != dest or dest == SOURCE or dest.is_relative_to(SOURCE):
        raise ValueError("請選取有效專案根目錄，目的地不可為連結或來源本身")
    stamp = manifest(SOURCE)
    if not {"SKILL.md", "scripts/workflow.py", "scripts/verify.py.lock", "agents/openai.yaml"} <= stamp.keys():
        raise ValueError("套件不完整")
    action = "install"
    if dest.exists():
        old = manifest(dest)
        if old == stamp:
            action = "current"
        elif (dest / MARK).is_file() and json.loads((dest / MARK).read_text("utf-8")) == old:
            action = "update"
        else:
            raise ValueError("目標已有自訂或修改過的 harness，已保留。請先另存及合併差異。")
    result = dict(action=action, destination=str(dest), check_only=check,
                  legacy=(dest.parent / "verify-requirements").is_dir()
                  or (Path.home() / ".codex/skills/verify-requirements").is_dir())
    if check or action == "current":
        return result
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".harness-stage-") as temp:
        staging = Path(temp) / "harness"
        for name in stamp:
            out = staging / name
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, out)
        if manifest(staging) != stamp:
            raise ValueError("複製後驗證失敗")
        (staging / MARK).write_text(json.dumps(stamp), encoding="utf-8")
        backup = None
        if action == "update":
            if manifest(dest) != old:
                raise ValueError("安裝期間目的地有異動")
            backup = root / layout.BACKUPS / uuid.uuid4().hex
            if backup.resolve() != backup:
                raise ValueError("備份位置指向其他目錄")
            layout.ensure_project(root)
            backup.parent.mkdir(parents=True, exist_ok=True)
            dest.rename(backup)
            result["backup"] = str(backup)
        try:
            staging.rename(dest)
        except OSError:
            if backup:
                backup.rename(dest)
            raise
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(install(args.target, args.check), ensure_ascii=False))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
