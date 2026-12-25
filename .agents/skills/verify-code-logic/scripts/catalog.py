"""Read a local working tree without importing it. Signals are leads, never verdicts."""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

IGNORE = {".git", ".hg", ".svn", ".venv", "venv", ".hypothesis", "__pycache__", ".pytest_cache",
          ".mypy_cache", ".ruff_cache", "node_modules", "vendor", "bin", "obj", "dist", "build",
          ".verify-code-logic", ".harness", ".agents", ".next", "coverage", ".codex", ".idea"}
CODE = set(".py .cs .ts .tsx .js .jsx .mts .cts .mjs .cjs .java .kt .go .rb .php .rs .fs .vb "
           ".scala .c .cpp .h .swift .dart .vue .svelte .html .cshtml .sql .prisma .proto .graphql".split())
DOC = {".md", ".txt", ".rst", ".adoc"}
CONFIG = set(".csproj .props .targets .sln .slnx .xml .toml .json .yaml .yml .ini .lock .gradle".split())
TEST = re.compile(r"(?:^|/)(?:tests?|specs?|__tests__)(?:/|$)|(?:^|/)test_|(?:[_.-]test|[_.-]spec)s?\.|(?:tests?|specs?)\.(?:cs|java|kt|fs|vb)$", re.I)
ASSERT = re.compile(r"\b(?:assert(?:[A-Z_]\w*)?|Assert|expect|Expect|Should|Verify|require|toThrow|toEqual)\s*[.( ]")
SIGNALS = {
    "數量異動": r"(?i)\b(?:transfer|stock|quantity|balance|amount|credit|debit|inventory)\b|庫存|調撥|金額",
    "重送或狀態": r"(?i)retry|idempoten|duplicate|transition|state|cancel|重送|狀態",
    "資料寫入或回滾": r"(?i)\b(?:transaction|commit|rollback|insert|delete|update|savechanges|publish|notify|write)\b|回滾",
    "欄位限制": r"(?i)maxlength|max_length|stringlength|varchar|nullable|not null|required|必填",
}
MAX_READ = 2 * 1024 * 1024


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def strict(text):
    def unique(items):
        data = {}
        for k, v in items:
            require(k not in data, f"重複 JSON 欄位 {k}")
            data[k] = v
        return data

    value = json.loads(text, object_pairs_hook=unique)
    json.dumps(value, allow_nan=False)
    return value


def read(path):
    return strict(path.read_text("utf-8-sig"))


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", newline="\n",
                                     encoding="utf-8") as f:
        f.write(content if isinstance(content, str) else encode(content))
    os.replace(f.name, path)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signature(data):
    return digest(encode(data).encode())


def local(base, name):
    require(isinstance(name, str) and name and not any(c in name for c in (":", "\\", "\0"))
            and all(p and p not in (".", "..") and p.rstrip(" .") == p
                    and not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", p)
                    for p in name.split("/")), f"相對路徑無效 {name}")
    path = base / name
    require(path.resolve() == path and path.is_relative_to(base), f"不可經過連結 {name}")
    return path


def excluded(parts):
    name = parts[-1].lower()
    return (bool(set(map(str.lower, parts)) & IGNORE) or name.startswith((".env", ".secret"))
            or name.endswith((".min.js", ".g.cs", ".generated.cs", ".pem", ".key", ".pfx"))
            or re.search(r"(?i)(?:secret|credential|password|private[-_]key|^appsettings\.(?!example))", name))


def paths(root):
    if any((p / ".git").exists() for p in (root, *root.parents)):
        listing = subprocess.run(["git", "--no-optional-locks", "-C", str(root), "ls-files", "-z",
                                  "--cached", "--others", "--exclude-standard", "--", "."],
                                 check=True, timeout=60, capture_output=True)
        for name in sorted(set(listing.stdout.decode().split("\0")) - {""}):
            candidate=root/name
            # A nested Git worktree can appear as a single gitlink or a directory.
            if candidate.is_dir() and candidate.resolve()==candidate and (candidate/".git").exists():
                if not excluded(Path(name).parts):
                    for subpath in paths(candidate):
                        yield (Path(name)/subpath).as_posix()
            else:
                yield name
    else:
        def fail(error):
            raise error
        for folder, dirs, files in os.walk(root, onerror=fail):
            here = Path(folder)
            if here!=root and (here/".git").exists():
                dirs.clear()
                for subpath in paths(here):
                    yield (here.relative_to(root)/subpath).as_posix()
                continue
            dirs[:] = sorted(d for d in dirs if d.lower() not in IGNORE and (here/d).resolve() == here/d)
            for name in sorted(files):
                yield (here/name).relative_to(root).as_posix()


def assertion_lines(path, text):
    if path.suffix.lower() == ".py":
        try:
            nodes = ast.walk(ast.parse(text))
            return sorted({n.lineno for n in nodes if isinstance(n, ast.Assert)
                           or isinstance(n, ast.Call) and
                           (getattr(n.func, "attr", "").startswith("assert") or
                            getattr(n.func, "attr", "") == "raises")})
        except (SyntaxError, ValueError):
            pass
    return [n for n, line in enumerate(text.splitlines(), 1)
            if not line.lstrip().startswith(("#", "//", "*", "import ", "using ")) and ASSERT.search(line)]


def inspect_tree(root):
    require(root.is_dir(), "專案目錄不存在")
    files, skipped = {}, {}
    for name in paths(root):
        p = Path(name)
        ext = p.suffix.lower()
        if excluded(p.parts):
            continue
        if ext not in CODE | DOC | CONFIG:
            skipped["其他檔案"] = skipped.get("其他檔案", 0) + 1
            continue
        if (root/p).resolve() != root/p:
            skipped["連結"] = skipped.get("連結", 0) + 1
            continue
        path = local(root, name)
        if not path.is_file():
            continue
        if path.stat().st_size > MAX_READ:
            skipped["超過 2 MiB"] = skipped.get("超過 2 MiB", 0) + 1
            continue
        raw = path.read_bytes()
        try:
            source = raw.decode("utf-8-sig")
        except UnicodeError:
            skipped["非 UTF-8"] = skipped.get("非 UTF-8", 0) + 1
            continue
        role = ("doc" if ext in DOC else "config" if ext in CONFIG else
                "test" if TEST.search(name) else "product")
        info = dict(role=role, sha256=digest(raw), lines=len(source.splitlines()))
        if role == "test":
            info["assertions"] = assertion_lines(p, source)
            info["mock_lines"] = [i for i, line in enumerate(source.splitlines(), 1)
                                  if re.search(r"(?i)\b(mock|patch|mocked|stub|substitute|magicmock)\b", line)]
        if role == "product":
            info["signals"] = {key: source.count("\n", 0, found.start()) + 1 for key, pattern
                               in SIGNALS.items() if (found := re.search(pattern, source))}
        files[name] = info
    return dict(files=files, skipped=skipped, revision=signature(files))


def overview(index):
    files = index["files"]
    return {role: sum(f["role"] == role for f in files.values())
            for role in ("product", "test", "doc", "config")}


def inventory_md(index):
    files = index["files"]
    lines = ["# 現行程式盤點", "", "以下依線索數排列。檔名、關鍵字及斷言位置只供定位，仍須閱讀呼叫端和測試。", ""]
    for role, label in [("product", "產品"), ("test", "測試"), ("doc", "文件"), ("config", "組態與契約")]:
        lines += [f"## {label}（{overview(index)[role]}）", ""]
        for path, info in sorted(files.items(), key=lambda x: (-len(x[1].get("signals", {})), x[0])):
            if info["role"] != role:
                continue
            note = "、".join(f"{k} L{n}" for k, n in info.get("signals", {}).items())
            if role == "test":
                note = "斷言行 " + ", ".join(map(str, info["assertions"][:20])) if info["assertions"] else "待核對斷言"
                if info["mock_lines"]:
                    note += "　模擬行 " + ", ".join(map(str, info["mock_lines"][:20]))
            lines.append(f"- {path}　{note}".rstrip())
        lines.append("")
    return "\n".join(lines) + f"\n略過統計 {index['skipped']}。排除相依套件、工具、產物及常見機敏檔名。\n"
