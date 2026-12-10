from wordcount.counter import count_lines, count_words


def test_words_with_extra_spaces():
    assert count_words('hello   world') == 2


def test_empty_text_has_no_words():
    assert count_words('') == 0


def test_lines():
    assert count_lines('a\nb') == 2
