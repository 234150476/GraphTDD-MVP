import pytest

from calculator import average


def test_average_of_three_values() -> None:
    assert average([2, 4, 6]) == pytest.approx(4.0)


def test_average_of_one_value() -> None:
    assert average([8]) == pytest.approx(8.0)
