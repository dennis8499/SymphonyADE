"""Read-only indexes for review assignments and draft revision impact."""
from __future__ import annotations

from collections import defaultdict

from reconcile import equal
from workspace import coverage_ids
from claims import bound
import architecture


def index(plan, ledger):
    """Keep source locations and relations separate from any reviewer's conclusions."""
    entries = {}

    def add(kind, path, row, *links):
        entries[row["id"]] = dict(kind=kind, source=path, value=row,
                                  links=sorted({k for k in links if isinstance(k, str) and k}))

    for i, source in enumerate(plan.get("source_map", [])):
        add("SRC", f"plan.json#/source_map/{i}", source, *source.get("req", []),
            *source.get("cases", []), source.get("question"), source.get("excluded"))
    for section,kind in (("rules","RULE"),("probes","PROBE"),("questions","Q"),("decisions","DEC")):
        for i,row in enumerate(ledger[section]):
            refs=[row[k] for k in ("source","rule","case","control","question","excluded","mutation","fault") if row.get(k)]
            add(kind,f"verification/ledger.json#/{section}/{i}",row,*refs,*row.get("claims",[]),
                *row.get("cases",[]),*row.get("depends",[]))
    for i, row in enumerate(ledger["language"]["items"]):
        refs = [row.get("term"), row.get("source")]
        add(row["id"].split("-")[0], f"verification/ledger.json#/language/items/{i}", row,
            *(k for k in refs if k and k != "project"))
    for i, req in enumerate(ledger["requirements"]):
        add("REQ", f"verification/ledger.json#/requirements/{i}", req, *req.get("terms", []))
    for i, ac in enumerate(ledger["acceptance"]):
        path = f"verification/ledger.json#/acceptance/{i}"
        nested = {"examples", "mutations"} if ledger.get("version", 1) >= 2 else set()
        add("AC", path, {k: v for k, v in ac.items() if k not in nested},
            *ac.get("req", []))
        if ac.get("case_id"):
            add("CASE", path + "/case_id", dict(id=ac["case_id"]), ac["id"])
        for section, kind in (("examples", "CASE"), ("mutations", "MUT")):
            for j, row in enumerate(ac.get(section, [])):
                if "id" in row:
                    add(kind, f"{path}/{section}/{j}", row, ac["id"])
    for i, claim in enumerate(ledger.get("claims", [])):
        add("CLAIM", f"verification/ledger.json#/claims/{i}", claim, claim["ac"], *claim["req"], *claim["cases"])
    for layer, kind in (("frontend", "FE"), ("backend", "BE"), ("database", "DB")):
        for i, row in enumerate(ledger.get("development", {}).get(layer, [])):
            add(kind, f"verification/ledger.json#/development/{layer}/{i}", row, *row.get("ac", []), *row.get("technical", []), *bound(row))
    for section, kind in (("tasks", "TASK"), ("checks", "TEST")):
        for i, row in enumerate(plan[section]):
            add(kind, f"plan.json#/{section}/{i}", row, *row.get("ac", []),
                *row.get("depends", []), *row.get("cases", []), *row.get("claims", []),
                *(k for a in row.get("assertions", []) for k in a["claims"]))
            for j, f in enumerate(row.get("faults", [])):
                add("FAULT", f"plan.json#/checks/{i}/faults/{j}", f, row["id"], f["claim"])
    entries.update(architecture.review_entries(plan))
    return entries


def checklist(plan, ledger, implementation, proofs):
    entries = index(plan, ledger)
    required = coverage_ids(plan, ledger, implementation)
    result = {}
    for name, row in entries.items():
        if name in required:
            result[name] = dict(source=row["source"], links=row["links"])
            if name in proofs:
                result[name]["receipt"] = proofs[name]
    return result


def affected(entries, direct):
    """An affected CASE reaches only its own commitments, even within a shared AC."""
    changed = set(direct) & entries.keys()

    def of(kind, names):
        return {k for k in names if k in entries and entries[k]["kind"] == kind}

    def links(names):
        return {k for name in names for k in entries[name]["links"] if k in entries}

    def consumers(kind, names):
        return {k for k in of(kind, entries) if names.intersection(entries[k]["links"])}

    attached = set()
    for kind in ("Q","DEC","PROBE","RULE"):
        inputs=changed|attached
        attached.update(of(kind,inputs | links(inputs)) | consumers(kind,inputs))
    expanded=changed | attached
    terms = of("TERM", changed | links(of("ALIAS", changed) | of("TECH", changed)))
    expanded.update(terms | consumers("ALIAS", terms) | consumers("TECH", terms))
    reqs = of("REQ", changed | links(of("SRC", changed))) | consumers("REQ", terms)
    acs = of("AC", changed)
    # A CASE can be a control for many unrelated probes. Follow the reverse
    # links for display, but propagate only its actual claims to tasks.
    direct_rules=of("RULE",changed | consumers("RULE",of("SRC",changed)))
    for kind in ("Q","DEC","PROBE"):
        edits=of(kind,changed)
        if edits:
            direct_rules.update(of("RULE",expanded))
    rules = of("CLAIM", changed | links(direct_rules) | links(changed)) | consumers("CLAIM", reqs | acs | of("CASE", changed))
    context = links(rules) | links(acs) | links(changed)
    parents = of("AC", context | acs) | consumers("AC", reqs)
    selected = expanded | rules | context | parents | consumers("MUT", parents)
    selected.update(consumers("RULE", consumers("CLAIM", consumers("REQ", terms))))
    selected.update(consumers("SRC", of("REQ", context | reqs)))
    for kind in ("FE", "BE", "DB", "TASK", "TEST", "FAULT"):
        selected.update(consumers(kind, rules))
    # Carry task dependencies forward without expanding through an entire shared test suite.
    while True:
        following = consumers("TASK", of("TASK", selected)) - selected
        if not following:
            return selected
        selected.update(following)


def difference(frozen, plan, ledger):
    old = index(frozen["plan"], frozen["ledger"])
    new = index(plan, ledger)
    added = new.keys() - old.keys()
    removed = old.keys() - new.keys()
    edited = {key for key in old.keys() & new.keys()
              if not equal(old[key]["value"], new[key]["value"]) or old[key]["links"] != new[key]["links"]}
    direct = added | removed | edited
    global_fields = []
    for name, before, after, sections in (
            ("plan.json", frozen["plan"], plan, {"source_map", "tasks", "checks", "architecture", "summary_cases"}),
            ("verification/ledger.json", frozen["ledger"], ledger, {"requirements", "acceptance", "development", "claims","rules","probes","questions","decisions","language"})):
        for field in sorted((before.keys() | after.keys()) - sections):
            if not equal(before.get(field), after.get(field)):
                global_fields.append(f"{name}#/{field}")
    if any(frozen["ledger"]["language"].get(k) != ledger["language"].get(k) for k in ("base", "reviewed", "none")):
        global_fields.append("verification/ledger.json#/language")
    impacted = defaultdict(set)
    for entries in (old, new):
        for key in affected(entries, direct):
            if key in entries:
                impacted[entries[key]["kind"]].add(key)
    return dict(added=sorted(added), removed=sorted(removed), edited=sorted(edited),
                global_fields=global_fields, affected={k: sorted(v) for k, v in sorted(impacted.items())})
