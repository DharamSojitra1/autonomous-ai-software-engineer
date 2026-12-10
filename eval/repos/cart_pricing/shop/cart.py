from shop.pricing import apply_discount


def cart_total(prices: list[float], discount_percent: float = 0) -> float:
    return round(sum(apply_discount(p, discount_percent) for p in prices), 2)
