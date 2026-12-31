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


@pytest.mark.parametrize(
    "value",
    ["../x", "..", "%2e%2e", "%252e%252e/x", "..\\x", "x%00", "x\n"],
)
def test_path_segment_rejects_dot_parts_even_with_slashes_encoded(value):
    with pytest.raises(ValueError, match="invalid path segment"):
        path_segment(value)


def test_path_segment_keeps_ordinary_values():
    assert path_segment("a/b?c") == "a%2Fb%3Fc"
    assert path_segment("50%") == "50%25"
    assert path_segment("BRK.B") == "BRK.B"
