"""Validate reviewer-authored judgments, references and issue dispositions."""
from __future__ import annotations

import json
import re

from reconcile import require, text
from report import digest
from workspace import child, fields, identifier


def blocking(finding):
    return finding["blocking"] or finding["severity"] in ("P0", "P1")


def _reason(value, name):
    require(text(value) and value.strip().casefold() not in
            {"todo", "tbd", "ok", "pass", "pending", "待填", "待審", "無", "通過", "已檢查", "同上", "-"},
            f"{name} 需要實際審查判斷")


def validate(work, data, required, prior, proofs):
    """Only read stable workflow inputs and receipts. Never resolve arbitrary project paths."""
    fields(data, "derivation", "challenges", "limits")
    for key in ("derivation", "challenges", "limits", "summary"):
        _reason(data[key], key)
    coverage = data.get("coverage")
    require(isinstance(coverage, dict) and set(coverage) == required, "須列出每個必要項目的審查依據")
    sources = {"plan.json", "request.json", "context.md", "verification/ledger.json",
               "verification/results.json", "verification/counterexamples.json", "scenarios.json",
               "scenarios.feature", "GLOSSARY.md", "verification/language-base.json", "development-spec.md", *proofs.values()}
    cache, hashes = {}, {}

    def reference(record, key, receipt=None):
        proof = record.get("evidence")
        require(isinstance(proof, dict), f"{key} 需要可查核的審查依據")
        fields(proof, "file", "quote")
        path, quote = proof["file"], proof["quote"].strip()
        require(path in sources and (not receipt or path == receipt), f"{key} 須引用本版輸入或對應實測收據")
        if path not in cache:
            raw = child(work, path).read_bytes()
            cache[path] = raw.decode("utf-8-sig")
            hashes[path] = digest(raw)
        bare_id = re.fullmatch(r'(?:"(?:id|case_id)"\s*:\s*)?"?([\w.-]+)"?,?', quote)
        require(len(quote) >= 3 and (not bare_id or bare_id[1] not in required) and quote in cache[path],
                f"{key} 審查引文須取自指定檔案，不能只列編號")

    architecture_sources = {}
    if "ARCH-CASES" in required:
        from architecture import review_sources
        from reconcile import read_json
        architecture_sources = review_sources(read_json(work/"plan.json"), read_json(work/"scenarios.json"))

    seen = set()
    ids = re.compile("|".join(re.escape(k) for k in sorted(required, key=len, reverse=True)))
    for key, note in coverage.items():
        require(isinstance(note, dict), f"{key} 需要審查依據與具體判斷")
        _reason(note.get("judgment"), key)
        normalized = ids.sub("", "".join(note["judgment"].split())).strip(" -：:。").casefold()
        _reason(normalized, key)
        require(normalized not in seen, f"{key} 缺少獨立判斷或重複使用樣板")
        seen.add(normalized)
        reference(note, key, proofs.get(key))
        if key in architecture_sources:
            path, values = architecture_sources[key]
            proof = note["evidence"]
            quote = proof["quote"].strip()
            require(proof["file"] == path and any(quote in json.dumps(v, ensure_ascii=False)
                                                  or json.dumps(v, ensure_ascii=False) in quote for v in values),
                    f"{key} 須引用 {path} 的對應情境或架構內容")

    resolutions = data.get("resolutions", {})
    require(isinstance(resolutions, dict) and resolutions.keys() <= prior.keys(), "只能結案既有缺陷編號")
    for key, fix in resolutions.items():
        fields(fix, "fix", "verification")
        _reason(fix["fix"], key)
        _reason(fix["verification"], key)
        reference(fix, key)
    findings = data["findings"]
    require(isinstance(findings, list), "findings 須為清單")
    remaining = {k: f for k, f in prior.items() if k not in resolutions}
    seen = set()
    for f in findings:
        fields(f, "id", "severity", "evidence", "impact", "trigger", "resolution")
        require(type(f.get("recurring", False)) is bool, "recurring 應為布林值")
        key = identifier(f["id"])
        require(key not in seen and key not in resolutions
                and f["severity"] in ("P0", "P1", "P2", "P3", "Suggestion")
                and type(f.get("blocking")) is bool, "缺陷編號重複、同時結案或欄位錯誤")
        for old_id, old in (prior | remaining).items():
            if (old["trigger"].strip(), old["evidence"].strip()) == (f["trigger"].strip(), f["evidence"].strip()):
                require(old_id == key, f"同一觸發條件與證據須沿用 {old_id}")
        require(key not in prior or not blocking(prior[key]) or blocking(f),
                f"{key} 不能以降級取代結案證據")
        seen.add(key)
        remaining[key] = f
    blockers = [k for k, f in remaining.items() if blocking(f)]
    require(data["verdict"] != "PASS" or not blockers, f"仍有阻擋缺陷 {blockers}")
    data["reference_hashes"] = hashes
