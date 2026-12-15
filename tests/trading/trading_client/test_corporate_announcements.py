from datetime import date, datetime
from typing import List

import pandas as pd
import pytest
from pydantic import ValidationError

from alpaca.common.enums import BaseURL
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import CorporateActionType
from alpaca.trading.models import CorporateActionAnnouncement
from alpaca.trading.requests import GetCorporateAnnouncementsRequest


def test_get_announcements(reqmock, trading_client: TradingClient):
    since = "2021-01-01"
    until = "2021-02-01"
    ca_types = CorporateActionType.DIVIDEND.value
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/corporate_actions/announcements?ca_types={ca_types}&since={since}&until={until}",
        text="""
        [
          {
            "id": "be3c368a-4c7c-4384-808e-f02c9f5a8afe",
            "corporate_action_id": "F58684224_XY37",
            "ca_type": "dividend",
            "ca_sub_type": "cash",
            "initiating_symbol": "MLLAX",
            "initiating_original_cusip": "55275E101",
            "target_symbol": "MLLAX",
            "target_original_cusip": "55275E101",
            "declaration_date": "2021-01-05",
            "ex_date": "2022-07-18",
            "expiration_date": "2021-01-12",
            "record_date": "2021-01-13",
            "payable_date": "2021-01-14",
            "cash": "0.018",
            "old_rate": "1",
            "new_rate": "1"
          },
          {
            "id": "be3c368a-4c7c-4384-808e-f02c9f5a8afe",
            "corporate_action_id": "48251W104_AD21",
            "ca_type": "dividend",
            "ca_sub_type": "cash",
            "initiating_symbol": "KKR",
            "initiating_original_cusip": "G52830109",
            "target_symbol": "KKR",
            "target_original_cusip": "G52830109",
            "declaration_date": "2021-11-01",
            "ex_date": "2021-11-12",
            "record_date": "2021-11-15",
            "payable_date": "2021-11-30",
            "cash": "0.145",
            "old_rate": "1",
            "new_rate": "1"
          },
          {
            "id": "be3c368a-4c7c-4384-808e-f02c9f5a8afe",
            "corporate_action_id": "48251W104_AD21",
            "ca_type": "dividend",
            "ca_sub_type": "cash",
            "initiating_symbol": "KKR",
            "initiating_original_cusip": "G52830109",
            "cash": "0.145",
            "old_rate": "1",
            "new_rate": "1"
          }
        ]
      """,
    )

    ca_filter = GetCorporateAnnouncementsRequest(
        ca_types=[ca_types], since=since, until=until
    )

    with pytest.deprecated_call():
        response = trading_client.get_corporate_announcements(ca_filter)

    assert reqmock.called_once
    assert isinstance(response, List)
    assert len(response) > 0
    assert isinstance(response[0], CorporateActionAnnouncement)


def test_get_announcements_is_marked_deprecated():
    assert TradingClient.get_corporate_announcements.__deprecated__.startswith(
        "get_corporate_announcements is deprecated"
    )


def test_get_announcements_warning_points_at_caller(
    reqmock, trading_client: TradingClient
):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/corporate_actions/announcements",
        text="[]",
    )

    with pytest.deprecated_call() as caught:
        trading_client.get_corporate_announcements(
            GetCorporateAnnouncementsRequest(
                ca_types=[CorporateActionType.DIVIDEND.value],
                since="2021-01-01",
                until="2021-02-01",
            )
        )

    assert caught[0].filename == __file__


def test_get_announcement_by_id_is_deprecated(reqmock, trading_client: TradingClient):
    announcement_id = "be3c368a-4c7c-4384-808e-f02c9f5a8afe"
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/corporate_actions/announcements/{announcement_id}",
        json={
            "id": announcement_id,
            "corporate_action_id": "F58684224_XY37",
            "ca_type": "dividend",
            "ca_sub_type": "cash",
            "initiating_symbol": "MLLAX",
            "initiating_original_cusip": "55275E101",
            "cash": "0.018",
            "old_rate": "1",
            "new_rate": "1",
        },
    )

    with pytest.deprecated_call(match="get_corporate_actions") as caught:
        response = trading_client.get_corporate_announcement_by_id(announcement_id)

    assert caught[0].filename == __file__
    assert isinstance(response, CorporateActionAnnouncement)


@pytest.mark.parametrize("missing, given", [("since", "until"), ("until", "since")])
def test_announcements_request_reports_missing_date(missing: str, given: str):
    dates = {given: "2021-01-01"}

    with pytest.raises(ValidationError) as e:
        GetCorporateAnnouncementsRequest(ca_types=["dividend"], **dates)
    assert [(error["loc"], error["type"]) for error in e.value.errors()] == [
        ((missing,), "missing")
    ]

    with pytest.raises(ValidationError) as e:
        GetCorporateAnnouncementsRequest(
            ca_types=["dividend"], **dates, **{missing: None}
        )
    assert [error["loc"] for error in e.value.errors()] == [(missing,)]


@pytest.mark.parametrize("to_input", [str, date.fromisoformat, datetime.fromisoformat])
def test_announcements_request_date_range_limit(to_input):
    # 2021-01-01 to 2021-04-01 is 31 + 28 + 31 = 90 days
    request = GetCorporateAnnouncementsRequest(
        ca_types=["dividend"],
        since=to_input("2021-01-01"),
        until=to_input("2021-04-01"),
    )
    assert request.since == date(2021, 1, 1)
    assert request.until == date(2021, 4, 1)

    with pytest.raises(ValidationError, match="limited to 90 days"):
        GetCorporateAnnouncementsRequest(
            ca_types=["dividend"],
            since=to_input("2021-01-01"),
            until=to_input("2021-04-02"),
        )


def test_announcements_request_accepts_pandas_timestamps():
    request = GetCorporateAnnouncementsRequest(
        ca_types=["dividend"],
        since=pd.Timestamp("2021-01-01"),
        until=pd.Timestamp("2021-02-01"),
    )
    assert (request.since, request.until) == (date(2021, 1, 1), date(2021, 2, 1))


def test_announcements_request_checks_date_range_on_assignment():
    request = GetCorporateAnnouncementsRequest(
        ca_types=["dividend"], since="2021-01-01", until="2021-02-01"
    )
    with pytest.raises(ValidationError, match="limited to 90 days"):
        request.until = date(2021, 4, 2)
    assert request.until == date(2021, 2, 1)
