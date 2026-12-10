from dates.leap import is_leap_year
from dates.months import days_in_february


def test_regular_leap_years():
    assert is_leap_year(2024)
    assert not is_leap_year(2023)


def test_century_rules():
    assert not is_leap_year(1900)
    assert is_leap_year(2000)


def test_february_2000():
    assert days_in_february(2000) == 29
