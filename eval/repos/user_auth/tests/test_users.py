from auth.users import UserRegistry


def test_lookup_is_case_insensitive():
    registry = UserRegistry()
    registry.register('alice@example.com', 'Alice')
    assert registry.find_by_email('Alice@Example.com') == 'Alice'


def test_lookup_exact():
    registry = UserRegistry()
    registry.register('bob@example.com', 'Bob')
    assert registry.find_by_email('bob@example.com') == 'Bob'
