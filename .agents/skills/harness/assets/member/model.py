"""The candidate reads limits from the proposed design. Expectations are independent."""
from pathlib import Path
import json

design = json.loads(Path(__file__).with_name("ledger.json").read_text("utf-8-sig"))["development"]
LIMIT = design["backend"][0]["fields"][0]["max_length"]


def encode_update(member, name):
    """Only the model receives this projection. The oracle and product receive raw data."""
    if not isinstance(name, str):
        return member, -1, False
    return member, len(name), not name.strip(" 　")


def update(member: int, length: int, blank: bool) -> list[int]:
    """
    pre: 0 <= member <= 2 and length >= -1
    post: __return__[0] == (403 if member == 0 else (200 if 1 <= length <= 100 and not blank else 422))
    post: __return__[1:] == ([1, member, length] if member and 1 <= length <= 100 and not blank else [0, 0, 0])
    """
    if not member:
        return [403, 0, 0, 0]
    if blank or not 1 <= length <= LIMIT:
        return [422, 0, 0, 0]
    return [200, 1, member, length]


def rollback(original: int, proposed: int, failed: bool) -> int:
    """
    post: __return__ == (original if failed else proposed)
    """
    return original if failed else proposed
