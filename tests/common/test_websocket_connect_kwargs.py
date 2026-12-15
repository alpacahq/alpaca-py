from alpaca.common._streaming import _build_websocket_connect_kwargs

PROTOCOL = {"Content-Type": "application/msgpack", "User-Agent": "sdk-agent"}


def test_defaults_to_protocol_headers_only():
    assert _build_websocket_connect_kwargs(None, PROTOCOL) == {
        "additional_headers": PROTOCOL
    }


def test_passes_other_params_through_and_does_not_mutate_input():
    params = {"ping_interval": 5, "proxy": None, "extra_headers": {"X-Test": "1"}}
    kwargs = _build_websocket_connect_kwargs(params, PROTOCOL)

    assert kwargs["ping_interval"] == 5
    assert kwargs["proxy"] is None
    assert "extra_headers" not in kwargs
    assert kwargs["additional_headers"]["X-Test"] == "1"
    assert params == {
        "ping_interval": 5,
        "proxy": None,
        "extra_headers": {"X-Test": "1"},
    }


def test_additional_headers_wins_over_legacy_extra_headers():
    kwargs = _build_websocket_connect_kwargs(
        {
            "extra_headers": {"X-Test": "legacy"},
            "additional_headers": {"X-Test": "modern"},
        },
        PROTOCOL,
    )
    assert kwargs["additional_headers"]["X-Test"] == "modern"


def test_protocol_headers_override_caller_headers():
    kwargs = _build_websocket_connect_kwargs(
        {"additional_headers": {"User-Agent": "custom", "Content-Type": "text/plain"}},
        PROTOCOL,
    )
    assert kwargs["additional_headers"] == PROTOCOL


def test_protocol_header_override_is_case_insensitive():
    """A differently cased caller header must replace, not duplicate, the SDK header."""
    kwargs = _build_websocket_connect_kwargs(
        {
            "extra_headers": {"user-agent": "custom", "X-Test": "1"},
            "additional_headers": {"CONTENT-TYPE": "text/plain"},
        },
        PROTOCOL,
    )
    assert kwargs["additional_headers"] == {**PROTOCOL, "X-Test": "1"}


def test_caller_headers_are_merged_case_insensitively():
    """additional_headers replaces a differently cased extra_headers entry, once."""
    kwargs = _build_websocket_connect_kwargs(
        {
            "extra_headers": {"X-Test": "legacy", "X-Only-Legacy": "1"},
            "additional_headers": {"x-test": "modern"},
        },
        PROTOCOL,
    )
    assert kwargs["additional_headers"] == {
        "x-test": "modern",
        "X-Only-Legacy": "1",
        **PROTOCOL,
    }


def test_duplicate_casings_within_one_source_keep_the_last():
    kwargs = _build_websocket_connect_kwargs(
        {"additional_headers": {"X-Test": "first", "x-test": "second"}},
        PROTOCOL,
    )
    assert kwargs["additional_headers"] == {"x-test": "second", **PROTOCOL}
