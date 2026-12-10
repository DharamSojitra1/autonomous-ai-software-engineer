from settings.env import get_flag, parse_bool


def test_parse_bool_values():
    assert parse_bool('true') is True
    assert parse_bool('false') is False
    assert parse_bool('0') is False


def test_get_flag(monkeypatch):
    monkeypatch.setenv('DEBUG', 'false')
    assert get_flag('DEBUG') is False
