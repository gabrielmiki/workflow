import pytest

from catalog.store import Store, UnknownAccount


def test_products_of_a_known_account():
    assert Store({"a": [1, 2]}).products("a") == [1, 2]


def test_unknown_account_raises():
    with pytest.raises(UnknownAccount):
        Store({}).products("b")
