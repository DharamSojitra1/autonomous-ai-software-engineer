from textkit.slug import slugify


def test_slugify_lowercases_and_hyphenates():
    assert slugify('Hello World Post') == 'hello-world-post'


def test_slugify_strips_symbols():
    assert slugify('  a!!b  ') == 'a-b'
