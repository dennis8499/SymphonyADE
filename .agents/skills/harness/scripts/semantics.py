"""Derive candidates from source text and contracts independently of the model."""
from __future__ import annotations

import re
from collections import defaultdict
import source_units

from reconcile import equal, read_json, require, scenarios, text
from report import digest, encode

# Values are bounded examples, never inferred business decisions.
EVENTS = {
    "access": (r"未授權|越權|權限|forbidden|unauthori[sz]ed", "未授權且輸入錯誤", [False, ""], [True, ""]),
    "transaction": (r"回滾|回滚|rollback|原子性", "寫入後失敗", ["write","fail"], ["write","commit"]),
    "retry": (r"重送|重試|冪等|重複扣|retr(?:y|ies)|idempoten", "同一交易重送", ["T1","T1"], ["T1","T2"]),
    "concurrency": (r"並行|併發|並發|同時|concurren", "兩筆交錯與依序完成",
                    ["read1","read2","write1","write2"], ["read1","write1","read2","write2"]),
    "effect": (r"通知|寄信|副作用|notification|notify", "失敗時的通知次數", ["reject","count"], ["success","count"]),
    "state": (r"狀態|已出貨|已取消|transition", "非法轉換及重複操作", ["done","submit"], ["new","submit"]),
    "compat": (r"相容|舊版|維持原有|compatib", "新舊行為對照", ["new","same input"], ["old","same input"]),
    "transfer": (r"調撥|移轉|轉帳", "不足與剛好足額", [2,1,3], [3,1,3]),
}
REQUIRED = r"必填|空值|不得為空|\brequired\b|non-empty"
BLANK = r"空格|純空白|只含空白|全空白|whitespace|spaces? only"
SPLIT = re.compile(r"[。！？；;，,、\n]|(?<![a-zA-Z])(?:並且|而且|且|以及|也不得|同時不得)|\band\b", re.I)


def space_policy(request, target="", targets=()):
    """Return an explicit policy, a conflict, or None for an unresolved policy."""
    negative = (r"不(?:接受|允許|合法|有效|予接受)|拒絕|不(?:可|得|能|應(?:該)?|該)(?:以)?(?:接受|允許|為)?|無效|算空值|視為空值|視同空值|"
                r"\b(?:reject(?:ed|s)?|invalid|disallow(?:ed|s)?|not\s+(?:valid|allowed|accepted|acceptable)"
                r"|not\s+(?:accept|allow)|(?:cannot|can['’]t|doesn['’]t)\s+(?:be\s+)?(?:accept(?:ed)?|allow(?:ed)?|valid))\b")
    positive = r"允許|接受|合法|有效|保留原文|\b(?:accept(?:ed|s|able)?|valid|allowed)\b"
    uncertain = (r"未(?:說|寫|定|明|確認)|沒(?:說|寫|有規定)|是否|如何|怎麼|待決|待確認|不清楚|[嗎麼]"
                 r"|不(?:可|得|能|允許)(?:以)?(?:拒絕|禁止|不接受)"
                 r"|\b(?:whether|undecided|unspecified|not\s+(?:invalid|reject(?:ed)?|disallowed))\b"
                 r"|^\s*(?:is|are|can|may|should|do|does)\b")
    names = {t: t.partition("/")[2] for t in targets if "/" in t}
    found = set()
    for sentence in re.split(r"(?<=[。;；！？?\n])|(?<=\.)\s+", request):
        # Keep question marks until the entire sentence has been classified.
        if re.search(r"[？?]", sentence):
            continue
        for clause in re.split(r"[,，]", sentence):
            if not re.search(BLANK, clause, re.I) or re.search(uncertain, clause, re.I):
                continue
            mentioned = {t for t, name in names.items() if name and re.search(
                r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", clause, re.I)}
            if target and mentioned and target not in mentioned:
                continue
            if len(mentioned) > 1:
                found.add("conflict")
                continue
            rejected = bool(re.search(negative, clause, re.I))
            accepted = bool(re.search(positive, re.sub(negative, " ", clause, flags=re.I), re.I))
            if rejected:
                found.add("reject")
            if accepted:
                found.add("accept")
    if len(found) > 1 or "conflict" in found:
        return "conflict"
    return next(iter(found), None)


def space_rule(request, target="", targets=()):
    policy = space_policy(request, target, targets)
    return policy if policy in ("accept", "reject") else None


def fragments(request):
    """Give repeated phrases their own offsets. Keep the original request unmodified."""
    start = 0
    for match in SPLIT.finditer(request):
        end = match.start()
        if request[start:end].strip(" \r\n\t|"):
            yield start,end,request[start:end]
        start = end if match.group() in ("也不得","同時不得") else match.end()
    if request[start:].strip(" \r\n\t|"):
        yield start,len(request),request[start:]


def candidates(request, ledger):
    found = {}
    def add(kind, label, value, control, target=""):
        key = (kind,target)
        if key not in found:
            found[key] = dict(id=f"PROBE-{len(found)+1:02}",kind=kind,target=target,
                              reason=label,input=value,control=control)
    fields = [(ac["id"]+"/"+f["name"], f) for ac in ledger.get("acceptance",[])
              for f in ac.get("contracts",[])]
    if not fields and re.search(REQUIRED+"|"+BLANK,request,re.I):
        fields.append(("",dict(type="string",required=True)))
    for name,f in fields:
        if f.get("required"):
            add("missing","缺少欄位",{},{"value":"林"},name)
            add("null","明確的 null",None,"林",name)
        if f["type"]=="string":
            if f.get("required") or f.get("min_length",0)>0 or re.search(BLANK,request,re.I):
                add("empty","空字串","","林",name)
                add("space","只有半形空格"," ","林",name)
                add("wide","只有全形空格","　","林",name)
                add("trim","首尾空格"," 林 ","林",name)
            for prop in ("min_length","max_length"):
                if prop in f:
                    n = f[prop]
                    add(prop,"長度邊界與相鄰值",[i for i in (n-1,n,n+1) if i>=0],n,name)
        if f["type"] in ("integer","number"):
            bounds = [f[k] for k in ("min","max") if k in f]
            points = sorted({-1,0,0.5,1} | {n+i for n in bounds for i in (-1,0,1)})
            add("range","數值上下界、零、負數及小數",points,bounds,name)
        if f.get("enum"):
            invalid = "__unknown__"
            while invalid in f["enum"]:
                invalid += "_"
            add("enum","未知列舉值",invalid,f["enum"][0],name)
    risks={c["risk"] for c in ledger.get("claims",[])}
    for kind,(pattern,reason,value,control) in EVENTS.items():
        if re.search(pattern,request,re.I) or kind in risks or kind=="effect" and "external" in risks:
            add(kind,reason,value,control)
    if not any("max_length" in f for _, f in fields):
        for number in re.findall(r"(?:最多|上限|至多|最多可輸入|maxlength\s*=)\s*['\"]?(\d{1,9})",request,re.I):
            n=int(number)
            add("max_length","原文上界",[max(0,n-1),n,n+1],n,str(n))
    return list(found.values())


def validate(ledger, used):
    """Validate types before IDs participate in the review index or evidence."""
    for section,pattern in (("rules","RULE-"),("probes","PROBE-"),("questions","(?:Q|A)-"),("decisions","DEC-")):
        rows=ledger.get(section)
        require(isinstance(rows,list), f"{section} 須為結構化清單")
        for item in rows:
            require(isinstance(item,dict),f"{section} 項目須為物件")
            key=item.get("id")
            require(text(key) and re.fullmatch(pattern+r"[\w.-]+",key) and key not in used,
                    f"{section} 缺少編號或重複 {key}")
            used.add(key)
            def need(*names):
                for name in names:
                    require(text(item.get(name)), f"{key} 缺少 {name}")
            if section=="rules":
                need("source","quote","when","then","forbidden")
                names=item.get("claims")
                require(isinstance(names,list) and names and all(map(text,names)),f"{key} 缺少承諾")
            elif section=="probes":
                need("kind")
                if "target" in item:
                    require(isinstance(item["target"],str),f"{key} 探索欄位格式有誤")
                if "cases" in item:
                    require(isinstance(item["cases"],list) and all(map(text,item["cases"])),f"{key} 案例清單有誤")
                targets=set(item) & {"rule","question","excluded"}
                require(len(targets)==1,f"{key} 指定一種探索處置")
                need(*targets)
                if "rule" in item:
                    need("case")
            elif section=="questions":
                require(not key.startswith("Q-UL-"), "詞彙題由系統依當版定義產生")
                need("prompt","source","scenario","observed","impact")
                if key.startswith("Q-"):
                    opts=item.get("options")
                    require(isinstance(opts,dict) and len(opts)>=2 and all(map(text,opts.values()))
                            and len(set(opts.values()))==len(opts) and item.get("recommend") in opts,
                            f"{key} 請列出可區分的選項與建議")
                    need("reason")
                    expectations=item.get("expectations",{})
                    require(isinstance(expectations,dict) and (not expectations or set(expectations)==set(opts)),
                            f"{key} 每個選項都需要對應預期")
            else:
                need("kind","text","source","reason")
                require(item["kind"] in ("behavior","scope","evidence"),f"{key} 決議類型無效")
                if item["kind"]=="behavior":
                    need("rule","case")
                    require("expect" in item, f"{key} 須固定核定結果")
    ids={q["id"] for q in ledger["questions"]}
    for q in ledger["questions"]:
        deps=q.get("depends",[])
        require(isinstance(deps,list) and all(x in ids and x!=q["id"] for x in deps),f"{q['id']} 相依題無效")
    while ids:
        ready={q["id"] for q in ledger["questions"] if q["id"] in ids and not ids.intersection(q.get("depends",[]))}
        require(ready,"問題相依有循環")
        ids-=ready


def _coverage(plan,ledger,rules,claims,gaps):
    sources={r["id"]:r for r in plan.get("source_map",[])}
    known={d["id"] for d in ledger["decisions"]}
    spans=defaultdict(list)
    for key,r in rules.items():
        src=r["source"]
        ids=set(r["claims"])
        if not ids<=claims.keys():
            gaps.append(f"{key} 未知承諾 {sorted(ids-claims.keys())}")
        if src in sources:
            row=sources[src]
            quote=r["quote"]
            start=r.get("offset",row["quote"].find(quote))
            if not isinstance(start,int) or start<0 or not row["quote"].startswith(quote,start):
                gaps.append(f"{key} 原文片段不存在")
            else:
                spans[src].append((start,start+len(quote),key))
            if not any(set(claims[k]["req"]).intersection(row.get("req",[])) for k in ids & claims.keys()):
                gaps.append(f"{key} 與原話的需求無關")
        elif src not in ledger["sources"] and src not in known:
            gaps.append(f"{key} 來源不存在 {src}")
    linked={c for rule in rules.values() for c in rule["claims"]}
    for k in sorted(claims.keys()-linked):
        gaps.append(f"{k} 缺少 RULE")
    for key,row in sources.items():
        if "req" not in row:
            continue
        attached={c for _,_,k in spans[key] for c in rules[k]["claims"]}
        mapped={req for c in attached & claims.keys() for req in claims[c]["req"]}
        if not set(row["req"])<=mapped:
            gaps.append(f"{key} 尚有未連結規則的需求")
        for begin,end,part in fragments(row["quote"]):
            if not any(a<=begin and end<=b for a,b,_ in spans[key]):
                gaps.append(f"{key} 缺少逐句規則「{part}」")
    return sources


def _decision_gaps(plan,ledger,rules,claims,cases,acs,gaps,checks):
    faults={f["id"]:(f,c) for c in plan.get("checks",[]) for f in c.get("faults",[])}
    killed={r["id"]:r.get("killed_by",[]) for r in checks or [] if r["engine"]=="mutation" and r["status"]=="PASS"}
    for d in ledger["decisions"]:
        key=d["id"]
        if d["kind"]!="behavior":
            continue
        rule=rules.get(d["rule"])
        name=d["case"]
        case=cases.get(name)
        links=[claims[c] for c in (rule or {}).get("claims",[]) if c in claims and name in claims[c]["cases"]]
        if not case or not links:
            gaps.append(f"{key} 缺少同一規則的固定回歸案例 {name}")
            continue
        ac=acs[name]
        actual=case.get("expect",ac["then"])
        if not equal(d["expect"],actual) or not equal(d.get("args"),case.get("args")):
            gaps.append(f"{key} 核定輸入或結果與 {name} 不符")
        if "check" in ac:
            mut=d.get("mutation")
            if mut not in {m["id"] for m in ac["mutations"]} or (
                    checks is not None and mut in killed and name not in killed[mut]):
                gaps.append(f"{key} 須由 {name} 辨認同一驗收的錯誤版本")
        # An explicit accept/reject decision on an HTTP tuple must agree with
        # the observable response and write count, even if the oracle was edited.
        if d.get("outcome") in ("accept","reject") and isinstance(actual,list) and len(actual)>=2:
            status,writes=actual[:2]
            if type(status) is int and 100<=status<600:
                if not (200<=status<300 if d["outcome"]=="accept" else status>=400 and writes==0):
                    gaps.append(f"{key} 接受或拒絕的決議與回應及異動數不符")
        critical={c["id"] for c in links if c["risk"]!="standard"}
        if critical:
            f,check=faults.get(d.get("fault"),({},{}))
            if f.get("claim") not in critical or f.get("test") not in check.get("case_tests",{}).get(name,[]):
                gaps.append(f"{key} 缺少 {name} 對應的關鍵產品反例")


def inspect(plan,ledger,checks=None):
    """Only read data. A pending business choice never supplies its own oracle."""
    rules={r["id"]:r for r in ledger["rules"]}
    claims={c["id"]:c for c in ledger["claims"]}
    cases={c["id"]:c for ac in ledger["acceptance"] for c in scenarios(ac)}
    acs={c["id"]:ac for ac in ledger["acceptance"] for c in scenarios(ac)}
    gaps=[]
    gaps.extend(f"{key} {detail}" for _,key,detail in source_units.issues(plan,ledger))
    sources=_coverage(plan,ledger,rules,claims,gaps)
    _decision_gaps(plan,ledger,rules,claims,cases,acs,gaps,checks)
    decisions={d["id"]:d for d in ledger["decisions"]}
    questions={q["id"]:q for q in ledger["questions"]}
    by_kind={}
    probes=[]
    for p in ledger["probes"]:
        key=p["id"]
        kind=p["kind"]
        token=(kind,p.get("target",""))
        if token in by_kind:
            gaps.append(f"{key} 探索項目重複 {token}")
        by_kind[token]=p
        if "excluded" in p:
            if decisions.get(p["excluded"],{}).get("kind")!="scope":
                gaps.append(f"{key} 排除缺少範圍決議")
        elif "question" in p:
            if p["question"] not in questions:
                gaps.append(f"{key} 待決問題不存在")
        else:
            rule=rules.get(p["rule"],{})
            case=cases.get(p["case"])
            links={i for c in rule.get("claims",[]) if c in claims for i in claims[c]["cases"]}
            if not case or p["case"] not in links:
                gaps.append(f"{key} 缺少規則及固定案例")
                continue
            control=cases.get(p["control"]) if isinstance(p.get("control"),str) else None
            if "control" in p and (not control or equal(case.get("args"),control.get("args"))):
                gaps.append(f"{key} 無法區分探索輸入及控制組")
            if kind in ("space","wide","trim","retry","concurrency") and "args" in case and not control:
                gaps.append(f"{key} 缺少控制組")
            if p.get("target") and "/" in p["target"] and acs[p["case"]]["id"]!=p["target"].split("/",1)[0]:
                gaps.append(f"{key} 案例不屬於探索欄位")
            if "args" in case and kind in ("space","wide","trim","empty","null"):
                value={"space":" ","wide":"　","trim":" 林 ","empty":"","null":None}[kind]
                idx=p.get("arg",-1)
                args=case["args"]
                if type(idx)!=int or not -len(args)<=idx<len(args) or not equal(args[idx],value):
                    gaps.append(f"{key} 模型未保留可區分的原始輸入 {value!r}")
                elif control and kind in ("space","wide","trim"):
                    other=control.get("args",[])
                    visible=other[idx] if len(other)==len(args) else None
                    expected=list(args)
                    expected[idx]=visible
                    if (not isinstance(visible,str) or len(visible)!=1 or not visible.strip()
                            or kind=="trim" and visible!=value.strip() or not equal(other,expected)):
                        gaps.append(f"{key} 須保留其他參數，對照同一欄位的可見名稱")
            if kind=="effect":
                selected={c for c in rule.get("claims",[]) if c in claims and p["case"] in claims[c]["cases"]}
                terms=EVENTS["effect"][0]
                evidence=[a["observe"] for check in plan.get("checks",[]) for a in check.get("assertions",[])
                          if selected.intersection(a["claims"]) and any(n in a["tests"] for n in
                              check.get("case_tests",{}).get(p["case"],[p["case"]]))]
                if not any(re.search(terms,claims[c]["method"],re.I) for c in selected) or not any(
                        re.search(terms,value,re.I) for value in evidence):
                    gaps.append(f"{key} 通知需有專屬承諾及可定位的通知觀測")
            if control and kind in ("space","wide","trim","retry","concurrency"):
                if acs[p["control"]] is not acs[p["case"]] or equal(case.get("expect"),control.get("expect")) and kind in ("retry","concurrency") and p.get("distinct"):
                    gaps.append(f"{key} 控制組未辨認必要差異")
            for name in p.get("cases",[]):
                if name not in cases or name not in links:
                    gaps.append(f"{key} 未知案例 {name}")
            probes.append(dict(id=key,kind=kind,case=p["case"],args=case.get("args"),
                               control=p.get("control"),expect=case.get("expect",acs[p["case"]]["then"])))
    if checks is not None:
        fixed={k:v for row in checks if row["engine"]=="hypothesis" and row["status"]=="PASS"
               for k,v in row.get("fixed",{}).items()}
        passed={row["id"] for row in checks if row["engine"]=="hypothesis" and row["status"]=="PASS"}
        for name,ac in acs.items():
            if ac["id"] in passed and (name not in fixed or not isinstance(fixed[name],dict)
                    or not isinstance(fixed[name].get("args"),list) or "actual" not in fixed[name]
                    or not equal(fixed[name]["actual"],cases[name]["expect"])):
                gaps.append(f"{name} 缺少與預期相符的固定模型觀測")
        for probe in probes:
            name,other=probe["case"],probe.get("control")
            if isinstance(fixed.get(name),dict) and {"actual","args"}<=fixed[name].keys():
                probe["model"]=fixed[name]
                if not equal(probe["expect"],fixed[name]["actual"]):
                    gaps.append(f"{name} 模型觀測與預期不符")
                if isinstance(other,str) and isinstance(fixed.get(other),dict) and equal(fixed[name]["args"], fixed[other].get("args")) and (
                        not equal(probe["expect"],cases[other]["expect"]) or probe["kind"] in ("space","wide","retry")):
                    gaps.append(f"{name} 與 {other} 模型參數無法區分")
    needed=candidates(plan["request"],ledger)
    space_targets=[item["target"] for item in needed if item["kind"]=="space"]
    missing=[]
    for item in needed:
        kind=item["kind"]
        p=by_kind.get((kind,item["target"]))
        if not p:
            missing.append(item)
        elif kind=="space" and (policy:=space_rule(plan["request"],item["target"],space_targets)):
            if "rule" not in p:
                gaps.append(f"{p['id']} 原文明定空格規則，須直接核對案例")
            else:
                value=cases.get(p["case"],{}).get("expect")
                if isinstance(value,list) and len(value)>=2 and type(value[0]) is int and 100<=value[0]<600:
                    if not (200<=value[0]<300 if policy=="accept" else value[0]>=400 and value[1]==0):
                        gaps.append(f"{p['id']} 空格規則與預期回應或寫入次數不符")
        elif "rule" in p and kind in ("range","min_length","max_length","enum") and p["case"] in cases:
            if "args" not in cases[p["case"]]:
                continue
            observed=[]
            for name in [p["case"],*p.get("cases",[])]:
                args=cases.get(name,{}).get("args",[])
                idx=p.get("arg",-1)
                if type(idx)==int and -len(args)<=idx<len(args):
                    value=args[idx]
                    if kind.endswith("_length") and isinstance(value,str):
                        observed.append(len(value))
                    elif kind in ("range","enum"):
                        observed.append(value)
            required=item["input"] if kind!="enum" else [item["input"],item["control"]]
            if not all(any(equal(n,k) for k in observed) for n in required):
                gaps.append(f"{p['id']} 實際案例缺少必要邊界 {required}")
    return dict(gaps=gaps,probes=probes,candidates=needed,missing=missing,
                fragments=[dict(start=i,end=j,quote=part) for i,j,part in fragments(plan["request"])])


def decision_evidence(work, ledger):
    """Published answers and imported business evidence are local, versioned inputs."""
    issues=[]
    decisions={d["id"]:d for d in ledger["decisions"]}
    cache={}

    def content(source):
        if source not in cache:
            path=(work/source).resolve()
            try:
                cache[source]=path.read_text("utf-8-sig") if path.is_relative_to(work.parents[2]) else ""
            except (OSError, UnicodeError):
                cache[source]=""
        return cache[source]

    for rule in ledger["rules"]:
        src=rule["source"]
        if src in ledger["sources"] and rule["quote"] not in content(src):
            issues.append(f"{rule['id']} 契約引文與來源不符")
        if src in decisions and rule["quote"] not in decisions[src]["text"]:
            issues.append(f"{rule['id']} 引文與決議不符")
    for d in ledger["decisions"]:
        if d.get("question"):
            continue
        source=d["source"]
        if source not in ledger["sources"] or not text(d.get("quote")):
            issues.append(f"{d['id']} 決議須有可定位的引文或回答")
        elif d["quote"] not in content(source):
            issues.append(f"{d['id']} 決議引文與來源不符")
    return issues
