"""Synthetic warehouse behavior. No external dependencies."""


def receive(initial, units, first, second):
    stock, writes = initial, 0
    for reference in (first, second):
        stock += units
        writes += 1
    return [stock, writes]


def update(old, value, allowed, failure):
    if not allowed or failure:
        return [old, 0]
    return [value, 1]
