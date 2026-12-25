def receive(start, units, first, second):
    seen = set()
    balance = start
    for tx in (first, second):
        if tx in seen:
            continue
        seen.add(tx)
        balance += units
    return [balance, len(seen)]
