from stats.formatting import format_number


def test_format_number():
    assert format_number(3.14159) == '3.14'
