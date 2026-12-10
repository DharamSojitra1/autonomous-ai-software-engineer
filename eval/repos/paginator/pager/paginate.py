def total_pages(total_items: int, per_page: int) -> int:
    if per_page <= 0:
        raise ValueError("per_page must be positive")
    return total_items // per_page


def page(items: list, number: int, per_page: int) -> list:
    start = (number - 1) * per_page
    return items[start : start + per_page]
