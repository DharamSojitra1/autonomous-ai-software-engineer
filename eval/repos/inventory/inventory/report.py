from inventory.store import Store


def total_units(store: Store) -> int:
    return sum(store.list_items().values())
