"""Project paths shared by the installer, workflow and standalone verification commands."""
from __future__ import annotations

import os
from pathlib import Path

HARNESS = ".harness"
SPECS = f"{HARNESS}/specs"
CATALOG = f"{HARNESS}/ubiquitous-language.json"
BACKUPS = f"{HARNESS}/backups"
CACHE = f"{HARNESS}/cache"
LEGACY_SPECS = "docs/specs"
LEGACY_MESSAGE = (f"{LEGACY_SPECS} 的舊工作已保留。請用原版續作，"
                  f"或在 {SPECS} 另建新代號並重新驗證 v6 工作。")
IGNORE = ("/backups/", "/cache/", "/ubiquitous-language.lock", "/guards.lock")


def project_root(work: Path) -> Path | None:
    if work.parent.parts[-2:] == Path(SPECS).parts:
        return work.parents[2]
    return None


def checked_work(path: Path) -> Path:
    """Reject old work and directory links before reading inputs or preparing Python."""
    work = Path(os.path.abspath(path))
    if work.parent.as_posix().casefold().endswith("/" + LEGACY_SPECS):
        raise ValueError(LEGACY_MESSAGE)
    root = project_root(work)
    if root is None:
        raise ValueError(f"請指定 {SPECS}/<工作代號>")
    expected = root.resolve() / SPECS / work.name
    if work.resolve() != expected:
        raise ValueError(f"工作目錄不可經由連結 {work}")
    return expected


def check_legacy(root: Path, name: str) -> None:
    """An unrelated docs folder should never block creation of a new case."""
    ledger = root / LEGACY_SPECS / name / "verification/ledger.json"
    if ledger.resolve() == ledger and ledger.is_file():
        raise ValueError(LEGACY_MESSAGE)


def ensure_project(root: Path) -> None:
    """Add only missing local rules. Never touch the repository's own .gitignore."""
    ignore = root / HARNESS / ".gitignore"
    if ignore.resolve() != ignore or (ignore.exists() and
                                      (not ignore.is_file() or ignore.stat().st_nlink != 1)):
        raise ValueError(f"忽略規則位置無效或指向連結 {ignore}")
    ignore.parent.mkdir(exist_ok=True)
    current = ignore.read_bytes() if ignore.exists() else b""
    rules = current.decode("utf-8-sig").splitlines()
    missing = [line for line in IGNORE if line not in rules]
    if missing:
        with ignore.open("ab") as stream:
            if current and not current.endswith(b"\n"):
                stream.write(b"\n")
            stream.write(("\n".join(missing) + "\n").encode("ascii"))
