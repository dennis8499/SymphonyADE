"""Compare declarations without importing application code. Only test/observe retain receipts."""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess

import bootstrap
from changes import original
from delivery import archived
from development import items
from reconcile import require, text
from report import digest, file_hash
from workspace import child, hash_object, matches, fields

VERBS = {"get", "put", "post", "patch", "delete"}
JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
LEVELS = {"PASS":0, "FAIL":1, "UNVERIFIED":2, "NEEDS_REVIEW":2}


def python_nodes(source):
    root = ast.parse(source)
    for node in ast.walk(root):
        def item(role, name):
            return role, name, node.lineno, node.col_offset + 1
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield item("symbol", node.name)
            if isinstance(node, ast.ClassDef) and node.name.endswith(("DTO","Dto")):
                yield item("dto", node.name)
            for d in node.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in VERBS:
                    path = d.args[0] if d.args else next((k.value for k in d.keywords if k.arg == "path"), None)
                    if (isinstance(d.func.value, ast.Name) and d.func.value.id in ("app","router")
                            and isinstance(path, ast.Constant) and isinstance(path.value,str)
                            and path.value.startswith("/")):
                        yield "api", d.func.attr.upper()+" "+path.value, d.lineno, d.col_offset+1
                    else:
                        yield "dynamic", d.func.attr, d.lineno, d.col_offset+1
        elif isinstance(node, ast.Import):
            for name in node.names:
                yield item("import",name.name)
        elif isinstance(node,ast.ImportFrom):
            if node.level:
                yield item("relative", node.module or "")
            else:
                for name in node.names:
                    yield item("import",node.module+"."+name.name)
        elif isinstance(node,ast.Call):
            fn = node.func
            if ((isinstance(fn,ast.Name) and fn.id in ("__import__","import_module")) or
                    (isinstance(fn,ast.Attribute) and fn.attr == "import_module")):
                yield item("dynamic","import")
        elif isinstance(node,ast.Name) and isinstance(node.ctx,ast.Store):
            yield item("symbol",node.id)


class Forms(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        line,col = self.getpos()
        for key in ("name","id"):
            if data.get(key):
                self.nodes.append(("symbol",data[key],line,col+1))
        if tag == "form" and (data.get("action") or "").startswith("/"):
            self.nodes.append(("api",(data.get("method") or "get").upper()+" "+data["action"],line,col+1))


def legacy(ext, source):
    if ext in (".html",".htm"):
        parser = Forms()
        parser.feed(source)
        parser.close()
        yield from parser.nodes
        return
    # Tokenize strings before discarding comments, and only inspect a route's first argument.
    comment = r"--[^\n]*" if ext == ".sql" else r"//[^\n]*"
    pattern = r"""(?P<literal>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)|""" + comment + r"|/\*.*?\*/"
    literals = {}
    def mask(m):
        if m["literal"]:
            literals[m.start()] = m[0]
        return "".join("\n" if c == "\n" else " " for c in m[0])
    code = re.sub(pattern, mask, source, flags=re.S)
    def point(m):
        return code.count("\n",0,m.start())+1, m.start()-code.rfind("\n",0,m.start())
    if ext == ".sql":
        for m in re.finditer(r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)",code,re.I):
            yield "table",m[1],*point(m)
    elif ext in JS:
        for m in re.finditer(r"\b(?:class|interface|type)\s+(\w+(?:Dto|DTO))\b",code):
            yield "dto",m[1],*point(m)
        for m in re.finditer(r"\b(?:app|router)\.(get|post|patch|put|delete)\s*\(",code,re.I):
            pos = m.end()
            while pos < len(code) and code[pos].isspace() and pos not in literals:
                pos += 1
            value = literals.get(pos,"")
            if (value[1:].startswith("/") and "$" not in value and "\\" not in value
                    and code[pos+len(value):].lstrip().startswith((",",")"))):
                yield "api",m[1].upper()+" "+value[1:-1],*point(m)
            else:
                yield "dynamic",m[1],*point(m)
    for m in re.finditer(r"\b\w+\b",code):
        yield "symbol",m[0],*point(m)


def parse(project, ext, texts):
    if ext == ".cs":
        python = bootstrap.existing_python(project, bootstrap.CS_LOCK)
        require(python, "請執行 bootstrap.py --setup-csharp")
        proc = subprocess.run([python,*bootstrap.PY_FLAGS,Path(__file__).with_name("csharp.py")],
                              input=json.dumps(texts).encode(),capture_output=True,timeout=30)
        require(proc.returncode == 0, "C# 無法解析，請檢查語法與解析器")
        results = json.loads(proc.stdout)
        require(isinstance(results,list) and len(results)==len(texts), "C# 解析結果不完整")
        for rows in results:
            require(isinstance(rows,list), "C# 節點格式無效")
            for role,value,line,col in rows:
                require(role in ("api","dynamic","dto","import","symbol") and text(value)
                        and type(line) is int and line > 0 and type(col) is int and col > 0, "C# 節點錯誤")
        return results
    return [list(python_nodes(t) if ext == ".py" else legacy(ext,t)) for t in texts]


def forbidden(value, rule):
    return value == rule["forbid"] or value.startswith(rule["forbid"]+".")


def control(project, rule, pair, other=()):
    bad, good = parse(project, ".py" if rule["language"] == "python" else ".cs", pair)
    for nodes, count in ((bad,1),(good,0)):
        require(not any(k in ("relative","dynamic","api","dto") for k,*_ in nodes)
                and not any(k=="import" and forbidden(v,r) for k,v,*_ in nodes for r in other)
                and sum(k=="import" and forbidden(v,rule) for k,v,*_ in nodes)==count,
                "違規與正常匯入對照不符")


def scan(work, plan, ledger, roots, hunks, records, subject, rules, task=None):
    require(not task or any(t["id"]==task for t in plan["tasks"]), "未知任務")
    designs, allowed = defaultdict(set), defaultdict(set)
    names = {r["id"]:(r["role"],r["name"]) for r in ledger["language"]["items"] if "role" in r}
    for _,d in items(ledger):
        if d["mode"] != "na" and d.get("technical"):
            key = d["repo"], d["path"]
            designs[key].add(d["symbol"])
            allowed[key].update(names[k] for k in d["technical"])
    tests = {(c["repo"],a.get("path")) for c in plan["checks"] for a in c["assertions"]}
    touched = {(h["repo"],h["path"]):h for h in hunks.values() if not task or task in h["tasks"]}
    problems, limits, locations = [], [], {}
    for (repo,path), h in sorted(touched.items()):
        ext = Path(path).suffix.lower()
        key = repo,path
        def issue(level, rule, reason, line=1, column=1):
            value = dict(repo=repo,path=path,line=line,column=column,rule=rule,level=level,
                         tasks=h["tasks"],reason=reason)
            value["id"] = "STATIC-"+hash_object([subject,value])[:20]
            problems.append(value)
        if ext not in JS | {".py",".cs",".html",".htm",".sql"}:
            limits.append(f"{repo}/{path}")
            continue
        try:
            require(not h["binary"], "需要 UTF-8 文字")
            old = original(work,roots[repo],path,h["before"],records[repo][path]) if h["before"] else b""
            new = child(roots[repo],path).read_bytes() if h["after"] else b""
            require(not h["after"] or digest(new)==h["after"],"讀取時檔案變動")
            before,after = parse(work.parents[2],ext,[b.decode("utf-8-sig") for b in (old,new)])
        except (OSError, SyntaxError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError,
                bootstrap.SetupError, RecursionError) as exc:
            detail = str(exc) if isinstance(exc,ValueError) and not isinstance(exc,UnicodeError) else type(exc).__name__
            issue("UNVERIFIED","PARSE",f"{detail}，請確認語法、編碼及解析環境",getattr(exc,"lineno",1) or 1)
            continue
        for _, design in items(ledger):
            if (design.get("repo"), design.get("path")) == key:
                locations[design["id"]] = sorted({line for k,v,line,_ in after
                                                  if k == "symbol" and v == design["symbol"]})
        present = {v for k,v,*_ in after if k == "symbol"}
        for name in sorted(designs[key] - present):
            issue("FAIL","SYMBOL",f"缺少核定符號 {name}，請恢復或重新送審")
        prior = Counter((k,v) for k,v,*_ in before)
        language = {".py":"python",".cs":"csharp"}.get(ext)
        applicable = [r for r in rules if r["repo"]==repo and r["language"]==language and matches(path,r["paths"])]
        for role,value,line,col in after:
            if prior[role,value]:
                prior[role,value] -= 1
                continue
            if role == "import":
                for rule in applicable:
                    if forbidden(value,rule):
                        issue("FAIL",rule["id"],f"禁止直接匯入 {value}，請改用核准介面",line,col)
            elif (role == "relative" and applicable) or role == "dynamic":
                issue("NEEDS_REVIEW","DYNAMIC",f"{value} 需核對實際值與本版測試證據",line,col)
                problems[-1]["declaration"] = value
                if role=="relative" or value=="import":
                    problems[-1]["restrictions"] = [dict(id=r["id"],forbid=r["forbid"]) for r in applicable]
            elif role in ("api","table","dto") and (key not in tests or designs[key]):
                if (role,value) not in allowed[key] or sum(k==role and v==value for k,v,*_ in after)>1:
                    issue("FAIL","TECH",f"未核定或重複的 {role} {value}，請移除或補登詞彙後重新送審",line,col)
    problems.sort(key=lambda d:tuple(d[k] for k in ("repo","path","line","column","rule")))
    levels = {p["level"] for p in problems}
    state = next((k for k in ("UNVERIFIED","FAIL","NEEDS_REVIEW") if k in levels),"PASS")
    return dict(work=work.name,subject=subject,state=state,task=task,diagnostics=problems,
                locations=locations,limits=limits,scope=len(touched),parser=file_hash(bootstrap.CS_LOCK),
                rules=hash_object(rules),guard_base=plan["guard_base"])


def validate_review(work, report, note, proofs, plan, ledger):
    pending = {r["id"]:r for r in report["diagnostics"] if r["level"]=="NEEDS_REVIEW"}
    reviewed = note.get("static_review",{})
    require(reviewed.keys()==pending.keys(),"靜態待查須逐項核對")
    for key,row in reviewed.items():
        fields(row,"judgment","value","test","case","quote","basis")
        proof = archived(work,proofs[row["test"]])
        checks = next(c for c in plan["checks"] if c["id"]==row["test"])
        observation = proof.get("case_results",{}).get(row["case"]) or [
            r for r in proof.get("observations",[]) if r["case"]==row["case"]]
        require(observation and proof["subject"]==report["subject"]
                and checks["repo"]==pending[key]["repo"] and row["case"] in checks["cases"]
                and proof["result"]=="PASS" and len(row["quote"])>=4
                and row["quote"] in encode_proof(observation), f"{key} 缺少同版實證引文")
        if "restrictions" in pending[key]:
            restrictions = pending[key]["restrictions"]
            require(re.fullmatch(r"[^\W\d]\w*(?:\.[^\W\d]\w*)*",row["value"])
                    and not any(forbidden(row["value"],r) for r in restrictions)
                    and row["basis"] in ({r["id"] for r in restrictions} or {"import"}),f"{key} 匯入限制不符")
            continue
        match = [r for r in ledger["language"]["items"] if r["id"]==row["basis"] and
                 r["id"].startswith("TECH-") and r["name"]==row["value"] and
                 (pending[key]["declaration"]=="conditional" or r["role"]=="api")]
        verb = pending[key]["declaration"].removeprefix("Map").lower()
        if verb in VERBS:
            require(row["value"].startswith(verb.upper()+" "),f"{key} 路由動詞不符")
        require(match and any(d.get("repo")==pending[key]["repo"] and d.get("path")==pending[key]["path"]
                and row["basis"] in d.get("technical",[]) for _,d in items(ledger)),f"{key} 實值未核定")


def encode_proof(proof):
    return json.dumps(proof,indent=2,ensure_ascii=False)
