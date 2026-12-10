def count_words(text: str) -> int:
    return len(text.split(" "))


def count_lines(text: str) -> int:
    return len(text.splitlines())
