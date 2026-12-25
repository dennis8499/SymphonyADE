"""Versioned domain language. Approval is derived from evidence, never a ledger flag."""
from __future__ import annotations

import json
import re

from layout import CATALOG, ensure_project
from reconcile import read_json, require, text
from report import cell, digest, encode, write
from workspace import child, fields, strings

BASE = "verification/language-base.json"
CONSENT = "同意更新專案詞彙表"
ROLES = {"symbol", "field", "table", "api", "dto", "state", "class", "function"}
API = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|OPTIONS|HEAD)\s+(/[^\s，。；、)）]+)", re.I)


def stamp(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())


def concept(item):
    return item.get("term", item["id"])


def semantic(item):
    # New evidence for the same name is local to a work.
    return {k: v for k, v in item.items() if k not in {"source", "quote"}}


def identity(item, terms):
    return stamp([semantic(item), semantic(terms[concept(item)])])


def validate_items(items):
    require(isinstance(items, list), "language.items 須為清單")
    index = {}
    for item in items:
        require(isinstance(item, dict), "詞彙須為物件")
        fields(item, "id", "name", "source")
        key = item["id"]
        require(re.fullmatch(r"(TERM|ALIAS|TECH)-[\w.-]{1,56}", key) and key not in index,
                f"詞彙編號重複或無效 {key}")
        require(item["name"] == item["name"].strip() and "\n" not in item["name"], f"{key} 名稱格式錯誤")
        allowed = {"id", "name", "source", "quote"}
        if key.startswith("TERM-"):
            fields(item, "context", "definition")
            allowed.update(("context", "definition", "english", "distinct"))
            if "english" in item:
                fields(item, "english")
            strings(item.get("distinct", []), key, empty=True)
        else:
            fields(item, "term")
            allowed.add("term")
            if key.startswith("TECH-"):
                fields(item, "owner", "role")
                require(item["role"] in ROLES, f"{key} 未知技術名稱類型")
                allowed.update(("owner", "role"))
        require(not (item.keys() - allowed), f"{key} 未知詞彙欄位 {sorted(item.keys()-allowed)}")
        if item["source"] != "project":
            fields(item, "quote")
        else:
            require("quote" not in item, f"{key} 沿用共用基準時請保留原核定來源")
        index[key] = item
    for key, item in index.items():
        require(concept(item).startswith("TERM-") and concept(item) in index, f"{key} 找不到領域概念")
    return index


def conflicts(index):
    names, gaps = {}, []
    for key, item in index.items():
        term = index[concept(item)]
        context = term["context"].strip().casefold()
        for name in [item["name"], *([item["english"]] if item.get("english") else [])]:
            if "role" in item:
                token = ("technical", item["owner"], item["role"], name)
            else:
                token = ("domain", context, name.casefold())
                if name.casefold() in {s.strip().casefold() for s in term.get("distinct", [])}:
                    gaps.append(f"{key}「{name}」列為不可混用名詞")
            other = names.setdefault(token, key)
            if other != key:
                gaps.append(f"{key} 與 {other} 的「{name}」有衝突，請核對上下文或合併別名")
    return gaps


def catalog(path):
    raw = read_json(path) if path.is_file() else {"version": 6, "entries": []}
    require(isinstance(raw, dict) and raw.get("version") == 6 and isinstance(raw.get("entries"), list),
            "共用詞彙表格式錯誤")
    entries = raw["entries"]
    index = validate_items([e["item"] for e in entries])
    errors = conflicts(index)
    require(not errors, "、".join(errors))
    for e in entries:
        item, proof = e["item"], e["approval"]
        fields(proof, "work", "question", "quote", "revision")
        require(proof["digest"] == identity(item, index) and proof["choice"] == "A" and
                proof["question"].startswith("Q-UL-" + item["id"] + "-"), f"{item['id']} 共用核定紀錄不符")
    return raw


def seed(work):
    base = catalog(child(work.parents[2], CATALOG))
    require("sample" not in base, "合成練習不能作為專案共用詞彙表")
    if base["entries"]:
        require(base.get("publication", {}).get("quote") == CONSENT, "共用詞彙表缺少獨立更新指示")
    return base


def initial(work, base):
    write(work / BASE, encode(base))
    return dict(base=stamp(base), reviewed=False, items=[])


def describe(term):
    value = term["definition"].strip()
    if term.get("english"):
        value = f"英文名「{term['english']}」。" + value
    if term.get("distinct"):
        if not value.endswith(("。", "！", "？", ".", "!", "?")):
            value += "。"
        value += "不可混用「" + "、".join(term["distinct"]) + "」。"
    return value


def question(item, term):
    key = item["id"]
    label = "業務定義"
    if "role" in item:
        label = item["role"] + " · " + item["owner"]
    elif "term" in item:
        label = "別名"
    name = f"{term['context']}／{term['name']}"
    description = name + "　" + describe(term)
    fingerprint = stamp([item, semantic(term)])
    return dict(id=f"Q-UL-{key}-{fingerprint[:8]}", kind="language", target=key, fingerprint=fingerprint,
                prompt=f"{key}　{label}「{item['name']}」是否核定為「{name}」的用語？",
                source=item["source"] + "　" + item.get("quote", ""), scenario=description,
                observed="候選定義，尚未核定。", impact="核定後供本次需求、設計、實作及驗收使用。",
                options={"A": "核定此項", "B": "退回修正或分開定義"}, recommend="A",
                reason="請對照來源與上下文判斷，語意不符時選 B 並說明差異。")


def source_gaps(work, plan, ledger, items):
    sources = {s["id"]: s["quote"] for s in plan.get("source_map", [])}
    sources["request.json"] = plan["request"]
    for group in ledger.get("development", {}).values():
        for design in group:
            sources[design["id"]] = encode(design).decode()
    gaps = []
    for item in items:
        src = item["source"]
        if src == "project":
            continue
        if src not in sources and src in ledger["sources"]:
            path = (work / src).resolve()
            if path.is_relative_to(work.parents[2]) and path.is_file():
                sources[src] = path.read_text("utf-8-sig")
        if item["quote"] not in sources.get(src, ""):
            gaps.append(f"{item['id']} 來源或引文不符 {src}")
    return gaps


def used_terms(ledger, reqs):
    return sorted({t for r in ledger["requirements"] if r["id"] in reqs for t in r.get("terms", [])})


def binding_gaps(ledger, index):
    """Check declared contract names independently of the chosen approval disposition."""
    gaps = []
    terms = {k for k in index if k.startswith("TERM-")}
    requirements = {r["id"] for r in ledger["requirements"]}
    if requirements:
        unused = terms - set(used_terms(ledger, requirements))
        if unused:
            gaps.append("尚未連結需求的詞彙 " + ", ".join(sorted(unused)))
    for r in ledger["requirements"]:
        links = strings(r.get("terms", []), r["id"], empty=True)
        if (not links and not ledger["language"].get("none")) or not set(links) <= terms:
            gaps.append(f"{r['id']} 須連結已盤點的 TERM")
    mappings = {}
    # Reconciliation reports dangling REQ links at specification time. Don't
    # turn that independent error into a request to approve the same name again.
    valid_acs = {ac["id"] for ac in ledger["acceptance"] if set(ac["req"]) <= requirements}
    for ac in ledger["acceptance"]:
        related = used_terms(ledger, ac["req"]) if ac["id"] in valid_acs else terms
        for rule in ac.get("contracts", []):
            term = rule.get("term")
            if term not in related or index.get(term, {}).get("name") != rule["name"]:
                gaps.append(f"{ac['id']} 欄位「{rule['name']}」未對應標準業務名稱")
            for design, name in rule["targets"].items():
                mappings.setdefault((design, name), set()).add(term)
    field_layers = {}
    for layer, group in ledger.get("development", {}).items():
        for d in group:
            if d["mode"] == "na":
                continue
            key = d["id"]
            refs = strings(d.get("technical", []), key, empty=True)
            tech = {}
            related = {t for ac in ledger["acceptance"] if ac["id"] in d.get("ac", [])
                       for t in used_terms(ledger, ac["req"])}
            for ref in refs:
                t = index.get(ref, {})
                if "role" not in t:
                    gaps.append(f"{key} 缺少技術名稱 {ref}")
                    continue
                if set(d.get("ac", [])) <= valid_acs and t["term"] not in related:
                    gaps.append(f"{key} 技術名稱 {ref} 未連結對應驗收的業務詞彙")
                if t["role"] == "field" and any(f["name"] == t["name"] for f in d["fields"]):
                    previous = field_layers.setdefault(ref, layer)
                    if previous != layer:
                        gaps.append(f"{key} 與 {previous} 共用欄位 {ref}，請按各層擁有者分開核定")
                tech.setdefault((t["role"], t["name"]), set()).add(t["term"])

            def check(role, name, expected=None):
                linked = tech.get((role, name), set())
                if not linked or expected and linked != expected:
                    gaps.append(f"{key} 未核對 {role}「{name}」或業務定義不一致")

            for f in d["fields"]:
                expected = mappings.get((key, f["name"]))
                check("field", f["name"], expected)
                for value in f.get("enum", []):
                    check("state", str(value))
            if (not index and ledger["language"].get("none") and layer != "database" and
                    not d["fields"] and not d.get("names") and not API.search(d.get("endpoint","") + " " + d.get("api",""))):
                continue
            symbol = d["symbol"]
            if not any((role, symbol) in tech for role in ("field", "symbol", "class", "function", "dto", "table")):
                gaps.append(f"{key} 缺少技術符號「{symbol}」")
            if layer == "database":
                check("table", d["name"])
            for method, route in API.findall(d.get("api", "") + " " + d.get("endpoint", "")):
                check("api", method.upper() + " " + route)
            names = d.get("names", {})
            require(isinstance(names, dict) and names.keys() <= ROLES, f"{key} names 技術類型不符")
            for role, declared in names.items():
                for name in strings(declared, f"{key}.{role}"):
                    check(role, name)
    return gaps


def inspect(work, plan, ledger, history):
    lang = ledger.get("language")
    require(isinstance(lang, dict) and type(lang.get("reviewed")) is bool, "缺少 v6 詞彙盤點 language")
    require(set(lang) <= {"base","reviewed","items","none"}, "未知的 language 欄位")
    index = validate_items(lang.get("items"))
    path = child(work, BASE)
    require(path.is_file(), "缺少工作詞彙基準")
    base = catalog(path)
    require(stamp(base) == lang["base"], "工作詞彙基準已變動，請還原本版快照")
    if base["entries"] and not base.get("sample"):
        require(base.get("publication", {}).get("quote") == CONSENT, "共用基準缺少更新紀錄")
    saved = {e["item"]["id"]: e for e in base["entries"]}
    answered = {a["id"]: (a, h["revision"]) for h in history for a in h["answers"]}
    gaps = conflicts(index) + source_gaps(work, plan, ledger, index.values())
    if lang["reviewed"]:
        if not index and not text(lang.get("none")):
            gaps.append("未列出領域詞彙，請提供不適用理由")
        if index and "none" in lang:
            gaps.append("已有領域詞彙，不能同時宣告不適用")
        gaps += binding_gaps(ledger, index)
    questions, rows = [], []
    for key, item in index.items():
        expected = identity(item, index)
        old = saved.get(key)
        row = dict(item=item, state="pending")
        rows.append(row)
        if old and old["approval"]["digest"] == expected:
            row.update(state="reused", approval=old["approval"])
            continue
        if item["source"] == "project":
            gaps.append(f"{key} 與共用基準不符，請補上本次變更的來源與引文")
        q = question(item, index[concept(item)])
        row["question"] = q["id"]
        a, revision = answered.get(q["id"], (None, None))
        if a is None:
            questions.append(q)
        elif a.get("decision") != dict(item=key, fingerprint=q["fingerprint"],
                                       result="approved" if a["choice"] == "A" else "rejected"):
            gaps.append(f"{key} 已回覆，尚缺同版詞彙決議")
        elif a["question"] != q or a["choice"] != "A":
            row["state"] = "rejected"
            gaps.append(f"{key} 已退回，請修正、拆分或撤下候選項目後重新核對")
        else:
            row.update(state="approved", approval=dict(work=work.name, question=q["id"], revision=revision,
                                                       choice="A", quote=a["quote"], digest=expected))
    state = ("BLOCKED" if gaps else "WAITING_DECISION" if questions else
             "READY" if lang["reviewed"] else "DRAFT")
    # Pin the inventory at intake. Literal matches are suggestions, never approvals.
    matches = [k for k,e in saved.items() if e["item"]["name"] in plan["request"]]
    hints = sorted(set(re.findall(r"[「『`]([^「」『』`\r\n]{1,80})[」』`]", plan["request"])))
    return dict(state=state, matches=matches, hints=hints, reviewed=lang["reviewed"], total=len(rows), base=lang["base"],
                confirmed=sum("approval" in row for row in rows), rows=rows, gaps=gaps,
                pending=[q["id"] for q in questions], questions=questions)


def summary(view):
    return {k: v for k, v in view.items() if k not in ("rows", "questions")}


def blockers(view):
    return [*view["gaps"], *(["請完成業務及技術詞彙盤點"] if not view["reviewed"] else []),
            *[q["id"] + " " + q["prompt"] for q in view["questions"]]]


def preview(work, info):
    view = info["language"]
    current = seed(work)
    base = catalog(child(work, BASE))
    prior = {e["item"]["id"]: e for e in base["entries"]}
    merged = {e["item"]["id"]: e for e in current["entries"]}
    changes, issues = [], []
    for row in view["rows"]:
        if row["state"] != "approved":
            continue
        item = row["item"]
        key = item["id"]
        old = merged.get(key)
        if old and old["approval"]["digest"] == row["approval"]["digest"]:
            continue
        own = old and old["approval"]["work"] == work.name and any(
            a["id"] == old["approval"]["question"] and a["choice"] == "A" for a in info["answers"])
        if prior.get(key) != old and not own:
            issues.append(f"{key} 已由其他工作更新，須核對當前版本")
        changes.append(dict(id=key, before=old["item"] if old else None, after=item))
        merged[key] = dict(item=item, approval=row["approval"])
    index = validate_items([entry["item"] for entry in merged.values()])
    issues.extend(conflicts(index))
    for k, entry in merged.items():
        if identity(entry["item"], index) != entry["approval"]["digest"]:
            issues.append(f"{k} 依賴變動的定義，請一併列入工作重新核定")
    proposal = None
    if changes and base.get("sample"):
        issues.append("練習工作含合成核定，不可更新專案詞彙表")
    if changes and view["state"] == "READY" and not issues:
        proposal = stamp([work.name, info["revision"], current, changes])
    return dict(work=work.name, state=view["state"], language=view, available=base["entries"],
                changes=changes, publication_gaps=issues, proposal=proposal, can_begin=False), merged


def project(work, apply=None, quote=None):
    from inquiry import current
    info = current(work)
    report, _ = preview(work, info)
    report["markdown"] = markdown(read_json(child(work, "verification/ledger.json")), info["language"])
    if apply is None:
        return report
    require(quote == CONSENT, f"需另行取得明確指示「{CONSENT}」")
    require(apply and apply == report["proposal"], "詞彙預覽已失效或尚未具備更新條件")
    path = child(work.parents[2], CATALOG)
    ensure_project(work.parents[2])
    lock = path.with_suffix(".lock")
    lock.touch(exist_ok=False)
    try:
        latest, merged = preview(work, current(work))
        require(latest["proposal"] == apply, "詞彙預覽已變動，請重新核對")
        publication = dict(work=work.name, proposal=apply, quote=quote)
        write(path, encode(dict(version=6, entries=list(merged.values()), publication=publication)))
    finally:
        lock.unlink(missing_ok=True)
    return dict(work=work.name, state="UPDATED", publication=publication, changes=report["changes"], can_begin=False)


def markdown(ledger, view):
    labels = {"approved":"本次核定", "reused":"沿用", "pending":"待確認", "rejected":"退回"}
    rows = view["rows"]
    names = {r["item"]["id"]: r["item"] for r in rows}
    lines = [f"# {ledger['title']}｜統一領域語言", "", f"工作快照基準　{view['base']}", "",
             f"已確認 {view['confirmed']} / {len(rows)} 項。原文及各層實際名稱保留供追溯。", ""]
    if ledger["language"].get("none"):
        lines.extend([cell(ledger["language"]["none"]), ""])
    for kind, header in (("TERM-", "業務定義"), ("ALIAS-", "別名"), ("TECH-", "技術名稱")):
        lines.extend(["## " + header, "", "| 編號 | 上下文 | 標準名稱 | 定義或對應 | 來源 | 核定紀錄 |",
                      "|---|---|---|---|---|---|"])
        for r in rows:
            item = r["item"]
            if not item["id"].startswith(kind):
                continue
            t = names[concept(item)]
            desc = describe(t)
            if "term" in item:
                desc = " ".join(filter(None, [item.get("owner"), item.get("role"), item["name"], "→", t["id"]]))
            proof = r.get("approval", {})
            source = "專案詞彙表" if item["source"] == "project" else item["source"] + " " + item["quote"]
            values = [item["id"], t["context"], t["name"], desc, source,
                      " ".join([labels[r["state"]], proof.get("work",""), proof.get("question",r.get("question",""))])]
            lines.append("| " + " | ".join(map(cell, values)) + " |")
        lines.append("")
    return "\n".join(lines)


def product_gaps(ledger, roots, work=None, hunks=None, records=None):
    """Check the design's explicit source anchor once product evidence is complete."""
    from development import items
    gaps = []
    approved = {}
    technical = {row["id"]: row for row in ledger["language"]["items"] if "role" in row}
    for _, design in items(ledger):
        if design["mode"] == "na" or not design.get("technical"):
            continue
        key = design["repo"], design["path"]
        approved.setdefault(key, set()).update((technical[k]["role"], technical[k]["name"])
                                               for k in design["technical"])
        location = child(roots[design["repo"]], design["path"])
        content = location.read_text("utf-8-sig") if location.is_file() else ""
        symbol = design["symbol"]
        if not re.search(r"(?<!\w)" + re.escape(symbol) + r"(?!\w)", content):
            gaps.append(f"{design['id']} 產品未找到核定符號「{symbol}」，請核對詞彙與設計後重新規劃")
    if hunks:
        from changes import original
        touched = {(h["repo"], h["path"]): h for h in hunks.values() if not h["binary"] and h["after"]}
        for key in sorted(touched.keys() & approved.keys()):
            repo, path = key
            before = touched[key]["before"]
            old = original(work, roots[repo], path, before, records[repo][path]) if before else b""
            new = child(roots[repo],path).read_text("utf-8-sig")
            delta = declared_names(new) - declared_names(old.decode("utf-8-sig"))
            for role, name in sorted(delta - approved[key]):
                gaps.append(f"{repo}/{path} 新增未核定的 {role}「{name}」，請回到詞彙確認")
    return gaps


def declared_names(source):
    """Bounded recognizers for new, explicit interfaces. Code review covers other syntaxes."""
    names = set()
    for method, path in re.findall(
            r"""(?:@[\w.]+\.|\b(?:app|router)\.)(get|post|patch|put|delete)\(\s*["'](/[^"'\s]*)["']""",
            source, re.I):
        names.add(("api", method.upper() + " " + path))
    for tag in re.findall(r"<form\b[^>]*>", source, re.I):
        attrs = {k.lower():v for k, _, v in re.findall(r"""(\w+)\s*=\s*(['"])(.*?)\2""",tag)}
        if attrs.get("action","").startswith("/"):
            names.add(("api", attrs.get("method","get").upper()+" "+attrs["action"]))
    for table in re.findall(r"(?i)\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)", source):
        names.add(("table", table))
    for dto in re.findall(r"\b(?:class|interface|record|type)\s+(\w+(?:Dto|DTO))\b", source):
        names.add(("dto", dto))
    return names
