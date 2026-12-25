from model import update as candidate, encode_update


def update(member,name):
    return candidate(*encode_update(member,name))


def size(name):
    return len(name) if isinstance(name, str) else -1


def old_column(member, name):
    return [422, 0, 0, 0] if member and size(name)>50 else update(member,name)


def reject_exact(member, name):
    return [422, 0, 0, 0] if member and size(name)==100 else update(member,name)


def write_denied(member, name):
    return [403, 1, 1, size(name)] if not member and 1<=size(name)<=100 else update(member,name)


def accept_empty(member, name):
    return [200, 1, member, 0] if member and name=="" else update(member,name)


def truncate(member, name):
    return update(member,name[:100] if isinstance(name,str) else name)


def coerce(member, name):
    return update(member,str(name))


def wrong_member(member, name):
    return update(1 if member else 0,name)


def validate_first(member, name):
    return [422, 0, 0, 0] if not 1<=size(name)<=100 else update(member,name)


def truncate_valid(member, name):
    return update(member,name[:50] if 50<size(name)<=100 else name)


def commit_on_failure(original, proposed, failed):
    return proposed


def accept_blank(member, name):
    if member and 1<=size(name)<=100:
        return [200,1,member,len(name)]
    return update(member,name)
