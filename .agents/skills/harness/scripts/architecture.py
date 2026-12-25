"""One directed component graph, projected to the C1, C2 and C3 boundaries."""
from __future__ import annotations

import re

from claims import bound
from development import items, LAYERS, MODES
from reconcile import require, scenarios, text
from report import cell
from workspace import fields, rows, strings, matches

SECTIONS = {"ARCH-CASES": "代表情境", "ARCH-C1": "系統情境", "ARCH-C2": "容器", "ARCH-C3": "元件"}


def active(ledger):
    return {d["id"]: d for _, d in items(ledger) if d["mode"] != "na"}


def _cases(plan, ledger):
    selected = set(strings(plan.get("summary_cases"), "summary_cases"))
    owners = {case["id"]: (ac["id"], case.get("feature", ac.get("feature")))
              for ac in ledger["acceptance"] for case in scenarios(ac)}
    require(selected <= owners.keys(), f"代表情境引用未知 CASE {sorted(selected - owners.keys())}")
    missing = set(owners.values()) - {owners[k] for k in selected}
    require(not missing, "缺少代表情境 " + "、".join(sorted(a + " " + (f or "") for a, f in missing)))
    uncovered = sorted(c["id"] for c in ledger["claims"] if not selected.intersection(c["cases"]))
    require(not uncovered, f"代表情境缺少承諾 {uncovered}")
    return f"{len(selected)} 個代表情境，涵蓋各驗收、功能及承諾"


def _nodes(arch, section, prefix):
    group = rows(arch, section)
    for key, row in group.items():
        require(key.startswith(prefix), f"{key} 編號須以 {prefix} 開頭")
        fields(row, "name", "responsibility")
    return group


def _context(arch):
    system = arch.get("system")
    require(isinstance(system, dict), "缺少 system")
    fields(system, "name", "responsibility")
    actors = _nodes(arch, "actors", "ACT-")
    for key, actor in actors.items():
        require(actor.get("kind") in ("person", "external"), f"{key} 需要 person 或 external")
    return f"{system['name']} 與 {len(actors)} 個角色或外部系統"


def _containers(arch):
    containers = _nodes(arch, "containers", "CTR-")
    for row in containers.values():
        fields(row, "technology")
    return f"{len(containers)} 個應用程式或資料儲存"


def _components(arch, ledger, plan):
    actors = rows(arch, "actors")
    containers = rows(arch, "containers")
    components = _nodes(arch, "components", "CMP-")
    designs = active(ledger)
    linked, owners, obligations = set(), set(), {}
    for key, row in components.items():
        fields(row, "container")
        require(row["container"] in containers, f"{key} 引用未知容器")
        owners.add(row["container"])
        refs = set(strings(row.get("designs"), key + " designs"))
        require(refs <= designs.keys() and not linked & refs, f"{key} 設計重複、不適用或不存在")
        linked.update(refs)
        obligations[key] = set().union(*(bound(designs[d]) for d in refs))
    require(owners == containers.keys(), f"容器缺少元件 {sorted(containers.keys()-owners)}")
    require(linked == designs.keys(), f"架構漏列設計 {sorted(designs.keys()-linked)}")
    for key, d in designs.items():
        checks = {c for t in plan["checks"] if t["repo"] == d["repo"]
                  for a in t["assertions"] for c in a["claims"]}
        require(bound(d) <= checks, f"{key} 缺少本庫承諾測試")
        if d["mode"] != "reuse":
            tasks = {c for t in plan["tasks"] if t["repo"] == d["repo"] and matches(d["path"], t["paths"])
                     for c in t["claims"]}
            require(bound(d) <= tasks, f"{key} 缺少修改位置對應的任務")
    vertices = actors.keys() | components.keys()
    neighbors = {k: set() for k in vertices}
    edges = rows(arch, "relationships")
    for key, row in edges.items():
        fields(row, "from", "to", "label", "protocol")
        require(type(row.get("dynamic", False)) is bool, f"{key} dynamic 須為布林值")
        a, b = row["from"], row["to"]
        require(key.startswith("LINK-") and a != b and {a,b} <= vertices and {a,b} & components.keys(),
                f"{key} 關係端點無效")
        if a in actors or b in actors:
            fields(row, "purpose")
        ids = set(strings(row.get("claims"), key + " claims"))
        ends = [obligations[n] for n in (a,b) if n in components]
        require(ids <= set().union(*ends) and all(ids & end for end in ends), f"{key} 兩端須有相符的承諾")
        neighbors[a].add(b)
        neighbors[b].add(a)
    reachable = set(actors)
    todo = list(actors)
    while todo:
        new = neighbors[todo.pop()] - reachable
        reachable.update(new)
        todo.extend(new)
    orphan = {k for k in vertices if not neighbors[k] or k not in reachable}
    require(not orphan, f"未連至使用者或外部系統 {sorted(orphan)}")
    return f"{len(components)} 個元件、{len(edges)} 條關係、{len(linked)} 項開發設計"


def checks(plan, ledger):
    arch = plan.get("architecture")
    checks = []
    for key, inspect in zip(SECTIONS, (lambda: _cases(plan, ledger), lambda: _context(arch),
                                      lambda: _containers(arch), lambda: _components(arch, ledger, plan)), strict=True):
        try:
            require(key == "ARCH-CASES" or isinstance(arch, dict), "缺少 plan.architecture")
            detail = inspect()
            status = "PASS"
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            detail, status = f"{SECTIONS[key]}待補正，{error}", "UNVERIFIED"
        checks.append(dict(id=key, engine="architecture", status=status, detail=detail))
    return checks


def overview(report):
    return {r["id"]: r["status"] for r in report["checks"] if r["engine"] == "architecture"}


def review_entries(plan):
    """Stable assignments even when the editor is midway through a draft."""
    arch = plan.get("architecture") or {}
    if not isinstance(arch, dict):
        arch = {}
    for key, parts in (("ARCH-CASES", ()), ("ARCH-C1", ("system","actors")),
                       ("ARCH-C2", ("containers",)), ("ARCH-C3", ("components","relationships"))):
        value = {p: arch.get(p) for p in parts} if parts else plan.get("summary_cases")
        refs = set()
        if not parts and isinstance(value, list):
            refs.update(k for k in value if text(k))
        if key == "ARCH-C3":
            for group, field in (("components","designs"), ("relationships","claims")):
                if not isinstance(arch.get(group), list):
                    continue
                for r in arch[group]:
                    if isinstance(r, dict) and isinstance(r.get(field), list):
                        refs.update(k for k in r[field] if text(k))
        yield key, dict(kind="ARCH", source="plan.json#/" + ("architecture" if parts else "summary_cases"),
                        value=value, links=sorted(refs))


def review_sources(plan, manifest):
    """Constrain evidence to the selected scenarios and the level under review."""
    arch = plan["architecture"]
    cases = [c for c in manifest["scenarios"] if c["id"] in plan["summary_cases"]]
    context = [arch["system"], *arch["actors"]]
    edges = arch["relationships"]
    return {
        "ARCH-CASES": ("scenarios.json", [v for c in cases for v in (c["given"], *c["steps"], c["then"])]),
        "ARCH-C1": ("plan.json", [r[k] for r in context for k in ("responsibility", "name")] +
                    [e["purpose"] for e in edges if "purpose" in e]),
        "ARCH-C2": ("plan.json", [r[k] for r in arch["containers"] for k in ("responsibility", "name", "technology")]),
        "ARCH-C3": ("plan.json", [r[k] for r in arch["components"] for k in ("responsibility", "name")] +
                    [e["label"] for e in edges]),
    }


def safe(value):
    # Diagram syntax is owned by the renderer. No directives, links or raw HTML from labels.
    value = " ".join(str(value).split())
    return re.sub(r'[^\w\s.,，。、「」：／（）()·/\-]', lambda m: f"#{ord(m[0])};", value)


def graph(labels, edges, boundary=None, inside=()):
    keys = {k: f"n{i}" for i, k in enumerate(labels)}
    lines = ["~~~mermaid", "flowchart LR"]
    inner = set(inside)
    for k, label in labels.items():
        if k not in inner:
            lines.append(f'  {keys[k]}["{safe(label)}"]')
    if boundary:
        lines.append(f'  subgraph scope["{safe(boundary)}"]')
        lines.extend(f'    {keys[k]}["{safe(v)}"]' for k, v in labels.items() if k in inner)
        lines.append("  end")
    for a, b, label in dict.fromkeys(edges):
        lines.append(f'  {keys[a]} -->|"{safe(label)}"| {keys[b]}')
    return lines + ["~~~", ""]


def table(headers, records):
    def line(values):
        return "| " + " | ".join(cell(v) for v in values) + " |"
    return [line(headers), line(["---"] * len(headers)), *(line(row) for row in records), ""]


def project(arch, level, container=None):
    """Collapse endpoints, dropping only internal calls at the coarser boundary."""
    actors = {r["id"]: ("使用者" if r["kind"] == "person" else "外部系統") + " · " + r["name"]
              for r in arch["actors"]}
    ctrs = rows(arch, "containers")
    components = rows(arch, "components")
    system = arch["system"]["name"]
    labels = {**actors, "system": "系統 · " + system}
    labels.update({k: f"容器 · {r['name']}（{r['technology']}）" for k,r in ctrs.items()})
    labels.update({k: "元件 · " + r["name"] for k,r in components.items()})
    inside = {k for k,v in components.items() if v["container"] == container}

    def endpoint(k):
        if k in actors or k in inside:
            return k
        return "system" if level == 1 else components[k]["container"]

    edges, records = [], []
    for rel in arch["relationships"]:
        if level == 3 and not {rel["from"], rel["to"]} & inside:
            continue
        a, b = endpoint(rel["from"]), endpoint(rel["to"])
        if a == b:
            continue
        action = rel["purpose"] if level == 1 else rel["label"] + " · " + rel["protocol"]
        edges.append((a, b, action))
        records.append((labels[a], action, labels[b], rel["id"] + " · " + "、".join(rel["claims"])))
    used = inside | {k for a,b,_ in edges for k in (a,b)}
    boundary = None if level == 1 else system if level == 2 else ctrs[container]["name"]
    lines = graph({k:v for k,v in labels.items() if k in used}, edges, boundary,
                  ctrs if level == 2 else inside)
    return lines + table(["發起端", "互動", "接收端", "關係與依據"], records)


def render(plan, ledger, data, report):
    lines = ["## 3. 使用情境與預期結果", ""]
    failures = [r for r in report["checks"] if r["engine"] == "architecture" and r["status"] != "PASS"]
    if failures:
        return lines + ["架構草稿尚待補正。", ""] + [f"- {r['id']}　{r['detail']}" for r in failures] + [""]
    cases = {r["id"]:r for r in data["scenarios"]}
    selected = [cases[k] for k in plan["summary_cases"]]
    lines += table(["功能", "前提", "操作", "預期結果", "案例"],
                   [(r["feature"],r["given"]," → ".join(r["steps"]),r["then"],r["id"]) for r in selected])
    arch = plan["architecture"]
    lines += ["## 4. C1 系統情境", "", arch["system"]["responsibility"], "",
              "箭頭由發起端指向接收端。以下描述預期設計，實作結果另見同版追溯報告。", ""]
    lines += project(arch, 1)
    lines += [f"- {r['name']}　{r['responsibility']}" for r in arch["actors"]]
    lines += ["", "## 5. C2 容器與資料流", ""]
    lines += project(arch, 2)
    lines += table(["容器", "技術", "責任"], [(r["name"],r["technology"],r["responsibility"]) for r in arch["containers"]])
    lines += ["## 6. C3 元件與變更", ""]
    designs = {d["id"]:(key,d) for key,d in items(ledger)}
    for container in arch["containers"]:
        key = container["id"]
        lines += [f"### {container['name']}", "", container["responsibility"], ""]
        lines += project(arch, 3, key)
        for comp in arch["components"]:
            if comp["container"] != key:
                continue
            lines += [f"**{comp['id']}　{comp['name']}**　{comp['responsibility']}", ""]
            records = []
            for ref in comp["designs"]:
                layer, d = designs[ref]
                ids = sorted(bound(d))
                tasks = [t["id"] for t in plan["tasks"] if t["repo"] == d["repo"] and
                         matches(d["path"], t["paths"]) and set(t["claims"]) & set(ids)]
                linked = [data["claims"][c] for c in ids]
                tests = sorted({t for c in linked for t in c["checks"]})
                examples = [k for k in plan["summary_cases"] if any(k in c["cases"] for c in linked)]
                records.append((f"[{ref}]({LAYERS[layer][1]}) · {MODES[d['mode']]}",
                                f"{d['repo']}/{d['path']} · {d['symbol']}", d["reason"],
                                "、".join(tasks) or "沿用", "、".join(examples), "、".join(d["ac"] + tests)))
            lines += table(["設計", "位置", "變更或保留依據", "任務", "代表案例", "驗收與測試"], records)
    return lines
