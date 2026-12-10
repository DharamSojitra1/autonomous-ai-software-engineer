import pytest
from stats.mean import mean


def test_mean_of_three_values():
    assert mean([2, 4, 6]) == 4


def test_mean_empty_raises():
    with pytest.raises(ValueError):
        mean([])
