import json
import pytest
from alpaca.common.enums import BaseURL
from alpaca.trading.models import (
    Account,
    AccountConfiguration,
    AccountConfigurations,
    TradeAccount,
)
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import TradeConfirmationEmail
from requests_mock import Mocker


def test_get_account(reqmock: Mocker, trading_client: TradingClient):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/account",
        text="""
        {
          "account_blocked": false,
          "accrued_fees": "0",
          "account_number": "010203ABCD",
          "buying_power": "262113.632",
          "cash": "-23140.2",
          "created_at": "2019-06-12T22:47:07.99658Z",
          "currency": "USD",
          "daytrade_count": 0,
          "daytrading_buying_power": "262113.632",
          "equity": "103820.56",
          "id": "e6fe16f3-64a4-4921-8928-cadf02f92f98",
          "initial_margin": "63480.38",
          "last_equity": "103529.24",
          "last_maintenance_margin": "38000.832",
          "non_marginable_buying_power": "98945.02",
          "long_market_value": "126960.76",
          "maintenance_margin": "38088.228",
          "multiplier": "4",
          "pattern_day_trader": false,
          "portfolio_value": "103820.56",
          "regt_buying_power": "80680.36",
          "short_market_value": "0",
          "shorting_enabled": true,
          "sma": "0",
          "status": "ACTIVE",
          "trade_suspended_by_user": false,
          "trading_blocked": false,
          "transfers_blocked": false,
          "options_buying_power": "262113.632",
          "options_approved_level": "1",
          "options_trading_level": "1"
        }
      """,
    )

    account = trading_client.get_account()

    assert reqmock.called_once
    assert isinstance(account, TradeAccount)
    assert account.options_buying_power == "262113.632"
    assert account.options_approved_level == 1
    assert account.options_trading_level == 1
    assert account.crypto_tier is None
    assert account.effective_buying_power is None
    assert account.position_market_value is None


def test_get_account_parses_buying_power_fields(
    reqmock: Mocker, trading_client: TradingClient
):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/account",
        text="""
        {
          "id": "e6fe16f3-64a4-4921-8928-cadf02f92f98",
          "account_number": "010203ABCD",
          "status": "ACTIVE",
          "crypto_tier": 1,
          "effective_buying_power": "245432.61",
          "position_market_value": "1259.61"
        }
      """,
    )

    account = trading_client.get_account()

    assert reqmock.called_once
    assert account.crypto_tier == 1
    assert account.effective_buying_power == "245432.61"
    assert account.position_market_value == "1259.61"


def test_get_account_configurations(reqmock: Mocker, trading_client: TradingClient):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations",
        text="""
        {
          "dtbp_check": "entry",
          "no_shorting": false,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "pdt_check": "entry",
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false,
          "max_options_trading_level": 1
        }
      """,
    )

    account_configurations = trading_client.get_account_configurations()
    assert reqmock.called_once
    assert isinstance(account_configurations, AccountConfiguration)
    assert account_configurations.max_options_trading_level == 1


def test_get_account_configurations_without_deprecated_pdt_fields(
    reqmock: Mocker, trading_client: TradingClient
):
    """dtbp_check / pdt_check are removed from Alpaca responses on 2026-07-06
    (FINRA intraday-margin migration). The config model must still validate when
    they are absent, defaulting them to None instead of raising a ValidationError."""
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations",
        text="""
        {
          "no_shorting": false,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false,
          "max_options_trading_level": 1
        }
      """,
    )

    account_configurations = trading_client.get_account_configurations()
    assert reqmock.called_once
    assert isinstance(account_configurations, AccountConfiguration)
    with pytest.deprecated_call(match="dtbp_check"):
        assert account_configurations.dtbp_check is None
    with pytest.deprecated_call(match="pdt_check"):
        assert account_configurations.pdt_check is None


def test_set_account_configurations(reqmock: Mocker, trading_client: TradingClient):
    new_account_configurations = AccountConfiguration(
        **{
            "dtbp_check": "entry",
            "no_shorting": True,
            "suspend_trade": False,
            "fractional_trading": True,
            "max_margin_multiplier": "1",
            "pdt_check": "both",
            "trade_confirm_email": "all",
            "ptp_no_exception_entry": False,
            "max_options_trading_level": 1,
        }
    )
    reqmock.patch(
        f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations",
        json=new_account_configurations.model_dump(),
    )

    account_configurations = trading_client.set_account_configurations(
        new_account_configurations
    )
    assert reqmock.called_once
    assert isinstance(account_configurations, AccountConfiguration)
    assert new_account_configurations == account_configurations


def test_set_account_configurations_disable_overnight_trading_request_body(
    reqmock: Mocker, trading_client: TradingClient
):
    """Unset disable_overnight_trading stays out of the PATCH body. Explicit
    True and False are sent."""
    reqmock.patch(
        f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations",
        text="""
        {
          "dtbp_check": "entry",
          "no_shorting": false,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "pdt_check": "entry",
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    base = {
        "dtbp_check": "entry",
        "no_shorting": False,
        "suspend_trade": False,
        "fractional_trading": True,
        "max_margin_multiplier": "4",
        "pdt_check": "entry",
        "trade_confirm_email": "all",
        "ptp_no_exception_entry": False,
    }

    trading_client.set_account_configurations(AccountConfiguration(**base))
    unset_body = reqmock.request_history[0].json()
    assert "disable_overnight_trading" not in unset_body

    trading_client.set_account_configurations(
        AccountConfiguration(**base, disable_overnight_trading=True)
    )
    assert reqmock.request_history[1].json()["disable_overnight_trading"] is True

    trading_client.set_account_configurations(
        AccountConfiguration(**base, disable_overnight_trading=False)
    )
    assert reqmock.request_history[2].json()["disable_overnight_trading"] is False


def test_set_account_configurations_accepts_the_generated_configurations(
    reqmock: Mocker, trading_client: TradingClient
):
    """With the generated AccountConfigurations only the fields set are sent, so a
    PATCH does not reset the settings that were left out."""
    reqmock.patch(
        f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations",
        text="""
        {
          "dtbp_check": "entry",
          "no_shorting": true,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "pdt_check": "entry",
          "trade_confirm_email": "none",
          "ptp_no_exception_entry": false
        }
        """,
    )

    result = trading_client.set_account_configurations(
        AccountConfigurations(no_shorting=True, trade_confirm_email="none")
    )

    assert reqmock.request_history[0].json() == {
        "no_shorting": True,
        "trade_confirm_email": "none",
    }
    assert isinstance(result, AccountConfiguration)
    assert result.no_shorting is True


def test_get_account_returns_a_trade_account_that_is_an_account(
    reqmock: Mocker, trading_client: TradingClient
):
    reqmock.get(
        f"{BaseURL.TRADING_PAPER.value}/v2/account",
        text="""
        {
          "id": "e6fe16f3-64a4-4921-8928-cadf02f92f98",
          "account_number": "010203ABCD",
          "status": "ACTIVE",
          "currency": "USD",
          "cash": "-23140.2",
          "buying_power": "262113.632",
          "equity": "103820.56",
          "last_equity": "103529.24",
          "multiplier": "4",
          "created_at": "2019-06-12T22:47:07.99658Z",
          "options_approved_level": 1,
          "options_trading_level": 1
        }
        """,
    )

    account = trading_client.get_account()
    assert type(account) is TradeAccount
    assert isinstance(account, Account)
    assert account.account_number == "010203ABCD"
    # The deprecated shape keeps its field types until it is removed.
    assert type(account.options_approved_level) is int

    with pytest.raises(TypeError):
        trading_client.get_account(generated=True)


def test_account_configuration_methods_return_a_configuration_that_is_the_generated_class(
    reqmock: Mocker, trading_client: TradingClient
):
    url = f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations"
    reqmock.get(
        url,
        text="""
        {
          "dtbp_check": "entry",
          "no_shorting": false,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "pdt_check": "entry",
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )
    reqmock.patch(
        url,
        text="""
        {
          "dtbp_check": "entry",
          "no_shorting": false,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "pdt_check": "entry",
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    config = trading_client.get_account_configurations()
    assert type(config) is AccountConfiguration
    assert isinstance(config, AccountConfigurations)
    update = AccountConfigurations(no_shorting=False)
    result = trading_client.set_account_configurations(update)
    assert type(result) is AccountConfiguration
    assert isinstance(result, AccountConfigurations)
    assert result.max_margin_multiplier == "4"
    # The deprecated shape keeps its field types until it is removed.
    assert result.trade_confirm_email is TradeConfirmationEmail.ALL

    with pytest.raises(TypeError):
        trading_client.get_account_configurations(generated=True)


def test_set_account_configurations_does_not_send_null_for_generated_configurations(
    reqmock: Mocker, trading_client: TradingClient
):
    """A configuration validated from a response marks its None fields as set. They
    must not be sent as null, which could reset those settings."""
    reqmock.patch(
        f"{BaseURL.TRADING_PAPER.value}/v2/account/configurations",
        text="""
        {
          "no_shorting": true,
          "suspend_trade": false,
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    configurations = AccountConfigurations.model_validate(
        {
            "disable_overnight_trading": None,
            "fractional_trading": True,
            "max_margin_multiplier": "4",
            "max_options_trading_level": None,
            "no_shorting": False,
            "ptp_no_exception_entry": False,
            "suspend_trade": False,
            "trade_confirm_email": "all",
        }
    )
    configurations.no_shorting = True

    trading_client.set_account_configurations(configurations)

    sent = reqmock.request_history[0].json()
    assert "disable_overnight_trading" not in sent
    assert "max_options_trading_level" not in sent
    assert sent == {
        "fractional_trading": True,
        "max_margin_multiplier": "4",
        "no_shorting": True,
        "ptp_no_exception_entry": False,
        "suspend_trade": False,
        "trade_confirm_email": "all",
    }


@pytest.mark.parametrize(
    "configurations",
    [
        pytest.param(lambda: AccountConfigurations(), id="empty"),
        pytest.param(
            lambda: AccountConfigurations(disable_overnight_trading=None),
            id="only-none",
        ),
        pytest.param(lambda: AccountConfigurations(no_shortng=True), id="misspelled"),
    ],
)
def test_set_account_configurations_rejects_generated_configurations_without_values(
    reqmock: Mocker, trading_client: TradingClient, configurations
):
    """An update that would send an empty body is refused instead of silently
    changing nothing."""
    with pytest.raises(ValueError, match="nothing to update"):
        trading_client.set_account_configurations(configurations())

    assert reqmock.call_count == 0
