import pytest

from alpaca.common.utils import path_segment


@pytest.mark.parametrize(
    "value",
    ["", ".", "..", "BTC//USD", "/BTC", "BTC/", "/", "BTC/../USD"],
)
def test_path_segment_rejects_empty_and_dot_segments(value):
    with pytest.raises(ValueError, match="invalid path segment"):
        path_segment(value, allow_slash=True)


def test_path_segment_keeps_single_slashes_only_when_allowed():
    assert path_segment("BTC/USD", allow_slash=True) == "BTC/USD"
    # Without allow_slash every slash is encoded, so none can split the path.
    assert path_segment("BTC//USD") == "BTC%2F%2FUSD"
