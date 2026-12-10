from pager.paginate import page, total_pages


def test_total_pages_rounds_up():
    assert total_pages(11, 5) == 3


def test_exact_pages():
    assert total_pages(10, 5) == 2


def test_last_page_items():
    assert page(list(range(11)), 3, 5) == [10]
