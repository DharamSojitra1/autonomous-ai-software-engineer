import pytest
from inventory.store import Store


def test_remove_all_units_drops_item():
    store = Store()
    store.add_item('apple', 3)
    store.remove_item('apple', 3)
    assert 'apple' not in store.list_items()


def test_remove_too_many_raises():
    store = Store()
    store.add_item('pear', 1)
    with pytest.raises(ValueError):
        store.remove_item('pear', 2)
