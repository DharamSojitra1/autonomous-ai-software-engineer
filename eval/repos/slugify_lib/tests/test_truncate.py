from textkit.truncate import truncate


def test_truncate():
    assert truncate('abcdefgh', 6) == 'abc...'
