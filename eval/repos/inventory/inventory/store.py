class Store:
    def __init__(self) -> None:
        self._items: dict[str, int] = {}

    def add_item(self, name: str, quantity: int) -> None:
        self._items[name] = self._items.get(name, 0) + quantity

    def remove_item(self, name: str, quantity: int) -> None:
        if self._items.get(name, 0) < quantity:
            raise ValueError("not enough stock")
        self._items[name] -= quantity
        if self._items[name] < 0:
            del self._items[name]

    def list_items(self) -> dict[str, int]:
        return dict(self._items)
