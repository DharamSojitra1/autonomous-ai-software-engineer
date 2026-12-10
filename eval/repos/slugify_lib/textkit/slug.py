import re


def slugify(title: str) -> str:
    """Convert a title into a lowercase, hyphen-separated URL slug."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", title.strip())
    return cleaned.strip("-")
