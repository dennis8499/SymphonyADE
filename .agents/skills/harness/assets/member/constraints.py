from model import design
from z3 import And, If, Int, Not


def update():
    member, n = Int("member"), Int("length")
    allowed = member > 0
    checks = {}
    for layer, items in design.items():
        field = items[0]["fields"][0]
        permitted = And(n >= field["min_length"], n <= field["max_length"])
        checks[layer] = (n >= -3, permitted == And(n >= 1, n <= 100))
        checks[layer+"拒絕缺值"] = (And(n >= -3, n <= 0), Not(permitted))
    permitted = n <= design["backend"][0]["fields"][0]["max_length"]
    permitted = And(permitted, n > 0)
    writes = If(And(allowed, permitted), 1, 0)
    checks["拒絕不寫入"] = (And(n >= -3, member == 0), writes == 0)
    checks["本人才可修改"] = (And(member == 2, n == 51), If(writes == 1, member, 0) == 2)
    checks["上界可寫"] = (And(n == 100, allowed), writes == 1)
    checks["超長不寫"] = (And(n > 100, allowed), writes == 0)
    blank = Int("blank")
    saved = If(And(allowed, permitted, blank==0), 1, 0)
    checks["空格不寫入"] = (And(member==1, n==1, blank==1), saved==0)
    checks["同長有效字"] = (And(member==1, n==1, blank==0), saved==1)
    return checks


def rollback():
    original, proposed, failure = Int("old"), Int("proposed"), Int("failure")
    result = If(failure == 1, original, proposed)
    return {"回滾保留舊值": (And(failure == 1, original != proposed), result == original),
            "提交保留新值": (failure == 0, result == proposed)}
