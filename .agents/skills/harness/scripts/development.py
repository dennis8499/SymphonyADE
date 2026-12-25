"""V6 checks compare each end of a flow to the independent acceptance contract."""
from __future__ import annotations

from collections import defaultdict
import math
import re

import intake
from reconcile import equal, read_json, require, text
from report import file_hash
from workspace import child, fields, matches, rows, strings, validate_sources

LAYERS = {
    "frontend": ("FE", "FRONTEND.md", "前端", {
        "component": "頁面與元件", "flow": "操作流程", "states": "畫面狀態",
        "api": "介面串接", "errors": "錯誤處理"}),
    "backend": ("BE", "BACKEND.md", "後端", {
        "endpoint": "公開介面與方法", "request": "請求與 DTO", "response": "回應與 DTO",
        "logic": "業務規則", "access": "權限", "errors": "錯誤碼", "transaction": "交易範圍",
        "persistence": "資料存取"}),
    "database": ("DB", "DB-TABLES.md", "資料表", {
        "before": "現況", "after": "目標結構", "keys": "主鍵、外鍵與關聯",
        "indexes": "索引與唯一限制", "migration": "遷移步驟", "rollback": "復原方式"}),
}
FILES = {layer[1] for layer in LAYERS.values()}
MODES = {"new": "新增", "change": "修改", "reuse": "沿用", "na": "不適用"}
DOMAIN = ("type", "required", "max_length", "min_length", "min", "max", "enum")
TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
         "array": list, "object": dict}


def items(ledger):
    for key in LAYERS:
        for item in ledger["development"][key]:
            yield key, item


def check_domain(field, label):
    kind = field.get("type")
    require(kind in TYPES and type(field.get("required")) is bool, f"{label} 需要標準型別及 required")
    for key in ("min_length", "max_length"):
        if key in field:
            require(kind == "string" and type(field[key]) is int and field[key] >= 0, f"{label} {key} 無效")
    for key in ("min", "max"):
        if key in field:
            require(kind in ("integer", "number") and type(field[key]) in
                    ((int,) if kind == "integer" else (int, float)), f"{label} {key} 無效")
    for low, high in (("min", "max"), ("min_length", "max_length")):
        if low in field and high in field:
            require(field[low] <= field[high], f"{label} 範圍矛盾")
    if "enum" in field:
        values = field["enum"]
        require(isinstance(values, list) and values and kind not in ("array", "object")
                and all(isinstance(x, TYPES[kind]) and (type(x) is bool) == (kind == "boolean") for x in values)
                and len(set(values)) == len(values), f"{label} enum 無效")
        for value in values:
            number = len(value) if kind == "string" else value
            low, high = ("min_length", "max_length") if kind == "string" else ("min", "max")
            require(field.get(low, number) <= number <= field.get(high, number), f"{label} enum 超出範圍")


def validate(ledger, used):
    """Validate shape separately so actual mismatches become replayable counterexamples."""
    dev = ledger.get("development")
    require(isinstance(dev, dict) and dev.keys() == LAYERS.keys(), "需要前端、後端與資料表設計")
    acs = {ac["id"] for ac in ledger["acceptance"]}
    active, covered = {}, set()
    for key, (prefix, _, _, sections) in LAYERS.items():
        layer = rows(dev, key)
        for name, item in layer.items():
            require(name.startswith(prefix+"-") and name not in used, f"{name} 設計編號錯誤或重複")
            used.add(name)
            fields(item, "mode", "name", "reason")
            require(item["mode"] in MODES, f"{name} 設計處置無效")
            if item["mode"] == "na":
                require(len(layer) == 1 and not item.get("fields") and not item.get("ac"),
                        f"{name} 不適用不可混用設計")
                continue
            fields(item, "repo", "path", "symbol", *sections)
            if "removed_paths" in item:
                strings(item["removed_paths"],name)
            active[name] = set(strings(item.get("ac"), name))
            require(active[name] <= acs, f"{name} 引用未知驗收")
            covered.update(active[name])
            require(isinstance(item.get("fields"), list), f"{name} 缺少 fields")
            labels = set()
            for field in item["fields"]:
                require(isinstance(field, dict) and text(field.get("name")) and field["name"] not in labels,
                        f"{name} 欄位名稱缺漏或重複")
                labels.add(field["name"])
                check_domain(field, f"{name}.{field['name']}")
                if key == "database":
                    fields(field, "storage", "default")
                    require(type(field.get("nullable")) is bool, f"{name} 需要 nullable")
    require(covered == acs, "每項驗收須有對應的開發設計")
    for ac in ledger["acceptance"]:
        contracts = ac.get("contracts", [])
        require(isinstance(contracts, list) and (contracts or text(ac.get("no_fields"))),
                f"{ac['id']} 須提供 contracts 或無欄位的原因 no_fields")
        mapped = set()
        for rule in contracts:
            require(isinstance(rule, dict), "欄位契約須為物件")
            fields(rule, "name", "basis")
            check_domain(rule, rule["name"])
            targets = rule.get("targets")
            require(isinstance(targets, dict) and targets and all(text(t) for t in targets.values())
                    and all(ac["id"] in active.get(k, set()) for k in targets),
                    f"{rule['name']} 欄位契約缺少對應的設計或驗收")
            require(not mapped.intersection(targets.items()), f"{ac['id']} 欄位重複對應")
            mapped.update(targets.items())
            conversions = rule.get("conversions", {})
            require(isinstance(conversions, dict) and conversions.keys() <= targets.keys(), "轉換缺少目標")
            for name, conversion in conversions.items():
                require(isinstance(conversion, dict) and "enum" in rule and "check" in ac
                        and text(conversion.get("reason")) and not (set(rule) & {"min","max","min_length","max_length"}),
                        f"{name} 轉換須有獨立模型、列舉對照及原因")
                check_domain(conversion, name)
                require(len(conversion.get("enum", [])) == len(rule["enum"])
                        and conversion["required"] == rule["required"], f"{name} 轉換須一對一且保留必填語意")


def validate_plan(ledger, repos, tasks, checks):
    """Require an actual task or a regression check in the owning repo."""
    for _, item in items(ledger):
        if item["mode"] == "na":
            continue
        repo, name = item["repo"], item["id"]
        require(repo in repos, f"{name} 未知 Repo")
        for ac in item["ac"]:
            require(any(c["repo"] == repo and ac in c["ac"] for c in checks.values()),
                    f"{name} 缺少本庫 {ac} 回歸檢查")
            if item["mode"] != "reuse":
                require(any(t["repo"] == repo and ac in t["ac"] and matches(item["path"], t["paths"])
                            for t in tasks.values()), f"{name} 修改位置或驗收未列入任務")


def source(work, ledger, repos, item):
    root = work.parents[2]
    repo = repos.get(item["repo"])
    require(repo, f"{item['id']} 找不到 Repo")
    base = child(root, repo["path"], dot=True)
    require(base.is_dir(), f"{item['repo']} Repo 不存在")
    path = child(base, item["path"])
    if item["mode"] == "new" and not path.exists():
        return None
    require(path.is_file() and any((work / s).resolve() == path for s in ledger["sources"]),
            f"{item['path']} 缺少列入 sources 的程式證據")
    if item["mode"] != "new":
        require(item["symbol"] in path.read_text("utf-8-sig"),
                f"{item['path']} 找不到現況符號 {item['symbol']}")
    return file_hash(path)


def _outside_enum(field, values):
    """Find a value admitted by the side without an enum, within its other bounds."""
    excluded = set(values)
    kind = field.get("type")
    if kind == "boolean":
        return next((v for v in (False, True) if v not in excluded), None)
    if kind == "string":
        if field.get("max_length") == 0:
            return "" if "" not in excluded else None
        size = max(1, field.get("min_length", 0))
        if size > 1024:
            return None
        prefix = "A" * (size - 1)
        suffixes = {v[-1] for v in excluded if isinstance(v, str) and len(v) == size and v.startswith(prefix)}
        for code in range(ord("A"), 0x110000):
            letter = chr(code)
            if letter.isprintable() and letter not in suffixes:
                return prefix + letter
    if kind in ("integer", "number"):
        low, high = field.get("min", -math.inf), field.get("max", math.inf)
        # At most len(excluded) consecutive integers can be occupied.
        start = 0
        if "min" in field:
            start = math.ceil(low)
        elif "max" in field:
            start = math.floor(high) - len(excluded)
        for candidate in range(start, start + len(excluded) + 1):
            if candidate > high:
                break
            if candidate not in excluded:
                return candidate
        if kind == "number":
            # A narrow interval can have no free integer but still admit a float.
            if low not in excluded:
                return low
            if high not in excluded:
                return high
            try:
                candidate = math.nextafter(low, math.inf)
                while candidate <= high and math.isfinite(candidate):
                    if candidate not in excluded:
                        return candidate
                    candidate = math.nextafter(candidate, math.inf)
            except OverflowError:
                return None
    return None


def difference(expected, actual):
    for key in DOMAIN:
        left, right = expected.get(key), actual.get(key)
        if key == "enum" and left and right and set(left) == set(right):
            continue
        if not equal(left, right):
            issue = dict(property=key, expected=left, actual=right)
            if key in ("max_length", "min_length") and (left is not None or right is not None):
                bounds = [v for v in (left, right) if v is not None]
                n = min(bounds)+1 if key == "max_length" else max(bounds)-1
                if n >= 0:
                    issue["length"] = n
                    if n <= 1024:
                        issue["input"] = "A"*n
            elif key == "enum":
                if left is None or right is None:
                    field = expected if left is None else actual
                    witness = _outside_enum(field, left or right)
                else:
                    distinct = set(left) ^ set(right)
                    witness = next(v for v in left + right if v in distinct)
                if witness is None:
                    issue["reason"] = "其餘欄位限制下未找到可區分的列舉輸入"
                else:
                    issue["input"] = witness
            elif key == "required":
                issue["input"] = None
            yield issue


def checks(work, ledger):
    """Check all peers against the oracle, including a unanimous but incorrect design."""
    if ledger.get("version") != 6:
        return []
    plan = read_json(child(work, "plan.json"))
    require(plan["version"] == 6, "計畫與需求帳版本不同")
    intake.validate(read_json(child(work, "request.json")), plan, work.parents[2])
    validate_sources(plan, ledger)
    repos = rows(plan, "repos")
    expected = defaultdict(list)
    for ac in ledger["acceptance"]:
        for rule in ac.get("contracts", []):
            for name, field in rule["targets"].items():
                expected[name].append((ac["id"], field, rule.get("conversions", {}).get(name, rule)))
    results = []
    for layer, item in items(ledger):
        name = item["id"]
        row = dict(id=name, engine="contract", status="PASS", detail=item["reason"])
        results.append(row)
        if item["mode"] == "na":
            continue
        try:
            stamp = source(work, ledger, repos, item)
            if stamp:
                row["source_sha256"] = stamp
        except (OSError, ValueError, KeyError) as error:
            row.update(status="UNVERIFIED", detail=str(error))
        actual = {f["name"]: f for f in item["fields"]}
        issues = []
        for ac, field, oracle in expected[name]:
            if field not in actual:
                issues.append(dict(ac=ac, field=field, property="name", expected=field, actual=None))
                continue
            issues.extend(dict(ac=ac, field=field, **issue) for issue in difference(oracle, actual[field]))
        for field in sorted(actual.keys() - {k for _, k, _ in expected[name]}):
            issues.append(dict(field=field, property="mapping", expected="獨立欄位契約", actual=None))
        if layer == "database":
            for field, spec in actual.items():
                if spec["required"] == spec["nullable"]:
                    issues.append(dict(field=field, property="nullable", expected=not spec["required"],
                                       actual=spec["nullable"]))
                storage = spec["storage"].lower().strip()
                kind = storage.split("(")[0].strip()
                types = {"integer": ("smallint", "int", "integer", "bigint", "tinyint"),
                         "boolean": ("bool", "boolean", "bit"),
                         "number": ("real", "double", "decimal", "numeric", "float"),
                         "string": ("text", "char", "varchar", "nchar", "nvarchar")}
                logical = next((k for k, values in types.items() if kind in values), None)
                if logical and logical != spec["type"]:
                    issues.append(dict(field=field, property="storage", expected=spec["type"], actual=storage))
                width = re.fullmatch(r"n?(?:var)?char\s*\(\s*(\d+)\s*\)", storage)
                if width and int(width[1]) != spec.get("max_length"):
                    issue, = difference({"max_length": spec.get("max_length")}, {"max_length": int(width[1])})
                    issues.append(dict(issue, field=field, property="storage"))
        if issues:
            desc = [f"{i['field']} {i['property']} 預期 {i['expected']!r}，實際 {i['actual']!r}"
                    + (f"（反例 {i['length']} 字）" if "length" in i else "") for i in issues]
            row.update(status="FAILED", detail="、".join(desc), counterexample=issues)
        elif row["status"] == "PASS":
            row["detail"] = f"{MODES[item['mode']]}，核對 {len(actual)} 個欄位，{item['path']} · {item['symbol']}"
    return results
