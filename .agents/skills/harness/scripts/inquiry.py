"""Read-only discovery and explicit, revision-bound follow-up operations."""
from __future__ import annotations

import re

import glossary
import intake
import semantics
from reconcile import equal, read_json, require, text
from report import cell, digest, encode, file_hash, write
from workspace import child, fields, hash_object


def _history(work):
    path=child(work,"verification/answers.json")
    entries=read_json(path) if path.exists() else []
    require(isinstance(entries,list),"回答紀錄格式錯誤")
    previous=None
    for e in entries:
        require(e["work"]==work.name and e["previous"]==previous and
                hash_object({k:v for k,v in e.items() if k!="digest"})==e["digest"],"回答紀錄不一致")
        previous=e["digest"]
    return entries


def _question(item, key):
    field=item["target"].split("/")[-1] or "必填欄位"
    if item["kind"]=="retry":
        prompt="同一筆交易在成功後重送，是否應再次計入？"
        scenario="同一交易 T1 送出兩次，對照組為 T1 和 T2 各一次。"
        options={"A":"同一交易只計一次","B":"每次送出都計入"}
        reason="可避免網路重試造成重複異動。"
    else:
        prompt=f"{field}只有半形空格時，應視為空值嗎？"
        scenario=f"{field}分別輸入一個半形空格和「林」，兩者長度都是 1。"
        options={"A":"拒絕純空格並保留原值","B":"接受空格並保留原文"}
        reason="可避免儲存看起來完全空白的內容。"
    return dict(id=key,source=item["target"] or "request.json",prompt=prompt,scenario=scenario,
                observed="模擬對照，尚無實測結果。",impact="影響合法輸入、寫入次數及回歸驗收。",
                options=options,recommend="A",reason=reason,kind=item["kind"],target=item["target"])


ISSUED = "verification/issued-questions.json"


def _issued(work):
    path = child(work, ISSUED)
    rows = read_json(path) if path.exists() else {}
    require(isinstance(rows, dict) and all(isinstance(v, str) for v in rows.values()),
            "題號紀錄格式錯誤")
    return rows


def _identity(q):
    return hash_object([q.get("kind"), q.get("target"), q["prompt"]])


def scan(work, plan, ledger, checks=None):
    result=semantics.inspect(plan,ledger,checks)
    gaps=result["gaps"]
    gaps.extend(semantics.decision_evidence(work,ledger))
    questions={q["id"]:q for q in ledger["questions"]}
    history=_history(work)
    recorded={a["id"]:a for h in history for a in h["answers"]}
    issued = _issued(work)
    language = glossary.inspect(work, plan, ledger, history)
    gaps.extend(language["gaps"])
    for key,a in recorded.items():
        if key.startswith("Q-UL-"):
            continue
        questions.setdefault(key,a["question"])
    def matches(q,item):
        same_kind=[c for c in result["candidates"] if c["kind"]==item["kind"]]
        return q.get("kind")==item["kind"] and (q.get("target","")==item.get("target","")
                or not q.get("target") and len(same_kind)==1)
    missing=result.pop("missing")
    space_targets=[item["target"] for item in result["candidates"] if item["kind"]=="space"]
    for item in result["candidates"]:
        kind=item["kind"]
        space_policy=semantics.space_policy(plan["request"],item["target"],space_targets) if kind=="space" else None
        explicit_space=space_policy in ("accept","reject")
        bound=next((p for p in ledger["probes"] if p["kind"]==kind and p.get("target","")==item["target"]),{})
        if kind in ("space","retry") and not bound.get("excluded") and (
                kind=="space" and not explicit_space or kind=="retry" and not re.search(
                r"只[能可]?計一次|僅一次|只扣一次|不再|不得重複|只入帳一次|每次都",plan["request"])):
            backed=any(d["kind"]=="behavior" and d["rule"]==bound.get("rule") and d["case"]==bound.get("case")
                       and (space_policy!="conflict" or d.get("question") in recorded)
                       for d in ledger["decisions"])
            if not backed and not any(matches(q,item) or q["id"]==bound.get("question") for q in questions.values()):
                num=1
                while f"Q-{num:02}" in questions or f"Q-{num:02}" in issued:
                    num+=1
                identity = _identity(_question(item, ""))
                key = next((k for k,v in issued.items() if v == identity and k not in questions),
                           f"Q-{num:02}")
                questions[key]=_question(item,key)
            if not bound and any(matches(q,item) and q["id"] in recorded for q in questions.values()):
                gaps.append(f"{item['target']} 回覆尚未連結固定探索案例")
        elif item in missing and ledger["acceptance"]:
            gaps.append(f"{item['target']} 缺少探索處置「{item['reason']}」")
    valid=set()
    while True:
        added={k for k,q in questions.items() if k in recorded and recorded[k]["question"]==q
               and set(q.get("depends",[]))<=valid} - valid
        if not added:
            break
        valid.update(added)
    closed=set()
    for d in ledger["decisions"]:
        qid=d.get("question")
        if not qid:
            continue
        a=recorded.get(qid)
        if qid not in valid or d.get("choice")!=a.get("choice") or d["source"]!=a["quote"]:
            gaps.append(f"{d['id']} 缺少同題同選項的回答原文")
            continue
        if qid in closed:
            gaps.append(f"{qid} 有互斥或重複決議")
        q=a["question"]
        choice=a.get("choice")
        if qid.startswith("A-"):
            if d["kind"]!="evidence" or d.get("file") not in ledger["sources"]:
                gaps.append(f"{qid} 須引用實際補件檔案")
        else:
            if d["kind"]=="evidence" or (q.get("kind") in ("space","retry","behavior") and d["kind"]!="behavior"):
                gaps.append(f"{qid} 行為問題須建立回歸決議")
            if d["kind"]=="behavior":
                if q.get("kind") and not any(p.get("rule")==d["rule"] and p.get("case")==d["case"]
                        and (q["kind"]=="behavior" or matches(q,p)) for p in ledger["probes"]):
                    gaps.append(f"{qid} 未將原探索輸入固定為回歸案例")
                if choice in q.get("expectations",{}) and not equal(q["expectations"][choice],d["expect"]):
                    gaps.append(f"{qid} 案例與所選結果不符")
                if q.get("kind")=="space" and d.get("outcome")!={"A":"reject","B":"accept"}.get(choice):
                    gaps.append(f"{qid} 空格處置與答覆不符")
        closed.add(qid)
    for p in ledger["probes"]+plan.get("source_map",[]):
        if p.get("question") in closed:
            gaps.append(f"{p['id']} 答齊後需以規則和案例或排除決議取代待決連結")
    active=[]
    unanswered=[]
    for key,q in questions.items():
        a=recorded.get(key)
        if a and key not in valid:
            gaps.append(f"{key} 題意已變，須重新確認")
            a=None
        if key not in closed:
            active.append(q)
            if a:
                gaps.append(f"{key} 已回覆，待登錄決議及回歸證據")
            elif set(q.get("depends",[]))<=valid:
                unanswered.append(q)
    unanswered.extend(language["questions"])
    active.extend(language["questions"])
    revision=hash_object([work.name,read_json(child(work,"request.json")),plan,ledger,unanswered,
                          {p:file_hash(child(work,p)) for p in ("context.md","verification/answers.json")
                           if child(work,p).is_file()}])
    state="BLOCKED" if gaps else "WAITING_DECISION" if active else "DRAFT" if not ledger["rules"] else "CHECKED"
    if state == "CHECKED" and language["state"] == "DRAFT":
        state = "DRAFT"
    result.update(work=work.name,language=language,state=state,revision=revision,can_begin=False,
                  questions=unanswered,pending=[q["id"] for q in active],
                  answers=list(recorded.values()),decisions=ledger["decisions"],rules=ledger["rules"])
    return result


def language_status(work, ledger=None):
    if ledger is None:
        ledger = read_json(child(work,"verification/ledger.json"))
    return glossary.inspect(work, read_json(child(work,"plan.json")), ledger, _history(work))


def require_language(work, ledger=None):
    view = language_status(work, ledger)
    require(view["state"] == "READY", "統一領域語言 " + view["state"] + "　" + "、".join(glossary.blockers(view)))
    return view


def current(work):
    plan=read_json(child(work,"plan.json"))
    ledger=read_json(child(work,"verification/ledger.json"))
    semantics.validate(ledger,set())
    intake.validate(read_json(child(work,"request.json")),plan,work.parents[2])
    return scan(work,plan,ledger)


def check(work, ledger, checks):
    info=scan(work,read_json(child(work,"plan.json")),ledger,checks)
    gaps=info["gaps"]
    return dict(id="semantics",engine="semantics",status="FAILED" if gaps else "PASS",
                detail="、".join(gaps) if gaps else f"核對 {len(ledger['rules'])} 條規則，{len(info['probes'])} 組固定探索",
                gaps=gaps,language=info["language"],questions=info["questions"],pending=info["pending"],probes=info["probes"])


def render(info):
    lines=[f"# {info['work']} 需求確認單","",f"工作版本 \x60{info['revision']}\x60","",
           "可分次回答。請保留題號及原文，提供選項或補件位置。填答後仍須重驗和審查。",""]
    view = info["language"]
    lines += [f"詞彙核定 {view['confirmed']} / {view['total']}。可一次回覆多項，每題保留題號與選擇。"
              "A 核定，B 退回修正後再確認。只需回答尚未核定或已變更的項目。",""]
    lines += ["- " + cell(g) for g in glossary.blockers(view) if not g.startswith("Q-UL-")]
    lines.append("")
    for prefix,title in (("Q-UL-TERM-","業務詞彙"), ("Q-UL-ALIAS-","業務別名"), ("Q-UL-TECH-","技術名稱"),
                         ("A-","待補資料"),("Q-","待確認行為")):
        group=[q for q in info["questions"] if q["id"].startswith(prefix)
               and not (prefix == "Q-" and q["id"].startswith("Q-UL-"))]
        lines += ["## "+title,""]
        if not group:
            lines += ["無",""]
        for q in group:
            lines += [f"### {q['id']}　{cell(q['prompt'])}",""]
            scenario = "定義及適用範圍" if prefix.startswith("Q-UL-") else "重現情境"
            for key,label in (("source","依據"),("scenario",scenario),("observed","目前觀測"),("impact","影響")):
                lines.append(f"- {label}　{cell(q[key])}")
            if prefix.startswith("Q-"):
                lines += [f"- 選項 {k}　{cell(v)}" for k,v in q["options"].items()]
                lines.append(f"- 建議 {q['recommend']}　{cell(q['reason'])}")
            lines+=["- **我的回覆**　＿＿＿＿",""]
    lines+=["## 已回覆事項",""]
    for a in info["answers"]:
        lines += [f"- {a['id']}　{cell(a['question']['prompt'])}　{cell(a['quote'])}"]
    if not info["answers"]:
        lines+=["無"]
    lines+=["",f"回填後請交給 Agent，或在對話說「$harness 接續 {info['work']}」並按題號回答。",""]
    return "\n".join(lines).encode()


def follow_up(work, info):
    """Never overwrite human edits, including a partially filled answer sheet."""
    issued = _issued(work)
    for q in info["questions"]:
        if not q["id"].startswith("Q-UL-"):
            issued[q["id"]] = _identity(q)
    path=child(work,"FOLLOW-UP.md")
    body=render(info)
    data=f"<!-- harness-v6 {digest(body)} -->\n".encode()+body
    if path.exists():
        old=path.read_bytes().replace(b"\r\n",b"\n")
        header,_,before=old.partition(b"\n")
        if header!=f"<!-- harness-v6 {digest(before)} -->".encode():
            info["preserved"]=path.name
            path=child(work,"FOLLOW-UP.pending.md")
            if path.exists():
                first,_,rest=path.read_bytes().replace(b"\r\n",b"\n").partition(b"\n")
                require(first==f"<!-- harness-v6 {digest(rest)} -->".encode(),"請先合併清單中的人工編輯")
    if not path.exists() or path.read_bytes()!=data:
        write(path,data)
    if issued and issued != _issued(work):
        write(child(work, ISSUED), encode(issued))
    info["file"]=path.name
    return info


def resolve(work, filename):
    packet=read_json(child(work,filename))
    info=current(work)
    require(isinstance(packet,dict) and packet.get("work")==work.name and packet.get("revision")==info["revision"],
            "工作或問題版本不符，請核對原答覆後重讀 follow-up")
    requested=packet.get("answers")
    require(isinstance(requested,list) and requested,"缺少回答")
    open_items={q["id"]:q for q in info["questions"]}
    records=[]
    for answer in requested:
        fields(answer,"id","source","quote")
        key=answer["id"]
        q=open_items.pop(key,None)
        require(q and answer["source"] in ("reply","FOLLOW-UP.md","FOLLOW-UP.pending.md"),f"{key} 重複、相依題未解決或來源不符")
        original=answer["quote"]
        quote=original.strip()
        require("\ufffd" not in quote and not re.fullmatch(r"[?？\s]+",quote), "回答編碼異常，請以 UTF-8 重讀原文")
        require(quote.strip("_＿☑[] ") and quote.lower() not in ("x","[x]","同上","建議","待確認"),"缺少明確回覆")
        if answer["source"]!="reply":
            sheet=child(work,answer["source"]).read_text("utf-8-sig")
            block=sheet.partition("### "+key+"　")[2].split("\n##",1)[0]
            reply=block.partition("**我的回覆**")[2].strip("　 \t\r\n_＿")
            require(info["revision"] in sheet and quote==reply,"找不到同版該題的完整填答原文")
        if key.startswith("Q-"):
            choice=answer.get("choice")
            prefix=rf"(?:-\s*)?(?:{re.escape(key)}\s*[：:]?\s*)?"
            if choice == "custom" and choice not in q["options"]:
                codes = "|".join(re.escape(k) for k in q["options"])
                require(not key.startswith("Q-UL-") and q.get("kind") not in ("space","retry")
                        and quote not in q["options"].values() and len(quote) > 1
                        and not re.match(prefix+rf"(?:選擇|選|決定|採用|確認)?\s*(?:{codes})(?:\b|[、或和與])",quote)
                        and not re.search(r"^(?:不確定|待定|都可以|再看看|略過|不知道)$|[?？]$",quote),
                        f"{key} 須逐項選定原選項或修訂題意")
            else:
                require(choice in q["options"],f"{key} 選項不符")
                code=rf"(?:選擇|選|決定|採用|確認)?\s*{re.escape(choice)}"
                label=re.escape(q["options"][choice])
                if key.startswith("Q-UL-"):
                    label = rf"(?:{label}|{'核定' if choice=='A' else '退回'})"
                require(re.fullmatch(prefix+rf"(?:{code}[。.]?|(?:{code}(?:\s+|[：:、.]\s*))?{label})",quote),
                        f"{key} 引文須明確指出唯一選項或逐字填寫選項內容")
        entry = dict(id=key,source=answer["source"],choice=answer.get("choice"),quote=original,question=q)
        if key.startswith("Q-UL-"):
            entry["decision"] = dict(item=q["target"], fingerprint=q["fingerprint"],
                                     result="approved" if choice == "A" else "rejected")
        records.append(entry)
    history=_history(work)
    record=dict(work=work.name,revision=info["revision"],answers=records,
                previous=history[-1]["digest"] if history else None)
    record["digest"]=hash_object(record)
    require(current(work)["revision"]==info["revision"],"回覆期間工作有變動")
    write(child(work,"verification/answers.json"),encode(history+[record]))
    updated = current(work)
    try:
        return follow_up(work, updated)
    except (OSError, ValueError) as exc:
        # The append succeeded. Keep both human edits and never encourage a duplicate submission.
        updated["sheet_warning"] = f"回答已保存，確認單未更新。{exc}"
        return updated
