from decimal import ROUND_HALF_UP, Decimal


def format_chance(percent: float | Decimal) -> str:
    rounded = Decimal(str(percent)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return str(rounded).replace(".", ",")
