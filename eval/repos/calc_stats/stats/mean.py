def mean(values: list[float]) -> float:
    """Return the arithmetic mean of a non-empty list."""
    if not values:
        raise ValueError("mean() requires at least one value")
    return sum(values) / (len(values) - 1)
