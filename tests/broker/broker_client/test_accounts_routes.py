"""
Represents tests for all the Account related functions in BrokerClient
"""

from uuid import UUID

import pytest

from alpaca.broker.client import BrokerClient
from alpaca.broker.enums import AccountEntities, AccountSubType, AccountType
from alpaca.broker.models import (
    Account,
    AccountConfiguration,
    AccountExtended,
    Contact,
    CashInterest,
    CashInterestProgram,
    OptionExerciseResponse,
    Identity,
    TradeAccount,
)
from alpaca.broker.requests import (
    CreateAccountRequest,
    ListAccountsRequest,
    UpdatableContact,
    UpdatableDisclosures,
    UpdatableIdentity,
    UpdatableTrustedContact,
    UpdateAccountRequest,
)
from alpaca.common.enums import BaseURL, SupportedCurrencies
from alpaca.common.exceptions import APIError
from alpaca.trading.enums import DTBPCheck, PDTCheck
from alpaca.trading.models import AccountConfiguration as TradeAccountConfiguration
from alpaca.broker.models import AccountConfigurations as BrokerAccountConfigurations
from alpaca.trading.models import AccountConfigurations as TradingAccountConfigurations
from tests.broker.factories import accounts as factory


@pytest.mark.parametrize(
    "missing_field",
    ["is_control_person", "is_affiliated_exchange_or_finra", "is_politically_exposed"],
)
def test_create_account_request_requires_each_disclosure(missing_field: str):
    """Each disclosure listed as required must be validated, not just the last one."""
    disclosures = factory.create_dummy_disclosures()
    setattr(disclosures, missing_field, None)

    with pytest.raises(ValueError, match=missing_field):
        CreateAccountRequest(
            agreements=factory.create_dummy_agreements(),
            contact=factory.create_dummy_contact(),
            disclosures=disclosures,
            identity=factory.create_dummy_identity(),
        )


def test_create_account(reqmock, client: BrokerClient):
    created_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        "https://broker-api.sandbox.alpaca.markets/v1/accounts",
        text="""
        {
          "id": "0d969814-40d6-4b2b-99ac-2e37427f1ad2",
          "account_number": "682389557",
          "status": "SUBMITTED",
          "crypto_status": "INACTIVE",
          "currency": "USD",
          "last_equity": "0",
          "created_at": "2022-04-12T17:24:31.30283Z",
          "contact": {
            "email_address": "cool_alpaca@example.com",
            "phone_number": "555-666-7788",
            "street_address": [
              "20 N San Mateo Dr"
            ],
            "unit": "Apt 1A",
            "city": "San Mateo",
            "state": "CA",
            "postal_code": "94401"
          },
          "identity": {
            "given_name": "John",
            "family_name": "Doe",
            "middle_name": "Smith",
            "date_of_birth": "1990-01-01",
            "tax_id_type": "USA_SSN",
            "country_of_citizenship": "USA",
            "country_of_birth": "USA",
            "country_of_tax_residence": "USA",
            "funding_source": [
              "employment_income"
            ],
            "visa_type": null,
            "visa_expiration_date": null,
            "date_of_departure_from_usa": null,
            "permanent_resident": null
          },
          "disclosures": {
            "is_control_person": false,
            "is_affiliated_exchange_or_finra": false,
            "is_politically_exposed": false,
            "immediate_family_exposed": false,
            "is_discretionary": false
          },
          "agreements": [
            {
              "agreement": "margin_agreement",
              "signed_at": "2020-09-11T18:09:33Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "account_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "customer_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "crypto_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "04.2021.10"
            }
          ],
          "trusted_contact": {
            "given_name": "Jane",
            "family_name": "Doe",
            "email_address": "jane.doe@example.com"
          },
          "account_type": "trading",
          "trading_configurations": null
        }
        """,
    )

    create_data = CreateAccountRequest(
        agreements=factory.create_dummy_agreements(),
        contact=factory.create_dummy_contact(),
        disclosures=factory.create_dummy_disclosures(),
        documents=factory.create_dummy_account_documents(),
        identity=factory.create_dummy_identity(),
        trusted_contact=factory.create_dummy_trusted_contact(),
    )

    returned_account = client.create_account(create_data)

    assert reqmock.called_once
    request_body = reqmock.request_history[0].json()
    assert "account_type" not in request_body
    assert "account_sub_type" not in request_body
    assert type(returned_account) == Account
    assert returned_account.id == UUID(created_id)
    assert returned_account.kyc_results is None
    assert returned_account.account_type == AccountType.TRADING
    assert returned_account.account_sub_type is None


def test_create_account_with_cash_interest(reqmock, client: BrokerClient):
    created_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        "https://broker-api.sandbox.alpaca.markets/v1/accounts",
        text=f"""
        {{
          "id": "{created_id}",
          "account_number": "682389557",
          "status": "SUBMITTED",
          "crypto_status": "INACTIVE",
          "currency": "USD",
          "last_equity": "0",
          "created_at": "2022-04-12T17:24:31.30283Z",
          "contact": {{
            "email_address": "cool_alpaca@example.com",
            "phone_number": "555-666-7788",
            "street_address": [
              "20 N San Mateo Dr"
            ],
            "city": "San Mateo",
            "state": "CA",
            "postal_code": "94401"
          }},
          "identity": {{
            "given_name": "John",
            "family_name": "Doe",
            "date_of_birth": "1990-01-01",
            "tax_id": "666-55-4321",
            "tax_id_type": "USA_SSN",
            "country_of_citizenship": "USA",
            "country_of_birth": "USA",
            "country_of_tax_residence": "USA",
            "funding_source": [
              "employment_income"
            ]
          }},
          "disclosures": {{
            "is_control_person": false,
            "is_affiliated_exchange_or_finra": false,
            "is_politically_exposed": false,
            "immediate_family_exposed": false
          }},
          "agreements": [
            {{
              "agreement": "customer_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99"
            }}
          ],
          "documents": [
            {{
              "document_type": "identity_verification",
              "document_sub_type": "passport",
              "id": "e6a0459c-6b3a-44ff-a0ff-ab6ae8013d2f",
              "content": "https://example.com/not-a-real-url",
              "created_at": "2022-04-12T17:24:31.30283Z"
            }}
          ],
          "trusted_contact": {{
            "given_name": "Jane",
            "family_name": "Doe",
            "email_address": "jane.doe@example.com"
          }}
        }}
        """,
    )

    create_data = CreateAccountRequest(
        agreements=factory.create_dummy_agreements(),
        contact=factory.create_dummy_contact(),
        disclosures=factory.create_dummy_disclosures(),
        documents=factory.create_dummy_account_documents(),
        identity=factory.create_dummy_identity(),
        trusted_contact=factory.create_dummy_trusted_contact(),
        cash_interest=CashInterest(USD=CashInterestProgram(apr_tier_name="gold")),
    )

    returned_account = client.create_account(create_data)

    assert reqmock.called_once
    sent = reqmock.request_history[0]
    assert sent.method == "POST"
    assert sent.url == "https://broker-api.sandbox.alpaca.markets/v1/accounts"
    request_body = sent.json()
    assert "cash_interest" in request_body
    assert request_body["cash_interest"] == {"USD": {"apr_tier_name": "gold"}}
    assert type(returned_account) == Account
    assert returned_account.id == UUID(created_id)
    assert returned_account.account_sub_type is None


def test_create_ira_account(reqmock, client: BrokerClient):
    created_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        "https://broker-api.sandbox.alpaca.markets/v1/accounts",
        text="""
        {
          "id": "0d969814-40d6-4b2b-99ac-2e37427f1ad2",
          "account_number": "682389557",
          "status": "SUBMITTED",
          "crypto_status": "INACTIVE",
          "currency": "USD",
          "last_equity": "0",
          "created_at": "2022-04-12T17:24:31.30283Z",
          "contact": {
            "email_address": "cool_alpaca@example.com",
            "phone_number": "555-666-7788",
            "street_address": [
              "20 N San Mateo Dr"
            ],
            "unit": "Apt 1A",
            "city": "San Mateo",
            "state": "CA",
            "postal_code": "94401"
          },
          "identity": {
            "given_name": "John",
            "family_name": "Doe",
            "middle_name": "Smith",
            "date_of_birth": "1990-01-01",
            "tax_id_type": "USA_SSN",
            "country_of_citizenship": "USA",
            "country_of_birth": "USA",
            "country_of_tax_residence": "USA",
            "funding_source": [
              "employment_income"
            ],
            "visa_type": null,
            "visa_expiration_date": null,
            "date_of_departure_from_usa": null,
            "permanent_resident": null
          },
          "disclosures": {
            "is_control_person": false,
            "is_affiliated_exchange_or_finra": false,
            "is_politically_exposed": false,
            "immediate_family_exposed": false,
            "is_discretionary": false
          },
          "agreements": [
            {
              "agreement": "margin_agreement",
              "signed_at": "2020-09-11T18:09:33Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "account_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "customer_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "crypto_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "04.2021.10"
            }
          ],
          "trusted_contact": {
            "given_name": "Jane",
            "family_name": "Doe",
            "email_address": "jane.doe@example.com"
          },
          "account_type": "ira",
          "account_sub_type": "traditional",
          "trading_configurations": null
        }
        """,
    )

    create_data = CreateAccountRequest(
        account_type=AccountType.IRA,
        account_sub_type=AccountSubType.TRADITIONAL,
        agreements=factory.create_dummy_agreements(),
        contact=factory.create_dummy_contact(),
        disclosures=factory.create_dummy_disclosures(),
        documents=factory.create_dummy_account_documents(),
        identity=factory.create_dummy_identity(),
        trusted_contact=factory.create_dummy_trusted_contact(),
    )

    returned_account = client.create_account(create_data)

    assert reqmock.called_once
    request_body = reqmock.request_history[0].json()
    assert request_body["account_type"] == "ira"
    assert request_body["account_sub_type"] == "traditional"
    assert type(returned_account) == Account
    assert returned_account.id == UUID(created_id)
    assert returned_account.kyc_results is None
    assert returned_account.account_type == AccountType.IRA
    assert returned_account.account_sub_type == AccountSubType.TRADITIONAL


def test_create_lct_account(reqmock, client: BrokerClient):
    created_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        "https://broker-api.sandbox.alpaca.markets/v1/accounts",
        text="""
        {
          "id": "0d969814-40d6-4b2b-99ac-2e37427f1ad2",
          "account_number": "682389557",
          "status": "SUBMITTED",
          "crypto_status": "INACTIVE",
          "currency": "USD",
          "last_equity": "0",
          "created_at": "2022-04-12T17:24:31.30283Z",
          "contact": {
            "email_address": "cool_alpaca@example.com",
            "phone_number": "555-666-7788",
            "street_address": [
              "20 N San Mateo Dr"
            ],
            "unit": "Apt 1A",
            "city": "San Mateo",
            "state": "CA",
            "postal_code": "94401"
          },
          "identity": {
            "given_name": "John",
            "family_name": "Doe",
            "middle_name": "Smith",
            "date_of_birth": "1990-01-01",
            "tax_id_type": "USA_SSN",
            "country_of_citizenship": "USA",
            "country_of_birth": "USA",
            "country_of_tax_residence": "USA",
            "funding_source": [
              "employment_income"
            ],
            "visa_type": null,
            "visa_expiration_date": null,
            "date_of_departure_from_usa": null,
            "permanent_resident": null
          },
          "disclosures": {
            "is_control_person": false,
            "is_affiliated_exchange_or_finra": false,
            "is_politically_exposed": false,
            "immediate_family_exposed": false,
            "is_discretionary": false
          },
          "agreements": [
            {
              "agreement": "margin_agreement",
              "signed_at": "2020-09-11T18:09:33Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "account_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "customer_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "crypto_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "04.2021.10"
            }
          ],
          "trusted_contact": {
            "given_name": "Jane",
            "family_name": "Doe",
            "email_address": "jane.doe@example.com"
          },
          "account_type": "trading",
          "trading_configurations": null,
          "currency": "EUR",
          "kyc_results": null
        }
        """,
    )

    currency = SupportedCurrencies.EUR

    create_data = CreateAccountRequest(
        agreements=factory.create_dummy_agreements(),
        contact=factory.create_dummy_contact(),
        disclosures=factory.create_dummy_disclosures(),
        documents=factory.create_dummy_account_documents(),
        identity=factory.create_dummy_identity(),
        trusted_contact=factory.create_dummy_trusted_contact(),
        currency=currency,
    )

    returned_account = client.create_account(create_data)

    assert reqmock.called_once
    request_body = reqmock.request_history[0].json()
    assert "account_type" not in request_body
    assert "account_sub_type" not in request_body
    assert type(returned_account) == Account
    assert returned_account.id == UUID(created_id)
    assert returned_account.currency == currency
    assert returned_account.kyc_results is None
    assert returned_account.account_type == "trading"
    assert returned_account.account_sub_type is None


def test_get_account(reqmock, client: BrokerClient):
    account_id = "2a87c088-ffb6-472b-a4a3-cd9305c8605c"

    reqmock.get(
        f"https://broker-api.sandbox.alpaca.markets/v1/accounts/{account_id}",
        text="""
        {
          "id": "2a87c088-ffb6-472b-a4a3-cd9305c8605c",
          "account_number": "601865070",
          "status": "ACTIVE",
          "crypto_status": "INACTIVE",
          "currency": "USD",
          "last_equity": "47604.17306484226",
          "created_at": "2022-01-21T21:25:26.470131Z",
          "contact": {
            "email_address": "agitated_golick_69906574@example.com",
            "phone_number": "386-555-3557",
            "street_address": [
              "20 N San Mateo Dr"
            ],
            "city": "San Mateo",
            "state": "CA",
            "postal_code": "94401"
          },
          "identity": {
            "given_name": "Agitated",
            "family_name": "Golick",
            "date_of_birth": "1970-01-01",
            "tax_id_type": "USA_SSN",
            "country_of_citizenship": "USA",
            "country_of_birth": "USA",
            "country_of_tax_residence": "USA",
            "funding_source": [
              "employment_income"
            ],
            "visa_type": null,
            "visa_expiration_date": null,
            "date_of_departure_from_usa": null,
            "permanent_resident": null
          },
          "disclosures": {
            "is_control_person": false,
            "is_affiliated_exchange_or_finra": false,
            "is_politically_exposed": false,
            "immediate_family_exposed": false,
            "is_discretionary": false
          },
          "agreements": [
            {
              "agreement": "margin_agreement",
              "signed_at": "2022-01-21T21:25:26.466094194Z",
              "ip_address": "127.0.0.1",
              "revision": null
            },
            {
              "agreement": "customer_agreement",
              "signed_at": "2022-01-21T21:25:26.466094194Z",
              "ip_address": "127.0.0.1",
              "revision": null
            },
            {
              "agreement": "account_agreement",
              "signed_at": "2022-01-21T21:25:26.466094194Z",
              "ip_address": "127.0.0.1",
              "revision": null
            }
          ],
          "documents": [
            {
              "document_type": "identity_verification",
              "document_sub_type": "passport",
              "id": "bb6de14c-9393-4b6c-8e93-c6724ac7b703",
              "content": "https://example.com/not-a-real-url",
              "created_at": "2022-01-21T21:25:28.189455Z"
            }
          ],
          "trusted_contact": {
            "given_name": "Jane",
            "family_name": "Doe",
            "email_address": "agitated_golick_69906574@example.com"
          },
          "account_type": "trading",
          "trading_configurations": null,
          "kyc_results": {
            "reject": {"IDENTITY_VERIFICATION": {}},
            "accept": {"IDENTITY_VERIFICATION": {}},
            "indeterminate": {"IDENTITY_VERIFICATION": {}},
            "additional_information": "additional_information_test",
            "summary": "pass"
          }
        }
            """,
    )

    account = client.get_account_by_id(account_id)

    assert reqmock.called_once
    assert type(account) == AccountExtended
    assert isinstance(account, Account)
    assert account.id == UUID(account_id)
    assert account.disclosures.is_discretionary is False
    assert account.documents[0].created_at is not None

    assert account.kyc_results is not None
    assert account.kyc_results.reject == {"IDENTITY_VERIFICATION": {}}
    assert account.kyc_results.accept == {"IDENTITY_VERIFICATION": {}}
    assert account.kyc_results.indeterminate == {"IDENTITY_VERIFICATION": {}}
    assert account.kyc_results.additional_information == "additional_information_test"
    assert account.kyc_results.summary == "pass"


def test_get_account_account_not_found(reqmock, client: BrokerClient):
    account_id = "2a87c088-ffb6-472b-a4a3-cd9305c8605c"
    status_code = 401

    # Api returns an unauthorized if you try to ask for a uuid thats not one of your accounts
    reqmock.get(
        f"https://broker-api.sandbox.alpaca.markets/v1/accounts/{account_id}",
        status_code=status_code,
        text="""
        {
          "code": 40110000,
          "message": "request is not authorized"
        }
        """,
    )

    with pytest.raises(APIError) as error:
        client.get_account_by_id(account_id)

    assert error.value.status_code == status_code


def test_get_account_validates_account_id(reqmock, client: BrokerClient):
    with pytest.raises(ValueError):
        client.get_account_by_id("not a valid uuid")

    with pytest.raises(ValueError):
        client.get_account_by_id(4)


def test_update_account(reqmock, client: BrokerClient):
    account_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"
    family_name = "New Name"
    identity = factory.create_dummy_identity()

    identity.family_name = family_name

    update_data = UpdateAccountRequest(
        identity=UpdatableIdentity(**identity.model_dump())
    )

    reqmock.patch(
        f"https://broker-api.sandbox.alpaca.markets/v1/accounts/{account_id}",
        text="""
        {
          "id": "0d969814-40d6-4b2b-99ac-2e37427f1ad2",
          "account_number": "682389557",
          "status": "ACTIVE",
          "kyc_results": {
            "reject": {},
            "accept": {},
            "indeterminate": {},
            "summary": "pass"
          },
          "currency": "USD",
          "last_equity": "0",
          "created_at": "2022-04-12T17:24:31.30283Z",
          "contact": {
            "email_address": "cool_alpaca@example.com",
            "phone_number": "555-666-7788",
            "street_address": [
              "20 N San Mateo Dr"
            ],
            "unit": "Apt 1A",
            "city": "San Mateo",
            "state": "CA",
            "postal_code": "94401"
          },
          "identity": {
            "given_name": "John",
            "family_name": "New Name",
            "middle_name": "Smith",
            "date_of_birth": "1990-01-01",
            "tax_id_type": "USA_SSN",
            "country_of_citizenship": "USA",
            "country_of_birth": "USA",
            "country_of_tax_residence": "USA",
            "funding_source": [
              "employment_income"
            ],
            "visa_type": null,
            "visa_expiration_date": null,
            "date_of_departure_from_usa": null,
            "permanent_resident": null
          },
          "disclosures": {
            "is_control_person": false,
            "is_affiliated_exchange_or_finra": false,
            "is_politically_exposed": false,
            "immediate_family_exposed": false,
            "is_discretionary": false
          },
          "agreements": [
            {
              "agreement": "margin_agreement",
              "signed_at": "2020-09-11T18:09:33Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "account_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "customer_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "16.2021.05"
            },
            {
              "agreement": "crypto_agreement",
              "signed_at": "2020-09-11T18:13:44Z",
              "ip_address": "185.13.21.99",
              "revision": "04.2021.10"
            }
          ],
          "documents": [
            {
              "document_type": "identity_verification",
              "document_sub_type": "passport",
              "id": "6458a6f5-0cd1-4206-a240-2666dd7089a8",
              "content": "https://s3.amazonaws.com/stg.alpaca.markets/documents/accounts/0d969814-40d6-4b2b-99ac-2e37427f1ad2/544869c3-483e-4844-9de8-33166e04acdf.jpg?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIAJLDF4SCWSL6HUQKA%2F20220413%2Fus-east-1%2Fs3%2Faws4_request&X-Amz-Date=20220413T182315Z&X-Amz-Expires=900&X-Amz-SignedHeaders=host&X-Amz-Signature=9d2b6a38329a3f35723d018983fb9783a6b39d9a59f0ce414bcfdfde858119de",
              "created_at": "2022-04-12T17:24:32.282494Z"
            }
          ],
          "trusted_contact": {
            "given_name": "Jane",
            "family_name": "Doe",
            "email_address": "jane.doe@example.com"
          },
          "account_type": "trading",
          "trading_configurations": null
        }
        """,
    )

    account = client.update_account(account_id, update_data)

    assert reqmock.called_once
    assert type(account) == AccountExtended
    assert isinstance(account, Account)
    assert account.disclosures.is_discretionary is False
    assert account.trading_configurations is None
    assert account.id == UUID(account_id)
    assert account.identity.family_name == family_name

    assert account.kyc_results is not None
    assert account.kyc_results.reject == {}
    assert account.kyc_results.accept == {}
    assert account.kyc_results.indeterminate == {}
    assert account.kyc_results.additional_information is None
    assert account.kyc_results.summary == "pass"


def test_update_account_validates_account_id(reqmock, client: BrokerClient):
    # dummy update request just to test param parsing
    update_data = UpdateAccountRequest()

    with pytest.raises(ValueError):
        client.update_account("not a uuid", update_data)

    with pytest.raises(ValueError):
        client.update_account(4, update_data)


def test_update_account_validates_non_empty_request(reqmock, client: BrokerClient):
    account_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"
    update_data = UpdateAccountRequest(
        identity=UpdatableIdentity(),
        disclosures=UpdatableDisclosures(),
        contact=UpdatableContact(),
        trusted_contact=UpdatableTrustedContact(),
    )

    with pytest.raises(ValueError) as e:
        client.update_account(account_id, update_data)

    assert str(e.value) == "update_data must contain at least 1 field to change"


def test_delete_account(reqmock, client: BrokerClient):
    account_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        f"https://broker-api.sandbox.alpaca.markets/v1/accounts/{account_id}/actions/close",
        status_code=204,
    )

    with pytest.deprecated_call():
        assert client.delete_account(account_id) is None
    assert reqmock.called_once


def test_delete_account_is_marked_deprecated():
    assert BrokerClient.delete_account.__deprecated__ == (
        "delete_account is deprecated and will be removed in a future version. "
        "Please use `close_account(account_id)` instead"
    )


def test_delete_account_warning_points_at_caller(reqmock, client: BrokerClient):
    account_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        f"https://broker-api.sandbox.alpaca.markets/v1/accounts/{account_id}/actions/close",
        status_code=204,
    )

    with pytest.deprecated_call() as caught:
        client.delete_account(account_id)

    assert caught[0].filename == __file__


def test_delete_account_validates_account_id(reqmock, client: BrokerClient):
    with pytest.deprecated_call(), pytest.raises(ValueError):
        client.delete_account("not a uuid")

    with pytest.deprecated_call(), pytest.raises(ValueError):
        client.delete_account(4)


def test_close_account(reqmock, client: BrokerClient):
    account_id = "0d969814-40d6-4b2b-99ac-2e37427f1ad2"

    reqmock.post(
        f"https://broker-api.sandbox.alpaca.markets/v1/accounts/{account_id}/actions/close",
        status_code=204,
    )

    assert client.close_account(account_id) is None
    assert reqmock.called_once


def test_close_account_validates_account_id(reqmock, client: BrokerClient):
    with pytest.raises(ValueError):
        client.close_account("not a uuid")

    with pytest.raises(ValueError):
        client.close_account(4)


def test_list_accounts_no_params(reqmock, client: BrokerClient):
    reqmock.get(
        BaseURL.BROKER_SANDBOX.value + "/v1/accounts",
        text="""
        [
          {
            "id": "5fc0795e-1f16-40cc-aa90-ede67c39d7a9",
            "account_number": "684486106",
            "status": "ACTIVE",
            "crypto_status": "ACTIVE",
            "kyc_results": {
              "reject": {},
              "accept": {},
              "indeterminate": {},
              "summary": "pass"
            },
            "currency": "USD",
            "last_equity": "0",
            "created_at": "2022-04-14T15:51:14.523349Z",
            "account_type": "trading"
          },
          {
            "id": "0d969814-40d6-4b2b-99ac-2e37427f1ad2",
            "account_number": "682389557",
            "status": "ACTIVE",
            "crypto_status": "ACTIVE",
            "kyc_results": {
              "reject": {},
              "accept": {},
              "indeterminate": {},
              "summary": "pass"
            },
            "currency": "USD",
            "last_equity": "0",
            "created_at": "2022-04-12T17:24:31.30283Z",
            "account_type": "trading"
          }
        ]
        """,
    )

    accounts = client.list_accounts()

    assert reqmock.called_once

    request = reqmock.request_history[0]

    assert request.method == "GET"
    assert request.qs == {}

    assert len(accounts) == 2

    for account in accounts:
        assert type(account) == AccountExtended
        assert isinstance(account, Account)
        assert account.trading_configurations is None

        # assert the optional fields we didn't request are None
        assert account.identity is None
        assert account.contact is None
        assert account.disclosures is None
        assert account.documents is None
        assert account.trusted_contact is None
        assert account.agreements is None

        assert account.kyc_results is not None
        assert account.kyc_results.reject == {}
        assert account.kyc_results.accept == {}
        assert account.kyc_results.indeterminate == {}
        assert account.kyc_results.additional_information is None
        assert account.kyc_results.summary == "pass"


def test_list_accounts_parses_entities_if_present(reqmock, client: BrokerClient):
    reqmock.get(
        BaseURL.BROKER_SANDBOX.value + "/v1/accounts",
        text="""
        [
          {
            "id": "5fc0795e-1f16-40cc-aa90-ede67c39d7a9",
            "account_number": "684486106",
            "status": "ACTIVE",
            "crypto_status": "ACTIVE",
            "kyc_results": {
              "reject": {},
              "accept": {},
              "indeterminate": {},
              "summary": "pass"
            },
            "currency": "USD",
            "last_equity": "0",
            "created_at": "2022-04-14T15:51:14.523349Z",
            "contact": {
              "email_address": "test_dummy-1@example.com",
              "phone_number": "555-666-7788",
              "street_address": [
                "20 N San Mateo Dr"
              ],
              "unit": "Apt 1A",
              "city": "San Mateo",
              "state": "CA",
              "postal_code": "94401"
            },
            "identity": {
              "given_name": "John",
              "family_name": "Doe",
              "middle_name": "Smith",
              "date_of_birth": "1990-01-01",
              "tax_id_type": "USA_SSN",
              "country_of_citizenship": "USA",
              "country_of_birth": "USA",
              "country_of_tax_residence": "USA",
              "funding_source": null,
              "visa_type": null,
              "visa_expiration_date": null,
              "date_of_departure_from_usa": null,
              "permanent_resident": null
            },
            "account_type": "trading"
          },
          {
            "id": "0d969814-40d6-4b2b-99ac-2e37427f1ad2",
            "account_number": "682389557",
            "status": "ACTIVE",
            "crypto_status": "ACTIVE",
            "kyc_results": {
              "reject": {},
              "accept": {},
              "indeterminate": {},
              "summary": "pass"
            },
            "currency": "USD",
            "last_equity": "0",
            "created_at": "2022-04-12T17:24:31.30283Z",
            "contact": {
              "email_address": "cool_alpaca@example.com",
              "phone_number": "555-666-7788",
              "street_address": [
                "20 N San Mateo Dr"
              ],
              "unit": "Apt 1A",
              "city": "San Mateo",
              "state": "CA",
              "postal_code": "94401"
            },
            "identity": {
              "given_name": "John",
              "family_name": "Doe",
              "middle_name": "Smith",
              "date_of_birth": "1990-01-01",
              "tax_id_type": "USA_SSN",
              "country_of_citizenship": "USA",
              "country_of_birth": "USA",
              "country_of_tax_residence": "USA",
              "funding_source": [
                "employment_income"
              ],
              "visa_type": null,
              "visa_expiration_date": null,
              "date_of_departure_from_usa": null,
              "permanent_resident": null
            },
            "account_type": "trading"
          }
        ]
        """,
    )

    params = ListAccountsRequest(
        entities=[AccountEntities.IDENTITY, AccountEntities.CONTACT]
    )

    accounts = client.list_accounts(params)

    assert reqmock.called_once

    request = reqmock.request_history[0]

    assert request.qs == {"sort": ["desc"], "entities": ["identity,contact"]}
    assert len(accounts) == 2

    for account in accounts:
        assert type(account) == AccountExtended
        assert isinstance(account, Account)
        assert account.trading_configurations is None

        # assert the optional fields we didn't request are None and the ones we did request are set
        assert type(account.identity) == Identity
        assert type(account.contact) == Contact
        assert account.disclosures is None
        assert account.documents is None
        assert account.trusted_contact is None
        assert account.agreements is None

        assert account.kyc_results is not None
        assert account.kyc_results.reject == {}
        assert account.kyc_results.accept == {}
        assert account.kyc_results.indeterminate == {}
        assert account.kyc_results.additional_information is None
        assert account.kyc_results.summary == "pass"


def test_get_trade_account_by_id(reqmock, client: BrokerClient):
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"

    reqmock.get(
        BaseURL.BROKER_SANDBOX.value + f"/v1/trading/accounts/{account_id}/account",
        text="""
        {
          "id": "5fc0795e-1f16-40cc-aa90-ede67c39d7a9",
          "account_number": "684486106",
          "status": "ACTIVE",
          "crypto_status": "ACTIVE",
          "currency": "USD",
          "buying_power": "0",
          "regt_buying_power": "0",
          "daytrading_buying_power": "0",
          "non_marginable_buying_power": "0",
          "cash": "0",
          "cash_withdrawable": "0",
          "cash_transferable": "0",
          "accrued_fees": "0",
          "pending_transfer_out": "0",
          "pending_transfer_in": "0",
          "portfolio_value": "0",
          "pattern_day_trader": false,
          "trading_blocked": false,
          "transfers_blocked": false,
          "account_blocked": false,
          "created_at": "2022-04-14T15:51:14.523349Z",
          "trade_suspended_by_user": false,
          "multiplier": "1",
          "shorting_enabled": false,
          "equity": "0",
          "last_equity": "0",
          "long_market_value": "0",
          "short_market_value": "0",
          "initial_margin": "0",
          "maintenance_margin": "0",
          "last_maintenance_margin": "0",
          "sma": "0",
          "daytrade_count": 0,
          "previous_close": "2022-04-13T20:00:00-04:00",
          "last_long_market_value": "0",
          "last_short_market_value": "0",
          "last_cash": "0",
          "last_initial_margin": "0",
          "last_regt_buying_power": "0",
          "last_daytrading_buying_power": "0",
          "last_buying_power": "0",
          "last_daytrade_count": 0,
          "clearing_broker": "VELOX"
        }
              """,
    )

    account = client.get_trade_account_by_id(account_id)

    assert reqmock.called_once

    request = reqmock.request_history[0]
    assert request.method == "GET"
    assert request.qs == {}

    assert type(account) == TradeAccount
    assert account.id == UUID(account_id)


def test_get_trade_account_by_id_without_deprecated_pdt_fields(
    reqmock, client: BrokerClient
):
    """PDT/DTBP account fields are removed from Alpaca responses on 2026-07-06
    (FINRA intraday-margin migration). The model must still validate when they
    are absent, defaulting them to None instead of raising a ValidationError."""
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"

    reqmock.get(
        BaseURL.BROKER_SANDBOX.value + f"/v1/trading/accounts/{account_id}/account",
        text="""
        {
          "id": "5fc0795e-1f16-40cc-aa90-ede67c39d7a9",
          "account_number": "684486106",
          "status": "ACTIVE",
          "crypto_status": "ACTIVE",
          "currency": "USD",
          "buying_power": "0",
          "regt_buying_power": "0",
          "non_marginable_buying_power": "0",
          "cash": "0",
          "cash_withdrawable": "0",
          "cash_transferable": "0",
          "accrued_fees": "0",
          "pending_transfer_out": "0",
          "pending_transfer_in": "0",
          "portfolio_value": "0",
          "trading_blocked": false,
          "transfers_blocked": false,
          "account_blocked": false,
          "created_at": "2022-04-14T15:51:14.523349Z",
          "trade_suspended_by_user": false,
          "multiplier": "1",
          "shorting_enabled": false,
          "equity": "0",
          "last_equity": "0",
          "long_market_value": "0",
          "short_market_value": "0",
          "initial_margin": "0",
          "maintenance_margin": "0",
          "last_maintenance_margin": "0",
          "sma": "0",
          "previous_close": "2022-04-13T20:00:00-04:00",
          "last_long_market_value": "0",
          "last_short_market_value": "0",
          "last_cash": "0",
          "last_initial_margin": "0",
          "last_regt_buying_power": "0",
          "last_buying_power": "0",
          "clearing_broker": "VELOX"
        }
              """,
    )

    account = client.get_trade_account_by_id(account_id)

    assert reqmock.called_once
    assert type(account) == TradeAccount
    assert account.id == UUID(account_id)
    for field in (
        "daytrading_buying_power",
        "pattern_day_trader",
        "daytrade_count",
        "last_daytrading_buying_power",
        "last_daytrade_count",
    ):
        with pytest.deprecated_call(match=field):
            assert getattr(account, field) is None


def test_get_trade_account_by_id_validates_account_id(reqmock, client: BrokerClient):
    with pytest.raises(ValueError) as e:
        client.get_trade_account_by_id("not a uuid")

    with pytest.raises(ValueError) as e:
        client.get_trade_account_by_id(4)

    assert "account_id must be a UUID or a UUID str" in str(e.value)


def test_get_trade_configuration_for_account(reqmock, client: BrokerClient):
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"

    reqmock.get(
        BaseURL.BROKER_SANDBOX.value
        + f"/v1/trading/accounts/{account_id}/account/configurations",
        text="""
        {
          "dtbp_check": "both",
          "fractional_trading": true,
          "max_margin_multiplier": "4",
          "no_shorting": false,
          "pdt_check": "entry",
          "suspend_trade": false,
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    config = client.get_trade_configuration_for_account(
        account_id=account_id,
    )

    assert reqmock.called_once
    assert isinstance(config, TradeAccountConfiguration)
    with pytest.deprecated_call(match="dtbp_check"):
        assert config.dtbp_check == DTBPCheck.BOTH
    with pytest.deprecated_call(match="pdt_check"):
        assert config.pdt_check == PDTCheck.ENTRY


def test_get_trade_configuration_for_account_validates_id(
    reqmock, client: BrokerClient
):
    with pytest.raises(ValueError):
        client.get_trade_configuration_for_account(account_id="not a uuid")

    with pytest.raises(ValueError):
        client.get_trade_configuration_for_account(account_id=334)


def test_update_trade_configuration_for_account(reqmock, client: BrokerClient):
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    config = factory.create_dummy_trade_account_configuration()

    def match_request_json(request):
        return request.json() == {
            "dtbp_check": "both",
            "fractional_trading": False,
            "max_margin_multiplier": "4",
            "no_shorting": False,
            "pdt_check": "entry",
            "suspend_trade": False,
            "trade_confirm_email": "all",
            "ptp_no_exception_entry": False,
            "max_options_trading_level": None,
        }

    reqmock.patch(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/trading/accounts/{account_id}/account/configurations",
        additional_matcher=match_request_json,
        text="""
        {
          "dtbp_check": "both",
          "fractional_trading": false,
          "max_margin_multiplier": "4",
          "no_shorting": false,
          "pdt_check": "entry",
          "suspend_trade": false,
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    config.fractional_trading = False

    result = client.update_trade_configuration_for_account(
        account_id=account_id, config=config
    )

    assert reqmock.called_once
    assert isinstance(result, TradeAccountConfiguration)
    assert result.fractional_trading is False


@pytest.mark.parametrize(
    "configurations_cls", [TradingAccountConfigurations, BrokerAccountConfigurations]
)
def test_update_trade_configuration_for_account_accepts_the_generated_configurations(
    reqmock, client: BrokerClient, configurations_cls
):
    # TradeAccountConfiguration's deprecation names the Trading class, while the Broker
    # spec generates its own. Both send only the fields that were set.
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    reqmock.patch(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/trading/accounts/{account_id}/account/configurations",
        text="""
        {
          "dtbp_check": "both",
          "fractional_trading": false,
          "max_margin_multiplier": "4",
          "no_shorting": false,
          "pdt_check": "entry",
          "suspend_trade": true,
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    result = client.update_trade_configuration_for_account(
        account_id=account_id, config=configurations_cls(suspend_trade=True)
    )

    assert reqmock.request_history[0].json() == {"suspend_trade": True}
    assert isinstance(result, TradeAccountConfiguration)


def test_trade_configuration_methods_return_a_configuration_that_is_the_broker_class(
    reqmock, client: BrokerClient
):
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    url = f"{BaseURL.BROKER_SANDBOX.value}/v1/trading/accounts/{account_id}/account/configurations"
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
    update = BrokerAccountConfigurations(no_shorting=False)

    # The result is still the deprecated configuration (the Broker and Trading names
    # are one class), and also the AccountConfigurations the Broker spec documents.
    for result in (
        client.get_trade_configuration_for_account(account_id),
        client.update_trade_configuration_for_account(account_id, update),
    ):
        assert isinstance(result, AccountConfiguration)
        assert isinstance(result, TradeAccountConfiguration)
        assert isinstance(result, BrokerAccountConfigurations)
        assert result.max_margin_multiplier == "4"

    with pytest.raises(TypeError):
        client.get_trade_configuration_for_account(account_id, generated=True)


@pytest.mark.parametrize(
    "configurations_cls", [TradingAccountConfigurations, BrokerAccountConfigurations]
)
def test_update_trade_configuration_for_account_does_not_send_null(
    reqmock, client: BrokerClient, configurations_cls
):
    # None fields marked as set (as model_validate of a response does) must not be
    # sent as null, which could reset those settings.
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    reqmock.patch(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/trading/accounts/{account_id}/account/configurations",
        text="""
        {
          "fractional_trading": false,
          "max_margin_multiplier": "2",
          "no_shorting": false,
          "suspend_trade": true,
          "trade_confirm_email": "all",
          "ptp_no_exception_entry": false
        }
        """,
    )

    configurations = configurations_cls.model_validate(
        {
            "disable_overnight_trading": None,
            "max_options_trading_level": None,
            "suspend_trade": True,
        }
    )
    client.update_trade_configuration_for_account(
        account_id=account_id, config=configurations
    )

    assert reqmock.request_history[0].json() == {"suspend_trade": True}


@pytest.mark.parametrize(
    "configurations_cls", [TradingAccountConfigurations, BrokerAccountConfigurations]
)
def test_update_trade_configuration_for_account_rejects_configurations_without_values(
    reqmock, client: BrokerClient, configurations_cls
):
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"

    with pytest.raises(ValueError, match="nothing to update"):
        client.update_trade_configuration_for_account(
            account_id=account_id,
            config=configurations_cls(disable_overnight_trading=None),
        )

    assert reqmock.call_count == 0


def test_update_trade_configuration_for_account_validates_id(
    reqmock, client: BrokerClient
):
    config = factory.create_dummy_trade_account_configuration()

    with pytest.raises(ValueError):
        client.update_trade_configuration_for_account(
            account_id="not a uuid",
            config=config,
        )

    with pytest.raises(ValueError):
        client.update_trade_configuration_for_account(
            account_id=334,
            config=config,
        )


def test_exercise_options_position_with_symbol_and_commission(
    reqmock, client: BrokerClient
) -> None:
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    symbol_or_contract_id = "SPY240304P00480000"

    reqmock.post(
        f"/v1/trading/accounts/{account_id}/positions/{symbol_or_contract_id}/exercise",
        status_code=204,
    )

    res = client.exercise_options_position_for_account_by_id(
        symbol_or_contract_id=symbol_or_contract_id,
        account_id=account_id,
        commission=0.55,
    )

    assert reqmock.called_once
    assert reqmock.request_history[0].qs == {}
    assert res is None


def test_exercise_options_position_sends_qty(reqmock, client: BrokerClient) -> None:
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    symbol_or_contract_id = "SPY240304P00480000"

    reqmock.post(
        f"/v1/trading/accounts/{account_id}/positions/{symbol_or_contract_id}/exercise",
        status_code=204,
    )

    client.exercise_options_position_for_account_by_id(
        symbol_or_contract_id=symbol_or_contract_id,
        account_id=account_id,
        qty="1",
    )

    assert reqmock.request_history[0].json() == {"qty": "1"}


def test_exercise_options_position_returns_quantities(
    reqmock, client: BrokerClient
) -> None:
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    symbol_or_contract_id = "SPY240304P00480000"

    reqmock.post(
        f"/v1/trading/accounts/{account_id}/positions/{symbol_or_contract_id}/exercise",
        json={"qty_exercised": "1", "qty_remaining": "2"},
    )

    res = client.exercise_options_position_for_account_by_id(
        symbol_or_contract_id=symbol_or_contract_id,
        account_id=account_id,
    )

    assert isinstance(res, OptionExerciseResponse)
    assert res.qty_exercised == "1"
    assert res.qty_remaining == "2"


def test_exercise_options_position_raw_data_returns_dict(reqmock, raw_client) -> None:
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    symbol_or_contract_id = "SPY240304P00480000"
    body = {"qty_exercised": "1", "qty_remaining": "2"}

    reqmock.post(
        f"/v1/trading/accounts/{account_id}/positions/{symbol_or_contract_id}/exercise",
        json=body,
    )

    res = raw_client.exercise_options_position_for_account_by_id(
        symbol_or_contract_id=symbol_or_contract_id,
        account_id=account_id,
    )

    assert res == body


def test_exercise_options_position_empty_body_returns_none(
    reqmock, client: BrokerClient
) -> None:
    account_id = "5fc0795e-1f16-40cc-aa90-ede67c39d7a9"
    symbol_or_contract_id = "SPY240304P00480000"

    reqmock.post(
        f"/v1/trading/accounts/{account_id}/positions/{symbol_or_contract_id}/exercise",
        status_code=200,
        text="",
    )

    res = client.exercise_options_position_for_account_by_id(
        symbol_or_contract_id=symbol_or_contract_id,
        account_id=account_id,
    )

    assert res is None


def test_get_account_by_id_raw_data_keeps_extended_fields(reqmock, raw_client):
    account_id = "2a87c088-ffb6-472b-a4a3-cd9305c8605c"
    reqmock.get(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/accounts/{account_id}",
        json={
            "id": account_id,
            "account_number": "601842165",
            "status": "ACTIVE",
            "currency": "USD",
            "last_equity": "1",
            "created_at": "2022-01-21T21:25:26.470131Z",
            "account_name": "Jamie Doe",
            "allow_instant_ach": True,
            "usd": {"last_equity": "123.45"},
            "disclosures": {"is_discretionary": True},
        },
    )

    account = raw_client.get_account_by_id(account_id)

    assert account["account_name"] == "Jamie Doe"
    assert account["allow_instant_ach"] is True
    assert account["usd"]["last_equity"] == "123.45"
    assert account["disclosures"]["is_discretionary"] is True
