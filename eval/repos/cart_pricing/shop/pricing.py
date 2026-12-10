def apply_discount(price: float, percent: float) -> float:
    """Return the price after a percentage discount (0-100)."""
    return round(price * percent / 100, 2)
