"""Plausible single mistakes in the transfer contract, never imported into model.py."""
from model import transfer


def reject_exact(a, b, n):
    return [a, b] if a == n else transfer(a, b, n)


def move_partial(a, b, n):
    return [0, a + b] if a < n else transfer(a, b, n)


def skip_empty(a, b, n):
    return [a, b] if b == 0 else transfer(a, b, n)


def skip_one(a, b, n):
    return [a, b] if n == 1 else transfer(a, b, n)
