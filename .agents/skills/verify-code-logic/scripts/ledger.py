"""Bind rules to reviewed observations and reconcile per-transaction postings."""
from __future__ import annotations

from collections import defaultdict
import re

from catalog import local, read, require, signature

DOMAINS = {"max_length", "type", "required", "enum", "default"}


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def text(s):
    return isinstance(s, str) and bool(s.strip())


def command(argv):
    require(isinstance(argv, list) and argv and all(map(text, argv)), "命令需要非空 argv 字串陣列")
    return argv


def reference(root, index, ref, roles):
    name = ref["path"]
    require(name in index["files"] and index["files"][name]["role"] in roles, f"來源角色或路徑不符 {name}")
    quote = ref["quote"]
    require(text(quote) and "\n" not in quote, f"請提供單行來源引文 {name}")
    lines = local(root, name).read_text("utf-8-sig").splitlines()
    hits = [n for n, line in enumerate(lines, 1) if quote in line and ref.get("line", n) == n]
    require(len(hits) == 1, f"引文缺漏或重複，請核對行號 {name} {quote}")
    ref["line"] = hits[0]
    return lines[hits[0]-1]


def reconcile(root, index, folder):
    data = read(folder / "ledger.json")
    require(type(data["version"]) is int and data["version"] == 1, "僅支援 v1 診斷帳")
    rules, checks = {}, {}
    for rule in data["rules"]:
        key = rule["id"]
        require(text(key) and key not in rules and text(rule["text"]), f"規則無效或重複 {key}")
        require(rule["kind"] in ("business", "transfer", "contract"), f"規則類別無效 {key}")
        if rule.get("basis") is not None:
            reference(root, index, rule["basis"], {"doc", "config", "test"})
        rules[key] = rule
    for check in data["checks"]:
        key = check["id"]
        require(re.fullmatch("[a-z][a-z0-9_]*", key) and key not in checks, f"檢查名稱無效或重複 {key}")
        require(check["rule"] in rules, f"{key} 缺少可回查的規則")
        rule = rules[check["rule"]]
        require(isinstance(check["sources"], list) and check["sources"], f"{key} 缺少產品來源")
        for location in check["sources"]:
            reference(root, index, location, {"product", "config"})
        if "python_source" in check:
            path = check["python_source"]
            require(path in {v["path"] for v in check["sources"]} and path.endswith(".py")
                    and not (folder/"subject.py").exists(), "請引用獨立的 Python 產品來源並保留 subject.py 名稱")
        require(isinstance(check["tests"], list), f"{key} 請列出測試或空陣列")
        for location in check["tests"]:
            reference(root, index, location, {"test"})
        if rule.get("basis"):
            require(rule["basis"]["path"] not in {v["path"] for v in check["sources"] + check.get("layers", [])},
                    f"{key} 受測來源不可作為獨立依據")
        require(isinstance(check["cases"], list) and check["cases"], f"{key} 需要固定算例")
        seen = set()
        for case in check["cases"]:
            require(isinstance(case["args"], list) and "expect" in case, f"{key} 需要 args 和 expect")
            token = signature(case["args"])
            require(token not in seen, f"{key} 固定算例重複")
            seen.add(token)
        if "layers" in check:
            require(rule["kind"] == "contract" and len(check["layers"]) >= 2, f"{key} 需對應至少兩層")
            fields = DOMAINS.intersection(check["layers"][0])
            require(fields and len({loc["path"] for loc in check["layers"]}) >= 2, "請指定不同來源與可比較的欄位限制")
            if "max_length" in fields:
                i = check["length_arg"]
                args = check["cases"][0]["args"]
                require(type(i) is int and 0 <= i < len(args) and isinstance(args[i], str), "字串參數位置無效")
            for layer in check["layers"]:
                line = reference(root, index, layer, {"product", "config"})
                require(DOMAINS.intersection(layer) == fields, "分層比對欄位不一致")
                if "max_length" in fields:
                    limit = layer["max_length"]
                    require(type(limit) is int and 0 <= limit <= 10000 and re.search(rf"\b{limit}\b", line),
                            f"{key} 長度界限與行號不符")
                if "required" in fields:
                    require(type(layer["required"]) is bool, "required 須為布林值")
                if "type" in fields:
                    require(text(layer["type"]), "type 須為正規化型別名稱")
                if "enum" in fields:
                    values = layer["enum"]
                    require(isinstance(values, list) and values and len({signature(v) for v in values}) == len(values),
                            "enum 需為不重複的非空值清單")
        if "probes" in check:
            require(isinstance(check["probes"], list) and all(isinstance(p, list) for p in check["probes"]),
                    "probes 應為原始引數組清單")
        if "adapter" in check:
            adapter = data["adapters"][check["adapter"]]
            command(adapter["argv"])
            if "build" in adapter:
                command(adapter["build"])
        if "mutation" in check:
            m = check["mutation"]
            command(m["argv"])
            require(text(m["test"]) and text(m["message"]) and text(m["before"]) and isinstance(m["after"], str)
                    and m["after"] != m["before"], "變異或指定測試無效")
            require(m["path"] in {r["path"] for r in check["sources"]} and check["tests"]
                    and "adapter" in check, "變異需要相符的產品、測試與介面")
        checks[key] = check
    require(rules and set(rules) == {v["rule"] for v in checks.values()}, "缺少規則或規則尚未連到檢查")
    return rules, checks, data.get("adapters", {})


def balance(before, observed):
    """Opening/closing maps are keyed by unit, then account. Never net distinct transfers."""
    totals, accounts, changes = defaultdict(int), defaultdict(set), defaultdict(int)
    final = observed["balances"]
    require(isinstance(before, dict) and before.keys() == final.keys(), "計量單位不一致")
    require(isinstance(observed["entries"], list), "分錄格式無效")
    for entry in observed["entries"]:
        require(isinstance(entry, list) and len(entry) == 4, "分錄需要交易、單位、帳戶、異動量")
        tx, unit, account, delta = entry
        require(all(map(text, (tx, unit, account))) and type(delta) is int and delta != 0, "分錄欄位無效")
        require(unit in before and account in before[unit], "分錄出現未知單位或帳戶")
        totals[tx, unit] += delta
        accounts[tx, unit].add(account)
        changes[unit, account] += delta
    for key in totals:
        require(totals[key] == 0 and len(accounts[key]) >= 2, f"交易與單位 {key} 借貸不平衡")
    for unit, opening in before.items():
        require(opening.keys() == final[unit].keys(), "期初與期末帳戶不符")
        for account, amount in opening.items():
            end = final[unit][account]
            require(type(amount) is int and type(end) is int and amount + changes[unit, account] == end,
                    f"{unit} {account} 分錄與餘額不符")
