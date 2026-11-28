from decimal import Decimal


def forecast(
    sectors, users, sponsors, price, conversion, attempts, star_cost, acquisition, fees
):
    total = sum(p["weight"] for p in sectors)
    bonus = sum(
        p["weight"] * p.get("amount", 1) for p in sectors if p["kind"] == "bonus"
    )
    if bonus >= total:
        raise ValueError("Повторные попытки образуют неограниченную серию")
    gift = sum(p["weight"] * p.get("price", 0) for p in sectors if p["kind"] == "gift")
    expected = Decimal(gift) * star_cost / (total - bonus)
    revenue = users * sponsors * price * conversion
    expenses = users * (attempts * expected + acquisition) + revenue * fees
    return dict(
        revenue=revenue,
        direct_cost=expenses,
        expected_cost=expected,
        profit=revenue - expenses,
        margin=(revenue - expenses) * 100 / revenue if revenue else None,
    )
