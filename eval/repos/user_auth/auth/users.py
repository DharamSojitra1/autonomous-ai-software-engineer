class UserRegistry:
    def __init__(self) -> None:
        self._users: dict[str, str] = {}

    def register(self, email: str, name: str) -> None:
        self._users[email.strip().lower()] = name

    def find_by_email(self, email: str) -> str | None:
        return self._users.get(email)
