from shop.cart import cart_total
from shop.pricing import apply_discount


def test_twenty_percent_off():
    assert apply_discount(100, 20) == 80


def test_cart_total_with_discount():
    assert cart_total([50, 50], 10) == 90
