import pytest

from docs.model import Share


def test_a_share_names_a_user_or_a_group():
    assert Share(user="ana").group is None
    assert Share(group="eng").user is None


def test_a_share_naming_both_or_neither_is_refused():
    with pytest.raises(ValueError):
        Share(user="ana", group="eng")
    with pytest.raises(ValueError):
        Share()
