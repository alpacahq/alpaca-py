from datetime import date, datetime, timezone
from ipaddress import IPv4Address, IPv6Address
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from alpaca.broker.enums import TransferDirection
from alpaca.broker.models.accounts import CashInterest, CashInterestProgram
from alpaca.broker.requests import (
    CreateACHTransferRequest,
    TransferIRA,
    TransferIRATaxWithholding,
    UpdatableContact,
    UpdatableTrustedContact,
    UpdateAccountRequest,
)
from alpaca.common.requests import NonEmptyRequest
from alpaca.trading.enums import AssetClass, OrderClass
from alpaca.trading.requests import GetOrdersRequest


class _NestedPayload(NonEmptyRequest):
    name: Optional[str] = None
    tags: Optional[List[Any]] = None
    meta: Optional[Dict[str, Any]] = None
    flag: Optional[bool] = None
    count: Optional[int] = None
    ratio: Optional[float] = None


class _SampleRequest(NonEmptyRequest):
    text: Optional[str] = None
    items: Optional[List[Any]] = None
    mapping: Optional[Dict[str, Any]] = None
    child: Optional[_NestedPayload] = None
    flag: Optional[bool] = None
    count: Optional[int] = None
    ratio: Optional[float] = None
    symbol_or_symbols: Optional[Union[str, List[str]]] = None
    order_class: Optional[OrderClass] = None
    asset_class: Optional[AssetClass] = None


def test_strips_top_level_empty_values():
    req = _SampleRequest(
        text="",
        items=[],
        mapping={},
        child=_NestedPayload(),
    )

    assert req.to_request_fields() == {}


def test_strips_recursively_nested_empty_dicts_strings_and_lists():
    req = _SampleRequest(
        mapping={
            "empty_dict": {},
            "deep_empty": {"a": {"b": {}}},
            "empty_str": "",
            "empty_list": [],
            "list_of_empties": ["", {}, [], None, {"nested": ""}],
            "kept": {
                "value": "ok",
                "drop_str": "",
                "drop_list": [],
                "drop_dict": {"inner": ""},
            },
        },
        items=[
            "",
            {},
            [],
            None,
            {"empty": "", "nested": {"also_empty": []}},
            {"keep": "yes", "drop": ""},
            ["", "kept_item"],
        ],
        child=_NestedPayload(
            name="",
            tags=["", None, {}],
            meta={"a": {"b": ""}},
        ),
    )

    assert req.to_request_fields() == {
        "mapping": {"kept": {"value": "ok"}},
        "items": [{"keep": "yes"}, ["kept_item"]],
    }


def test_preserves_falsy_non_empty_values_recursively():
    req = _SampleRequest(
        flag=False,
        count=0,
        ratio=0.0,
        text=" ",
        items=[False, 0, 0.0, ""],
        mapping={"flag": False, "count": 0, "ratio": 0.0, "empty": ""},
        child=_NestedPayload(flag=False, count=0, ratio=0.0, name=""),
    )

    assert req.to_request_fields() == {
        "flag": False,
        "count": 0,
        "ratio": 0.0,
        "text": " ",
        "items": [False, 0, 0.0],
        "mapping": {"flag": False, "count": 0, "ratio": 0.0},
        "child": {"flag": False, "count": 0, "ratio": 0.0},
    }


def test_converts_non_json_types_recursively_while_stripping_empties():
    uid = UUID("0d969814-40d6-4b2b-99ac-2e37427f1ad2")
    naive_dt = datetime(2025, 1, 2, 3, 4, 5)
    aware_dt = datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    day = date(2025, 1, 2)
    ipv4 = IPv4Address("192.0.2.1")
    ipv6 = IPv6Address("2001:db8::1")

    req = _SampleRequest(
        mapping={
            "id": uid,
            "naive_dt": naive_dt,
            "aware_dt": aware_dt,
            "day": day,
            "ipv4": ipv4,
            "ipv6": ipv6,
            "empty": "",
        },
        items=[uid, "", ipv4, {}],
    )

    assert req.to_request_fields() == {
        "mapping": {
            "id": str(uid),
            "naive_dt": "2025-01-02T03:04:05+00:00",
            "aware_dt": "2025-01-02T03:04:05+00:00",
            "day": "2025-01-02",
            "ipv4": "192.0.2.1",
            "ipv6": "2001:db8::1",
        },
        "items": [str(uid), "192.0.2.1"],
    }


def test_strips_empty_string_enum_and_preserves_non_empty_enum():
    req = _SampleRequest(
        order_class=OrderClass.EMPTY,
        asset_class=AssetClass.US_EQUITY,
    )

    assert req.to_request_fields() == {"asset_class": AssetClass.US_EQUITY}


def test_symbol_or_symbols_strips_empty_entries():
    assert _SampleRequest(symbol_or_symbols=[]).to_request_fields() == {}
    assert _SampleRequest(symbol_or_symbols=["", ""]).to_request_fields() == {}
    assert _SampleRequest(symbol_or_symbols="").to_request_fields() == {}
    assert _SampleRequest(
        symbol_or_symbols=["AAPL", "", "MSFT"]
    ).to_request_fields() == {"symbols": "AAPL,MSFT"}


def test_sdk_requests_strip_nested_empty_structures():
    assert (
        UpdateAccountRequest(
            cash_interest=CashInterest(USD=CashInterestProgram())
        ).to_request_fields()
        == {}
    )

    assert (
        UpdateAccountRequest(
            trusted_contact=UpdatableTrustedContact(
                given_name="",
                street_address=[],
            )
        ).to_request_fields()
        == {}
    )

    assert UpdateAccountRequest(
        trusted_contact=UpdatableTrustedContact(
            given_name="Ada",
            family_name="",
            street_address=[],
        )
    ).to_request_fields() == {"trusted_contact": {"given_name": "Ada"}}

    assert (
        UpdateAccountRequest(
            contact=UpdatableContact(street_address=[""])
        ).to_request_fields()
        == {}
    )

    assert GetOrdersRequest(symbols=[]).to_request_fields() == {}

    ach_req = CreateACHTransferRequest(
        relationship_id=UUID("0d969814-40d6-4b2b-99ac-2e37427f1ad2"),
        amount="100",
        direction=TransferDirection.INCOMING,
        ira=TransferIRA(tax_withholding=TransferIRATaxWithholding()),
    )
    assert "ira" not in ach_req.to_request_fields()
