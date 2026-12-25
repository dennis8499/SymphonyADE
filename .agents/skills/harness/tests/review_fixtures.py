"""Synthetic evidence for disposable lifecycle tests only."""
from delivery import journal, last


def synthetic_notes(work, keys, subject=None):
    events = journal(work) if subject else []
    from reconcile import read_json
    import json
    from architecture import review_sources
    plan = read_json(work/"plan.json")
    sources = review_sources(plan, read_json(work/"scenarios.json")) if "ARCH-CASES" in keys and plan.get("architecture") else {}
    owners = {f["id"]: c["id"] for c in plan["checks"] for f in c.get("faults", [])}
    notes = {}
    for index, key in enumerate(sorted(keys)):
        event = last(events, "check", check=owners.get(key,key), subject=subject)
        path = event["proof"] if event else (
            "plan.json" if key.startswith(("SRC-", "TASK-", "TEST-")) else "verification/ledger.json")
        content = (work/path).read_text("utf-8-sig")
        marker = '"result"' if event else '"request"' if path == "plan.json" else '"goal"'
        quote = next(line.strip() for line in content.splitlines() if marker in line)
        if key in sources:
            path, values = sources[key]
            quote = json.dumps(values[0],ensure_ascii=False)
        notes[key] = dict(judgment=f"合成觀測 {index} 僅供流程測試", evidence=dict(file=path, quote=quote))
        if subject and key.startswith("CLAIM-"):
            notes[key].update(assertions="測試用合成斷言 "+key,implementation="測試用合成差異 "+key)
    return notes


def example_map(work, state):
    """Fixed observations for the disposable transfer, retry and member products."""
    from reconcile import read_json
    from claims import evidence_links
    from code_map import template
    plan = read_json(work/"plan.json")
    ledger = read_json(work/"verification/ledger.json")
    result = template(plan, ledger, state["lint"])
    elements, links = result["elements"], result["links"]
    check = plan["checks"][0]
    if "FE-1" in elements:
        elements["FE-1"].update(detail="displayName 必填，上限 100 字。表單序列化後提交。")
        elements["BE-1"].update(detail="update_profile(db, member_id, form) 先判定身分與名稱，再更新本人，回傳狀態和名稱或錯誤碼。")
        elements["DB-1"].update(line=3,detail="members.display_name 為非空 VARCHAR(100)，以 CHECK 限制長度與純空格輸入。")
        repo = work.parents[2]/plan["repos"][0]["path"]
        for n,(a,b,file,anchor,claim,test,reason) in enumerate((
            ("ACT-1","FE-1","profile.html","displayName",7,"test_form","以必填名稱輸入框收集顯示名稱"),
            ("FE-1","BE-1","profile.html","/me/profile",7,"test_form","表單宣告 POST /me/profile，處理器讀取同名欄位"),
            ("BE-1","DB-1","member.py","UPDATE members",4,"test_api_CASE-04","以會員主鍵寫入，100 字原文可完整讀回")),1):
            line = next(i for i,s in enumerate((repo/file).read_text("utf8").splitlines(),1) if anchor in s)
            links[f"LINK-{n}"].update(source=a,target=b,line=line,anchor=anchor,check=check["id"],case="CASE-04",
                                     test="accept_profile.Product."+test,claim=f"CLAIM-{claim}",judgment=reason)
    else:
        row = elements["BE-1"]
        row["detail"] = ("receive(start, units, first, second) 傳回入庫後餘額和寫入次數。"
                         if row["symbol"] == "receive" else "transfer(a, b, n) 計算兩倉餘額並一次回傳。")
        claim,case,test,_ = next(evidence_links(check))
        links["LINK-1"].update(source="ACT-1",target="BE-1",line=row["line"],anchor=row["symbol"],
                               check=check["id"],case=case,test=test,claim=claim,judgment="核對庫存公開函式的呼叫與回傳值")
    return result


def member_changes(info):
    mapping = {"member.py":("BE-1", [1,2,3,4,5,6]),"schema.sql":("DB-1",[8]),"profile.html":("FE-1",[7])}
    result = {}
    for key,h in info["change_inventory"].items():
        row = dict(tasks=h["tasks"],reason="範例合成測試 "+key,impact="測試會員影響 "+key)
        if h["path"]=="test_current.py":
            n = {16:7,19:1,25:8}[h["new"][0]]
            row.update(kind="test",claims=["CLAIM-"+str(n)],cases=["CASE-05" if n==8 else "CASE-04"])
        else:
            d,cs = mapping[h["path"]]
            row.update(kind="behavior",designs=[d],claims=["CLAIM-"+str(i) for i in cs])
        result[key] = row
    return result


def question(prompt, key="Q-01"):
    return dict(id=key,prompt=prompt,source="request.json",scenario="合成對照情境",
                observed="模擬兩種結果",impact="會改變驗收",options={"A":"第一種結果","B":"第二種結果"},
                recommend="A",reason="測試決議")


def scope(text, n=1):
    return dict(id=f"DEC-{n}",kind="scope",text=text,reason="合成測試決議",
                source="request.json",quote='"request"')


def member_solution(filename, raw):
    raw=raw.replace(b"50", b"100").replace(b"51", b"101")
    if filename=="member.py":
        raw=raw.replace(b"len(name) <= 100:", 'len(name) <= 100 or not name.strip(" 　"):'.encode())
    if filename=="schema.sql":
        raw=raw.replace(b"BETWEEN 1 AND 100)", "BETWEEN 1 AND 100) CHECK (length(trim(display_name, ' 　'))>0)".encode())
    return raw
