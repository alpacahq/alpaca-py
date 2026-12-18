from datetime import datetime

import pytest
from typing import List

from alpaca.broker.client import BrokerClient
from alpaca.common._deprecation import build_from_response
from alpaca.common.enums import BaseURL
from alpaca.broker.models import BrokerClock, Calendar as BrokerCalendar
from alpaca.broker.models import LegacyCalendarDay as BrokerLegacyCalendarDay
from alpaca.broker.models import LegacyClock as BrokerLegacyClock
from alpaca.trading.models import Calendar, Clock
from alpaca.trading.requests import GetCalendarRequest


def test_get_calendar(reqmock, client: BrokerClient):
    reqmock.get(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/calendar",
        text="""
        [
          {
            "date": "2022-05-16",
            "open": "09:30",
            "close": "16:00",
            "session_open": "0400",
            "session_close": "2000"
          },
          {
            "date": "2022-05-17",
            "open": "09:30",
            "close": "16:00",
            "session_open": "0400",
            "session_close": "2000"
          }
        ]
        """,
    )

    start = "2022-05-16"
    end = "2022-05-17"

    result = client.get_calendar(
        GetCalendarRequest(
            start=start,
            end=end,
        )
    )

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {"start": [start], "end": [end]}

    assert isinstance(result, List)
    assert len(result) == 2
    assert isinstance(result[0], Calendar)
    assert type(result[0]) is BrokerCalendar
    assert result[0].open == datetime(2022, 5, 16, 9, 30)
    assert result[0].settlement_date is None


def test_get_clock(reqmock, client: BrokerClient):
    reqmock.get(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/clock",
        text="""
        {
          "timestamp": "2022-05-16T16:32:24.14373588-04:00",
          "is_open": false,
          "next_open": "2022-05-17T09:30:00-04:00",
          "next_close": "2022-05-17T16:00:00-04:00"
        }
        """,
    )

    result = client.get_clock()

    assert reqmock.called_once
    assert isinstance(result, Clock)


def test_get_clock_returns_a_clock_that_is_the_broker_legacy_clock(
    reqmock, client: BrokerClient
):
    payload = {
        "timestamp": "2022-05-16T16:32:24.14373588-04:00",
        "is_open": False,
        "next_open": "2022-05-17T09:30:00-04:00",
        "next_close": "2022-05-17T16:00:00-04:00",
    }
    reqmock.get(f"{BaseURL.BROKER_SANDBOX.value}/v1/clock", json=payload)

    # The result is still the deprecated Clock (BrokerClock is the same class), and
    # also the LegacyClock the Broker spec documents for this route.
    clock = client.get_clock()
    assert BrokerClock is Clock
    assert isinstance(clock, Clock)
    assert isinstance(clock, BrokerLegacyClock)
    assert clock.model_dump() == build_from_response(Clock, payload).model_dump()
    assert clock.is_open is False

    with pytest.raises(TypeError):
        client.get_clock(generated=True)


def test_get_calendar_returns_the_broker_legacy_calendar_days_on_request(
    reqmock, client: BrokerClient
):
    reqmock.get(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/calendar",
        text="""
        [
          {
            "date": "2022-05-16",
            "open": "09:30",
            "close": "16:00",
            "session_open": "0400",
            "session_close": "2000",
            "settlement_date": "2022-05-17"
          }
        ]
        """,
    )

    assert [type(day) for day in client.get_calendar()] == [BrokerCalendar]
    # The Broker spec documents its own LegacyCalendarDay for this route.
    generated = client.get_calendar(generated=True)
    assert [type(day) for day in generated] == [BrokerLegacyCalendarDay]
    assert generated[0].var_date.isoformat() == "2022-05-16"
    assert generated[0].open == "09:30"
    assert generated[0].close == "16:00"
