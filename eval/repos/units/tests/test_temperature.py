import pytest
from convert.temperature import celsius_to_fahrenheit, fahrenheit_to_celsius


def test_boiling_point():
    assert celsius_to_fahrenheit(100) == pytest.approx(212)


def test_round_trip():
    assert fahrenheit_to_celsius(celsius_to_fahrenheit(37)) == pytest.approx(37)
