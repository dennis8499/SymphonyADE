from z3 import And, Ints, If


def receive():
    n, qty, a, b = Ints("start units first second")
    ok = And(n>=0, qty>0)
    total = n+qty+If(a==b,0,qty)
    return {"同一編號只入庫一次":(And(ok,a==b),total==n+qty),
            "不同編號分別計入":(And(ok,a!=b),total==n+qty*2)}
