"""Bind reviewer-authored C4 observations to the current C3 graph, changes and final receipts."""
from __future__ import annotations

from architecture import active, graph, table
from changes import binary, sensitive
from claims import bound, evidence_links
from delivery import archived
from reconcile import require, text
from report import digest
from reviewing import _reason
from workspace import child, fields, rows


def template(plan, ledger, lint):
    """Populate identities and unique declaration lines only. Reviewers supply observations."""
    designs = active(ledger)
    elements = {}
    for comp in plan["architecture"]["components"]:
        for key in comp["designs"]:
            lines = lint["locations"].get(key, [])
            elements[key] = dict(component=comp["id"], symbol=designs[key]["symbol"],
                                 line=lines[0] if len(lines) == 1 else None, detail="")
    links = {r["id"]: dict(source="", target="", line=None, anchor="", check="", case="",
                           test="", claim="", judgment="") for r in plan["architecture"]["relationships"]}
    return dict(elements=elements, links=links)


def validate(work, plan, ledger, roots, snapshot, lint, proofs, review):
    """Recheck archived data without executing a parser, loading product code or editing the plan."""
    data = review.get("code_map")
    require(isinstance(data, dict), "缺少 C4 code_map")
    expected = template(plan, ledger, lint)
    for section in expected:
        require(isinstance(data.get(section),dict) and data[section].keys() == expected[section].keys(),
                f"C4 {section} 須逐項對照本版設計與關係")
    designs = active(ledger)
    sources = {}
    elements = {}
    for key, item in data["elements"].items():
        d = designs[key]
        repo, path = d["repo"], d["path"]
        draft = expected["elements"][key]
        require(isinstance(item, dict) and item.get("component") == draft["component"]
                and item.get("symbol") == d["symbol"], f"C4 {key} 元件或程式符號不符")
        _reason(item.get("detail"), f"C4 {key} 具體實作")
        raw = child(roots[repo],path).read_bytes()
        sha = digest(raw)
        require(snapshot[repo].get(path) == sha and not binary(raw) and not sensitive(path,raw),
                f"C4 {key} 程式版本不符或無法安全定位符號")
        sources[key] = raw.decode("utf-8-sig").splitlines()
        line = item.get("line")
        positions = lint["locations"].get(key)
        require(type(line) is int and 1 <= line <= len(sources[key]) and
                (line in positions if positions is not None else d["symbol"] in sources[key][line-1]),
                f"C4 {key} 找不到本版符號位置")
        changes = [k for k,r in review["changes"].items() if key in r.get("designs", [])]
        require(changes or d["mode"] == "reuse", f"C4 {key} 缺少本版 CHANGE")
        elements[key] = dict(component=item["component"], symbol=d["symbol"], detail=item["detail"],
                             repo=repo, path=path, line=line, sha256=sha, changes=changes,
                             claims=sorted(bound(d)), mode=d["mode"])
    checks = rows(plan, "checks")
    actors = rows(plan["architecture"], "actors")
    edges = rows(plan["architecture"], "relationships")
    receipts = {k: archived(work, v) for k,v in proofs.items()}
    links = {}
    for key, note in data["links"].items():
        edge = edges[key]
        require(isinstance(note, dict), f"C4 {key} 缺少呼叫依據")
        fields(note, "source", "target", "anchor", "check", "case", "test", "claim")
        _reason(note.get("judgment"), f"C4 {key} 呼叫核對")
        a, b = note["source"], note["target"]
        for name, endpoint in ((a,edge["from"]), (b,edge["to"])):
            require((name in actors and name == endpoint) or
                    (name in elements and elements[name]["component"] == endpoint),
                    f"C4 {key} 方向或元件不符")
        owner = a if a in designs else b
        line = note.get("line")
        require(type(line) is int and 1 <= line <= len(sources[owner])
                and note["anchor"].strip() in sources[owner][line-1] and len(note["anchor"].strip()) >= 2,
                f"C4 {key} 找不到本版呼叫或入口位置")
        if a in actors and not edge.get("dynamic"):
            require(line == elements[b]["line"], f"C4 {key} 外部入口須對應接收端的符號位置")
        tid, case, test, claim = (note[k] for k in ("check","case","test","claim"))
        check, proof = checks.get(tid), receipts.get(tid)
        require(check and proof and proof["subject"] == lint["subject"] and proof["result"] == "PASS"
                and claim in edge["claims"] and any(claim in elements[n]["claims"]
                    and elements[n]["repo"] == check["repo"] for n in (a,b) if n in elements)
                and any((claim,case,test) == (c,k,t) for c,k,t,_ in evidence_links(check)),
                f"C4 {key} 缺少同版承諾、案例及測試收據")
        channel = note.get("channel")
        if check["kind"] == "human":
            require(any(r["case"] == case and r["claim"] == claim and r["result"] == "PASS"
                        for r in proof["observations"]), f"C4 {key} 缺少人工觀測")
            basis = "人工觀測"
        else:
            require(proof.get("case_results",{}).get(case,{}).get(test) == "Passed",
                    f"C4 {key} 具名測試未通過")
            limited = any(n in elements and n not in lint["locations"] and elements[n]["mode"] != "reuse"
                          for n in (a,b))
            if edge.get("dynamic") or limited or channel is not None:
                require(text(channel) and any(r["test"] == test and r["channel"] == channel
                        for r in proof.get("runtime", [])), f"C4 {key} 須補同版執行期讀值")
                basis = "執行期觀測 · " + channel
            else:
                basis = "原始碼審查與具名測試"
        links[key] = dict(source=a, target=b, owner=owner, line=line, judgment=note["judgment"],
                          claim=claim, case=case, test=test, check=tid, receipt=proofs[tid], basis=basis)
    return dict(elements=elements, links=links)


def markdown(report):
    lines = ["", "## C4 程式碼與實測對照", ""]
    data = report.get("code_map")
    if not data:
        return lines + ["尚無通過實作審查的同版程式碼對照。", ""]
    arch = report["architecture"]
    elements = data["elements"]
    labels = {r["id"]: r["name"] for r in arch["actors"]}
    labels.update({k: f"{k} · {e['symbol']}" for k,e in elements.items()})
    lines += ["箭頭標示已核對的入口或直接相依。靜態關係的測試證明可觀察的行為，動態關係另附執行期依據。", ""]
    for component in arch["components"]:
        cid = component["id"]
        selected = set(component["designs"])
        edges, records = [], []
        for link, obs in data["links"].items():
            a, b = obs["source"], obs["target"]
            if not selected & {a,b}:
                continue
            edges.append((a, b, link))
            records.append((link, f"{obs['owner']} L{obs['line']}", obs["judgment"],
                            f"{obs['claim']} · {obs['case']} · {obs['basis']}",
                            f"[{obs['check']}]({obs['receipt']}) · {obs['test']}"))
        lines += [f"### {cid}　{component['name']}", ""]
        included = selected | {n for a,b,_ in edges for n in (a,b)}
        lines += graph({k:v for k,v in labels.items() if k in included}, edges, component["name"], selected)
        for key in component["designs"]:
            row = elements[key]
            position = f"{row['repo']}/{row['path']} L{row['line']}"
            lines += [f"**{labels[key]}**　{position}", "", row["detail"], "",
                      "承諾　" + "、".join(row["claims"]), "差異　" + ("、".join(row["changes"]) or "沿用原實作"), ""]
        lines += table(["關係", "入口或呼叫位置", "審查判斷", "案例與依據", "實測收據"], records)
    return lines
