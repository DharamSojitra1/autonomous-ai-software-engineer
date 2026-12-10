import os


def parse_bool(value: str) -> bool:
    return bool(value)


def get_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else parse_bool(raw)
