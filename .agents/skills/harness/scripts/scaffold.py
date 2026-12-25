"""Produce an editable proposal. Never write to a live ledger or provide an oracle."""
from __future__ import annotations

from copy import deepcopy

import inquiry
import intake
import semantics
import source_units
from development import LAYERS
from reconcile import read_json, require
from report import encode, write
from workspace import child


def _sources(plan):
    if plan["source_map"] and not (all("context" in r for r in plan["source_map"])
                                   and source_units.UAT.search(plan["request"])):
        return deepcopy(plan["source_map"])
    rows = []
    for n, (_, _, text) in enumerate(source_units.units(plan["request"]), 1):
        rows.append(dict(id=f"SRC-{n:03}", quote=text))
    return rows


def _probes(plan, ledger):
    probes = deepcopy(ledger["probes"])
    active = {(p["kind"], p.get("target", "")) for p in probes}
    reserved = {p["id"] for p in probes}
    n = 0
    for c in semantics.candidates(plan["request"], ledger):
        if (c["kind"], c["target"]) in active:
            continue
        while True:
            n += 1
            key = f"PROBE-{n:02}"
            if key not in reserved:
                break
        p = dict(id=key, kind=c["kind"], target=c["target"], rule="", case="")
        if c["kind"] in ("space","wide","trim","empty","null","range","enum","min_length","max_length"):
            p["arg"] = -1
        if c["kind"] in ("space","wide","trim","retry","concurrency"):
            p["control"] = ""
        probes.append(p)
    return probes


def proposal(work, save=False):
    plan = read_json(child(work, "plan.json"))
    ledger = read_json(child(work, "verification/ledger.json"))
    request = read_json(child(work, "request.json"))
    intake.validate(request, plan, work.parents[2])
    mapping = _sources(plan)
    items = {k:deepcopy(ledger[k]) for k in ("requirements","acceptance","claims","rules","decisions","development")}
    items["probes"] = _probes(plan, ledger)
    rows = {key:deepcopy(plan[key]) for key in ("tasks", "checks", "architecture", "summary_cases")}
    rows["source_map"] = mapping
    # Existing links and authored material win. A second pass only proposes missing links.
    occupied = {r["id"] for k in ("requirements","acceptance","claims","rules") for r in items[k]}
    occupied.update(c["id"] for a in items["acceptance"] for c in a.get("examples", []))
    has_uat = bool(source_units.UAT.search(plan["request"]))
    for n, r in enumerate(mapping, 1):
        if any(k in r for k in ("req","excluded","question","context")):
            continue
        uat = source_units.UAT.search(r["quote"])
        if has_uat and not uat:
            # Never suppress prose merely because the document also contains a UAT table.
            continue
        suffix = uat[1].upper() if uat else f"{n:03}"
        while any(f"{p}-{suffix}" in occupied for p in ("REQ","AC","CLAIM","CASE","RULE")):
            suffix += "-new"
        req, ac, claim, case, rule = [f"{p}-{suffix}" for p in ("REQ","AC","CLAIM","CASE","RULE")]
        occupied.update((req, ac, claim, case, rule))
        r.update(req=[req], cases=[case])
        items["requirements"].append(dict(id=req, text=r["quote"].strip(), source=r["id"], terms=[]))
        items["acceptance"].append(dict(id=ac, req=[req], given="", when="", then="", basis="",
            transfer=False, contracts=[], role="target", check="", mutations=[],
            examples=[dict(id=case, risk="", args=[])]))
        items["claims"].append(dict(id=claim, ac=ac, req=[req], cases=[case], when="", then="",
                                    forbidden="", method="", risk=""))
        items["rules"].append(dict(id=rule, source=r["id"], quote=r["quote"].strip(),
                                   claims=[claim], when="", then="", forbidden=""))

    decision_ids = {d["id"] for d in items["decisions"]}
    handled = {d.get("question") for d in items["decisions"]}
    current_questions = {q["id"]:q for q in ledger["questions"]}
    answers = {a["id"]:a for batch in inquiry._history(work) for a in batch["answers"]}
    for key, answer in answers.items():
        if (key in handled or key.startswith("Q-UL-") or
                current_questions.get(key, answer["question"]) != answer["question"]):
            continue
        q = answer["question"]
        kind = "evidence" if key.startswith("A-") else "scope" if q.get("kind")=="scope" else "behavior"
        n = 1
        while f"DEC-{n:02}" in decision_ids:
            n += 1
        d = dict(id=f"DEC-{n:02}", kind=kind, question=key, source=answer["quote"], text="", reason="")
        if kind == "evidence":
            d["file"] = ""
        else:
            d["choice"] = answer["choice"]
        if kind == "behavior":
            d.update(rule="", case="", args=[])
        decision_ids.add(d["id"])
        items["decisions"].append(d)

    # Use referenced design IDs when contracts are already available.
    repos = [r["id"] for r in plan["repos"] if r["mode"] == "change"]
    repo = repos[0] if len(repos)==1 else ""
    ac_ids = [a["id"] for a in items["acceptance"]]
    for layer, (prefix, _, _, sections) in LAYERS.items():
        targets = {d for a in items["acceptance"] for c in a.get("contracts", [])
                   for d in c.get("targets", {}) if d.startswith(prefix+"-")}
        targets.update(d for c in rows["architecture"].get("components", [])
                       for d in c.get("designs", []) if d.startswith(prefix+"-"))
        existing = {d["id"] for d in items["development"][layer]}
        if not targets and not existing:
            targets.add(prefix+"-01")
        for key in sorted(targets - existing):
            related = [a["id"] for a in items["acceptance"] if any(
                key in c.get("targets", {}) for c in a.get("contracts", []))]
            design = dict(id=key, repo=repo, path="", name="", mode="", symbol="", reason="",
                          ac=related or ac_ids, technical=[], fields=[], bindings={s:[] for s in sections})
            design.update(dict.fromkeys(sections, ""))
            items["development"][layer].append(design)

    for n, design in enumerate((d for layer in items["development"].values()
                                 for d in layer if d.get("mode") != "na"), 1):
        acs = design["ac"]
        claims = [c for c in items["claims"] if c["ac"] in acs]
        names = [c["id"] for c in claims]
        cases = list(dict.fromkeys(k for c in claims for k in c["cases"]))
        if not any(design["id"] in c["designs"] for c in rows["architecture"]["components"]):
            rows["architecture"]["components"].append(dict(id="CMP-"+design["id"], designs=[design["id"]],
                name=design["name"], container="", responsibility=""))
        if not plan["tasks"] and design["mode"] != "reuse":
            rows["tasks"].append(dict(id=f"TASK-{n:02}", repo=design["repo"], ac=acs, claims=names,
                                      paths=[design["path"]], depends=[], action="", deliverable=""))
        if not plan["checks"]:
            rows["checks"].append(dict(id=f"TEST-{n:02}", repo=design["repo"], ac=acs, cases=cases,
                kind="auto", method="", threshold="", evidence="", argv=[], case_tests={k:[] for k in cases},
                assertions=[dict(claims=[k], tests=[], observe="", path="", quote="") for k in names],
                faults=[]))

    data = dict(work=work.name, state="DRAFT", can_begin=False, target="plan",
                uat_count=len(source_units.UAT.findall(plan["request"])),
                source_count=len(mapping), locations=dict(zip((r["id"] for r in mapping), intake.locate(request,mapping))),
                references=request.get("references",[]), plan=rows, ledger=items,
                next="逐段核對來源，補入獨立預期、風險、設計與測試後合併到正式輸入，再執行 doctor")
    if save:
        path = child(work, "SCAFFOLD.json")
        raw = encode(data)
        if path.exists():
            require(path.read_bytes()==raw, "已保留 SCAFFOLD.json，請先核對既有草稿或改用不寫檔預覽")
        else:
            write(path, raw)
        data["file"] = path.name
    return data
