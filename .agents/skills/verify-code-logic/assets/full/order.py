def discount(amount: int, member: bool):
    if amount > 99 and member:
        return amount - 9
    return amount


def checkout(amount: int, member: bool):
    return discount(amount, member)
