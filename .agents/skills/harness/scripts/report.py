"""Generate a specification from the ledger without silently replacing manual edits."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from shlex import quote
import tempfile

from layout import project_root

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "development-spec.md"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    return digest(path.read_bytes())


def encode(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def write(path, data):
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(f.name)
    try:
        with f:
            f.write(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def bullets(lines):
    return "\n".join(f"- {line}" for line in lines) or "無"


def cell(value):
    text = str(value).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return text.replace("\\", "\\\\").replace("|", r"\|")


def rerun_command(work, timeout):
    """Resolve installation-dependent paths once, when the report is generated."""
    script = Path(__file__).resolve().with_name("bootstrap.py")
    launcher = "python" if os.name == "nt" else "python3"
    project = project_root(work)
    path = work
    if project is not None:
        path = work.relative_to(project)
        if script.is_relative_to(project):
            script = script.relative_to(project)
    return f"{launcher} -I -B {quote(script.as_posix())} --timeout {timeout} {quote(path.as_posix())}"


def render(ledger, report):
    checks = report["checks"]
    status = report["status"]
    if ledger is None:
        return (f"# 開發規格草稿 · FAILED\n\n對帳未通過，請補齊或修正需求與驗收資料。\n\n"
                f"{checks[0]['detail']}\n\n驗證編號為 `{report['subject']}`。\n\n"
                f"```sh\n{report['rerun_command']}\n```\n").encode()
    mapping, scenarios = [], []
    for ac in ledger["acceptance"]:
        results = [r["engine"] + " " + r["status"] for r in checks
                   if r["id"] == ac["id"] or r.get("ac") == ac["id"]]
        row = [", ".join(ac["req"]), ac["id"], ac.get("role", "manual"), " / ".join(results) or "未執行"]
        mapping.append("| " + " | ".join(map(cell, row)) + " |")
        example_lines = []
        for case in ac.get("examples", []):
            before = f" 原行為 {case['before']!r}，" if "before" in case else ""
            label = f"{case['id']} {case['risk']}　" if ledger.get("version", 1) >= 2 else ""
            example_lines.append(f"{label}`{case['args']!r}` →{before} 預期 `{case['expect']!r}`")
        if "manual" in ac:
            example_lines.append("實證方式　" + ac["manual"])
        scenarios.append(f"### {ac['id']} · {ac.get('check', '實證')}\n\n"
                         f"- 前提　{ac['given']}\n- 操作　{ac['when']}\n- 預期　{ac['then']}\n"
                         f"- 獨立依據　{ac['basis']}\n{bullets(example_lines)}")
    conclusion = {
        "VERIFIED": "本版必要驗收均取得範圍內有效證據。產品實作仍須依本文件驗收。",
        "WAITING_DECISION": "待使用者決定上述問題後，更新受影響的規則與驗收並重跑。",
        "FAILED": "修正對帳差異或反例涉及的規則或模型，保留反例作為回歸算例。",
        "UNVERIFIED": "補齊未驗證項目的證據或排除執行障礙後重跑，暫不定稿。",
    }[status]
    fields = dict(ledger)
    fields.update(
        kind={"feature": "新功能", "refactor": "重構", "bugfix": "Bug 修正"}[ledger["kind"]],
        release="正式版" if status == "VERIFIED" else "草稿",
        time=report["time"], subject=report["subject"], status=status,
        rules=bullets(f"**{r['id']}**　{r['text']}（{r['source']}）" for r in ledger["requirements"]),
        sources=bullets(ledger["sources"]), mapping="\n".join(mapping),
        scenarios="\n\n".join(scenarios), decisions=bullets(f"{d['id']}　{d['text']}　{d.get('case','')}" for d in ledger["decisions"]),
        questions=bullets(q["id"]+"　"+q["prompt"] for q in report.get("questions",[])),
        observations=bullets(f"{r['id']} · {r['engine']} · **{r['status']}**　{r['detail']}"
                             for r in checks),
        command=report["rerun_command"],
        conclusion=conclusion,
    )
    fields["rules"] += "\n\n### 原話與規則\n\n" + bullets(
        f"{r['id']}　{r['source']}「{r['quote']}」→ {r['then']}　{', '.join(r['claims'])}" for r in ledger["rules"])
    language = next((r.get("language") for r in checks if r.get("engine") == "semantics"), None)
    if language:
        from glossary import markdown
        fields["rules"] += "\n\n" + markdown(ledger, language).replace("\n## ", "\n#### ").replace("# ", "### ", 1)
    if ledger.get("claims"):
        fields["rules"] += "\n\n### 可驗證承諾\n\n" + bullets(
            f"**{c['id']}** （{', '.join(c['req'])}）{c['when']} → {c['then']}。禁止 {c['forbidden']}。"
            f"驗法 {c['method']}（{', '.join(c['cases'])}）" for c in ledger["claims"])
    return TEMPLATE.read_text(encoding="utf-8").format_map(fields).encode()
