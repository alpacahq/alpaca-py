from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from pydantic import Field, field_serializer, field_validator, model_validator

from alpaca.broker._generated.requests import (
    AcatsCashBalance,
    AcatsContraAccountDetails,
    AcatsEquity,
    AcatsInitiateTransferDetails,
    AcatsInitiateTransferRequest,
    AcatsSecurities,
    AccountCashInterestPatch,
    AccountCashInterestPost,
    AccountCreationRequest,
    AccountDRIPRequest,
    AccountFPSLItemPost,
    AccountFPSLPatch,
    AccountFPSLPost,
    AccountUpdateRequest,
    AdvancedInstructions,
    BatchCreateFundingWalletRequest,
    BatchJournalRequest,
    BatchJournalRequestEntriesInner,
    CreateAccountAgreementRequest,
    CreateAgreementRequest,
    CreateCryptoTransferRequest,
    CreateFundingWalletRecipientBankRequest,
    CreateFundingWalletWithdrawalRequest,
    CreateIFTransferRequest,
    CreateJITSettlementRequest,
    CreateOrderRequest,
    CreateOrderRequestStopLoss,
    CreateOrderRequestTakeProfit,
    CreatePartyAgreementRequest,
    CreateSettlementRequest,
    CreateSimulatedIncomingWireRequest,
    CreateTransferRequest,
    CreateWatchlistRequest,
    CreateWhitelistedAddressRequest,
    ExerciseRequest,
    GetV1TradingAccountsAccountIdOrdersEstimationRequest,
    MLegOrderLeg,
    OAuthTokenRequest,
    OptionsApprovalRequest,
    OwnerDocumentUploadRequest,
    PatchV1AccountsAccountIdOnfidoSdkRequest,
    PatchV1RebalancingPortfoliosPortfolioIdRequest,
    PortfolioWeightRequest,
    PostV1RebalancingPortfoliosRequest,
    PostV1RebalancingRunsRequest,
    PostV1RebalancingRunsRequestAmount,
    PostV1RebalancingSubscriptionsRequest,
    PostV1TradingAccountsAccountIdWatchlistsWatchlistIdRequest,
    ReverseBatchJournalRequest,
    ReverseBatchJournalRequestEntriesInner,
    TokenizationMintRequest,
    TokenizationRedeemRequest,
    TravelRuleInfo,
    TravelRuleManualEntry,
    UpdateOrderRequest,
    UpdateWhitelistedAddressTravelRuleInfoRequest,
)
from alpaca.broker.enums import (
    AccountEntities,
    AccountSubType,
    AccountType,
    AnnouncementCAType,
    BankAccountType,
    BankBankCodeType,
    CalendarSubType,
    CreateACHRelationshipRequestBankAccountType,
    DocumentType,
    DriftBandSubType,
    FeePaymentMethod,
    FundingSource,
    GetAccountActivitiesCategoryParameter,
    GetAllAccountsEntitiesParameter,
    GetAllOrdersForAccountStatusParameter,
    GetAssetsAssetClassParameter,
    GetAssetsStatusParameter,
    GetCorporateAnnouncementsDateTypeParameter,
    GetDocsForAccountTypeParameter,
    GetV1TradingAccountsAccountIdAccountPortfolioHistoryIntradayReportingParameter,
    GetV1TradingAccountsAccountIdAccountPortfolioHistoryPnlResetParameter,
    IdentifierType,
    IdentityFundingSourceInner,
    JournalEntryType,
    JournalStatus,
    LegacyCalendarDateTypeParameter,
    OrderSide,
    OwnerDocumentType,
    PortfolioRunType,
    PortfolioStatus,
    PortfolioWeightRequestType,
    RebalancingConditionsType,
    RunType,
    TaxIdType,
    TradeDocumentType,
    TransferDirection,
    TransferType,
    UploadDocumentMimeType,
    UploadDocumentSubType,
    VisaType,
    WeightType,
)
from alpaca.broker.models.accounts import (
    FPSL,
    AccountDocument,
    Agreement,
    Beneficiary,
    CashInterest,
    Contact,
    Disclosures,
    Identity,
    MinorIdentity,
    TrustedContact,
)
from alpaca.broker.models.documents import W8BenDocument
from alpaca.broker.models.funding import BankAdditionalFields
from alpaca.common._deprecation import (
    deprecate_compatibility_shape as _deprecate_compatibility_shape,
)
from alpaca.common.enums import Sort, SupportedCurrencies
from alpaca.common.models import BaseModel
from alpaca.common.requests import NonEmptyRequest
from alpaca.trading.enums import (
    AccountStatus,
    ActivityCategory,
    ActivityType,
    AssetClass,
    OrderType,
)

# ActivityCategory's deprecation names the Trading enum; the Broker spec has its own
# class with the same values. Both are accepted so either type-checks.
from alpaca.trading.enums import (
    GetAccountActivitiesCategoryParameter as _TradingActivitiesCategory,
)
from alpaca.trading.requests import LimitOrderRequest as BaseLimitOrderRequest
from alpaca.trading.requests import MarketOrderRequest as BaseMarketOrderRequest
from alpaca.trading.requests import OrderRequest as BaseOrderRequest
from alpaca.trading.requests import StopLimitOrderRequest as BaseStopLimitOrderRequest
from alpaca.trading.requests import StopOrderRequest as BaseStopOrderRequest
from alpaca.trading.requests import (
    TrailingStopOrderRequest as BaseTrailingStopOrderRequest,
)

# ############################## Accounts ################################# #


class UploadW8BenDocumentRequest(NonEmptyRequest):
    """
    Attributes:
        content (Optional[str]): A string containing Base64 encoded data to upload. Must be set if `content_data` is not
          set.
        content_data (Optional[W8BenDocument]): The data representing a W8BEN document in field form. Must be set if
          `content` is not set.
        mime_type (UploadDocumentMimeType): The mime type of the data in `content`, or if using `content_data` must be
          UploadDocumentMimeType.JSON. If `content_data` is set this will default to JSON
    """

    # These 2 are purposely undocumented as they should be here for NonEmptyRequest but they shouldn't be touched or
    # set by users since they always need to be set values
    document_type: DocumentType
    document_sub_type: UploadDocumentSubType

    content: Optional[str] = None
    content_data: Optional[W8BenDocument] = None
    mime_type: UploadDocumentMimeType

    def __init__(self, **data) -> None:
        # Always set these to their expected values
        data["document_type"] = DocumentType.W8BEN
        data["document_sub_type"] = UploadDocumentSubType.FORM_W8_BEN

        if (
            "mime_type" not in data
            and "content_data" in data
            and data["content_data"] is not None
        ):
            data["mime_type"] = UploadDocumentMimeType.JSON

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        content_is_none = values.get("content", None) is None
        content_data_is_none = values.get("content_data", None) is None

        if content_is_none and content_data_is_none:
            raise ValueError(
                "You must specify one of either the `content` or `content_data` fields"
            )

        if not content_is_none and not content_data_is_none:
            raise ValueError(
                "You can only specify one of either the `content` or `content_data` fields"
            )

        if values["document_type"] != DocumentType.W8BEN:
            raise ValueError("document_type must be W8BEN.")

        if values["document_sub_type"] != UploadDocumentSubType.FORM_W8_BEN:
            raise ValueError("document_sub_type must be FORM_W8_BEN.")

        if (
            not content_data_is_none
            and values["mime_type"] != UploadDocumentMimeType.JSON
        ):
            raise ValueError("If `content_data` is set then `mime_type` must be JSON")

        return values


def _validate_cash_interest_currencies(value: Any) -> Any:
    """Reject currency keys other than ``USD`` in a ``cash_interest`` mapping.

    The Broker API only defines the ``USD`` program. ``CashInterest`` ignores
    unknown keys so a response with a new currency still parses, but on a request
    that would silently drop a mistyped key such as ``usd`` and enroll the account
    in the default tier.
    """
    if isinstance(value, dict):
        unknown = [str(key) for key in value if key != "USD"]
        if unknown:
            raise ValueError(
                "cash_interest only supports the 'USD' key, got: " + ", ".join(unknown)
            )
    return value


class CreateAccountRequest(NonEmptyRequest):
    """Class used to format data necessary for making a request to create a brokerage account

    Attributes:
        account_type (Optional[AccountType]): The type of account
        account_sub_type (Optional[AccountSubType]): The sub type of account
        contact (Contact): The contact details for the account holder
        identity (Identity): The identity details for the account holder
        disclosures (Disclosures): The account holder's political disclosures
        agreements (List[Agreement]): The agreements the account holder has signed
        documents (List[Union[AccountDocument, UploadW8BenDocumentRequest]]): The documents the account holder has submitted
        trusted_contact (TrustedContact): The account holder's trusted contact details
        minor_identity (Optional[MinorIdentity]): Identity of the minor. Required for a custodial account.
        cash_interest (Optional[CashInterest]): USD cash interest enrollment. To enroll in a
            non-default APR tier, pass only ``apr_tier_name`` and do not set ``status``. When
            omitted, the default APR tier is used if one is defined. Use the ``USD`` key: a
            dict with any other key is rejected, and a ``CashInterest`` instance ignores
            unknown fields, so construct it with ``USD=``.
    """

    account_type: Optional[Union[AccountType, str]] = None
    account_sub_type: Optional[Union[AccountSubType, str]] = None
    contact: Contact
    identity: Identity
    disclosures: Disclosures
    agreements: List[Agreement]
    documents: Optional[List[Union[AccountDocument, UploadW8BenDocumentRequest]]] = None
    trusted_contact: Optional[TrustedContact] = None
    currency: Optional[SupportedCurrencies] = None  # None = USD
    enabled_assets: Optional[List[AssetClass]] = None  # None = Default to server
    minor_identity: Optional[MinorIdentity] = None
    cash_interest: Optional[CashInterest] = None

    @field_validator("cash_interest", mode="before")
    @classmethod
    def validate_cash_interest_currencies(cls, value: Any) -> Any:
        return _validate_cash_interest_currencies(value)

    @model_validator(mode="before")
    def validate_parameters_only_optional_in_response(cls, values: dict) -> dict:
        """
        Validate parameters that are optional in the response but not in the request.

        ``Contact.phone_number`` is optional on ``POST /v1/accounts``. The Broker
        schema types it as string or null and does not list it as required.
        """
        nullable_fields_by_model = {
            "identity": ["date_of_birth"],
            "disclosures": [
                "is_control_person",
                "is_affiliated_exchange_or_finra",
                "is_politically_exposed",
            ],
        }
        for model, fields in nullable_fields_by_model.items():
            for field in fields:
                if dict(values[model]).get(field, None) is None:
                    raise ValueError(f"{field} is required to create a new account.")
        return values


class UpdatableContact(Contact):
    """
    An extended version of Contact that has all fields as optional, so you don't need to specify all fields if you only
    want to update a subset of them.

    Attributes:
        email_address (Optional[str]): The user's email address
        phone_number (Optional[str]): The user's phone number. It should include the country code.
        street_address (Optional[List[str]]): The user's street address lines.
        unit (Optional[str]): The user's apartment unit, if any.
        city (Optional[str]): The city the user resides in.
        state (Optional[str]): The state the user resides in. This is required if country is 'USA'.
        postal_code (Optional[str]): The user's postal
        country (Optional[str]): The country the user resides in. 3 letter country code is permissible.
    """

    # override the non-optional fields to now be optional
    email_address: Optional[str] = None
    phone_number: Optional[str] = None
    street_address: Optional[List[str]] = None
    city: Optional[str] = None


# We don't extend the Identity model because we have to remove fields, not all of them are updatable
class UpdatableIdentity(NonEmptyRequest):
    """
       This class is a subset version of Identity. Currently, not all fields on accounts are modifiable so this class
       represents which ones are modifiable on the `identity` field of an account when making an
       BrokerClient::update_account call.

       Also has all fields as optional, so you don't need to specify all fields if you only want to update a subset

    Attributes:
           given_name (Optional[str]): The user's first name
           middle_name (Optional[str]): The user's middle name, if any
           family_name (Optional[str]): The user's last name
           date_of_birth (Optional[str]): The user's date of birth in ``YYYY-MM-DD`` format
           tax_id (Optional[str]): The user's country specific tax id, required if tax_id_type is provided
           tax_id_type (Optional[TaxIdType]): The tax_id_type for the tax_id provided, required if tax_id provided
           country_of_citizenship (Optional[str]): The country the user is a citizen
           country_of_birth (Optional[str]): The country the user was born
           country_of_tax_residence (Optional[str]): The country the user files taxes
           visa_type (Optional[VisaType]): Only used to collect visa types for users residing in the USA.
           visa_expiration_date (Optional[str]): The date of expiration for visa, Required if visa_type is set.
           date_of_departure_from_usa (Optional[str]): Required if visa_type = B1 or B2
           permanent_resident (Optional[bool]): Only used to collect permanent residence status in the USA.
           funding_source (Optional[List[FundingSource]]): How the user will fund their account
           annual_income_min (Optional[float]): The minimum of the user's income range
           annual_income_max (Optional[float]): The maximum of the user's income range
           liquid_net_worth_min (Optional[float]): The minimum of the user's liquid net worth range
           liquid_net_worth_max (Optional[float]): The maximum of the user's liquid net worth range
           total_net_worth_min (Optional[float]): The minimum of the user's total net worth range
           total_net_worth_max (Optional[float]): The maximum of the user's total net worth range
    """

    given_name: Optional[str] = None
    middle_name: Optional[str] = None
    family_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    tax_id: Optional[str] = None
    tax_id_type: Optional[TaxIdType] = None
    country_of_citizenship: Optional[str] = None
    country_of_birth: Optional[str] = None
    country_of_tax_residence: Optional[str] = None
    visa_type: Optional[VisaType] = None
    visa_expiration_date: Optional[str] = None
    date_of_departure_from_usa: Optional[str] = None
    permanent_resident: Optional[bool] = None
    funding_source: Optional[List[Union[FundingSource, IdentityFundingSourceInner]]] = (
        None
    )
    annual_income_min: Optional[float] = None
    annual_income_max: Optional[float] = None
    liquid_net_worth_min: Optional[float] = None
    liquid_net_worth_max: Optional[float] = None
    total_net_worth_min: Optional[float] = None
    total_net_worth_max: Optional[float] = None


class UpdatableDisclosures(Disclosures):
    """
    An extended version of Disclosures that has all fields as optional, so you don't need to specify all fields if you
    only want to update a subset of them.

    Attributes:
        is_control_person (Optional[bool]): Whether user holds a controlling position in a publicly traded company
        is_affiliated_exchange_or_finra (Optional[bool]): If user is affiliated with any exchanges or FINRA
        is_politically_exposed (Optional[bool]): If user is politically exposed
        immediate_family_exposed (Optional[bool]): If user’s immediate family member is either politically exposed or holds a control position.
        employment_status (Optional[Union[EmploymentStatus, DisclosuresEmploymentStatus]]):
          The employment status of the user. ``EmploymentStatus`` is listed first, so
          ``EMPLOYED`` parses as that enum. ``employed`` parses as
          ``DisclosuresEmploymentStatus``.
        employer_name (Optional[str]): The user's employer's name, if any
        employer_address (Optional[str]): The user's employer's address, if any
        employment_position (Optional[str]): The user's employment position, if any
    """

    is_control_person: Optional[bool] = None
    is_affiliated_exchange_or_finra: Optional[bool] = None
    is_politically_exposed: Optional[bool] = None
    immediate_family_exposed: Optional[bool] = None


class UpdatableTrustedContact(TrustedContact):
    """
    An extended version of TrustedContact that has all fields as optional, so you don't need to specify all fields if
    you only want to update a subset of them.

    Attributes:
        given_name (Optional[str]): The first name of the user's trusted contact
        family_name (Optional[str]): The last name of the user's trusted contact
        email_address (Optional[str]): The email address of the user's trusted contact
        phone_number (Optional[str]): The email address of the user's trusted contact
        city (Optional[str]): The email address of the user's trusted contact
        state (Optional[str]): The email address of the user's trusted contact
        postal_code (Optional[str]): The email address of the user's trusted contact
        country (Optional[str]): The email address of the user's trusted contact
        street_address (Optional[Union[List[str], str]]): Street address. The Broker API stores an array of strings, and a parsed response keeps that array as a list. A string still works and is stored as a string, but it is deprecated and will be removed in the next release; it is sent as a one-item list.
    """

    # only need to override these 2 as other fields were already optional
    given_name: Optional[str] = None
    family_name: Optional[str] = None

    # override the parent and set a new root field_validator that just allows all
    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        """Override parent method to allow null contact info"""
        return values


class UpdateAccountRequest(NonEmptyRequest):
    """
    Represents the data allowed in a request to update an Account. Note not all fields of an account
    are currently modifiable so this model uses models that represent the subset of modifiable fields.

    Attributes:
        contact (Optional[UpdatableContact]): Contact details to update to
        identity (Optional[UpdatableIdentity]): Identity details to update to
        disclosures (Optional[UpdatableDisclosures]): Disclosure details to update to
        trusted_contact (Optional[UpdatableTrustedContact]): TrustedContact details to update to
        agreements (Optional[List[Agreement]]): Agreements to add or revise
        allow_instant_ach (Optional[bool]): Whether the partner enables Instant ACH
        beneficiaries (Optional[List[Beneficiary]]): IRA beneficiaries
        cash_interest (Optional[CashInterest]): USD cash interest enrollment. To enroll or change
            the APR tier, pass only ``apr_tier_name``. To unenroll, pass ``status="INACTIVE"``.
            Use the ``USD`` key: a dict with any other key is rejected, and a ``CashInterest``
            instance ignores unknown fields, so construct it with ``USD=``.
        enabled_assets (Optional[List[AssetClass]]): Asset classes enabled on the account
        fpsl (Optional[FPSL]): Fully Paid Securities Lending configuration
    """

    contact: Optional[UpdatableContact] = None
    identity: Optional[UpdatableIdentity] = None
    disclosures: Optional[UpdatableDisclosures] = None
    trusted_contact: Optional[UpdatableTrustedContact] = None
    agreements: Optional[List[Agreement]] = None
    allow_instant_ach: Optional[bool] = None
    beneficiaries: Optional[List[Beneficiary]] = None
    cash_interest: Optional[CashInterest] = None
    enabled_assets: Optional[List[AssetClass]] = None
    fpsl: Optional[FPSL] = None

    @field_validator("cash_interest", mode="before")
    @classmethod
    def validate_cash_interest_currencies(cls, value: Any) -> Any:
        return _validate_cash_interest_currencies(value)


class ListAccountsRequest(NonEmptyRequest):
    """
    Represents the values you can specify when making a request to list accounts

    Attributes:
        query (Optional[str]): Pass space-delimited tokens. The response will contain accounts that match with each of
         the tokens (logical AND). A match means the token is present in either the account’s associated account number,
         phone number, name, or e-mail address (logical OR).
        created_before (Optional[datetime]): Accounts that were created before this date
        created_after (Optional[datetime]): Accounts that were created after this date
        status (Optional[AccountStatus]): Accounts that have their status field as one of these
        sort (Sort, optional): The chronological order of response based on the submission time. Defaults to DESC.
        entities (Optional[List[AccountEntities]]): By default, this endpoint doesn't return all information for each
         account to save space in the response. This field lets you specify what additional information you want to be
         included on each account.

         ie, specifying [IDENTITY, CONTACT] would ensure that each returned account has its `identity` and `contact`
         fields filled out.
    """

    query: Optional[str] = None
    created_before: Optional[datetime] = None
    created_after: Optional[datetime] = None
    status: Optional[List[AccountStatus]] = None
    sort: Sort
    entities: Optional[
        List[Union[AccountEntities, GetAllAccountsEntitiesParameter]]
    ] = None

    def __init__(self, *args, **kwargs):
        # The api itself actually defaults to DESC, but this way our docs won't be incorrect if the api changes under us
        if "sort" not in kwargs or kwargs["sort"] is None:
            kwargs["sort"] = Sort.DESC

        super().__init__(*args, **kwargs)


class GetAccountActivitiesRequest(NonEmptyRequest):
    """
    Represents the filtering values you can specify when getting AccountActivities for an Account

    **Notes on pagination and the `page_size` and `page_token` fields**.

    The BrokerClient::get_account_activities function by default will automatically handle the pagination of results
    for you to get all results at once. However, if you're requesting a very large amount of results this can use a
    large amount of memory and time to gather all the results. If you instead want to handle
    pagination yourself `page_size` and `page_token` are how you would handle this.

    Say you put in a request with `page_size` set to 4, you'll only get 4 results back to get
    the next "page" of results you would set `page_token` to be the `id` field of the last Activity returned in the
    result set.

    This gets more indepth if you start specifying the `sort` field as well. If specified with a direction of Sort.DESC,
    for example, the results will end before the activity with the specified ID. However, specified with a direction of
    Sort.ASC, results will begin with the activity immediately after the one specified.

    Also, to note if `date` is not specified, the default and maximum `page_size` value is 100. If `date` is specified,
    the default behavior is to return all results, and there is no maximum page size; page size is still supported in
    this state though.

    Please see https://docs.alpaca.markets/us/reference/getaccountactivities
    for more information

    Attributes:
        account_id (Optional[Union[UUID, str]]): Specifies to filter to only activities for this Account
        activity_types (Optional[List[ActivityType]]): A list of ActivityType's to filter results down to.
          Cannot be combined with ``category``.
        category (Optional[Union[ActivityCategory, GetAccountActivitiesCategoryParameter]]): ``trade_activity`` or
          ``non_trade_activity``. The Trading and Broker GetAccountActivitiesCategoryParameter are both accepted.
          Cannot be combined with ``activity_types``.
        order_id (Optional[UUID]): Restrict results to this order.
        date (Optional[datetime]): Filter to Activities only on this date.
        until (Optional[datetime]): Filter to Activities before this date. Cannot be used if `date` is also specified.
        after (Optional[datetime]): Filter to Activities after this date. Cannot be used if `date` is also specified.
        direction (Optional[Sort]): Which direction to sort results in. Defaults to Sort.DESC
        page_size (Optional[int]): The maximum number of entries to return in the response
        page_token (Optional[Union[UUID, str]]): If you're not using the built-in pagination this field is what you
          would use to mark the end of the results of your last page.
    """

    account_id: Optional[Union[UUID, str]] = None
    activity_types: Optional[List[ActivityType]] = None
    category: Optional[
        Union[
            ActivityCategory,
            GetAccountActivitiesCategoryParameter,
            _TradingActivitiesCategory,
        ]
    ] = None
    order_id: Optional[UUID] = None
    date: Optional[datetime] = None
    until: Optional[datetime] = None
    after: Optional[datetime] = None
    direction: Optional[Sort] = None
    page_size: Optional[int] = None
    page_token: Optional[Union[UUID, str]] = None

    def __init__(self, *args, **kwargs):
        if "account_id" in kwargs and type(kwargs["account_id"]) == str:
            kwargs["account_id"] = UUID(kwargs["account_id"])

        super().__init__(*args, **kwargs)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        """Verify that certain conflicting params aren't set"""

        date_set = "date" in values and values["date"] is not None
        after_set = "after" in values and values["after"] is not None
        until_set = "until" in values and values["until"] is not None

        if date_set and after_set:
            raise ValueError("Cannot set date and after at the same time")

        if date_set and until_set:
            raise ValueError("Cannot set date and until at the same time")

        category_set = values.get("category") is not None
        activity_types = values.get("activity_types")
        activity_types_set = activity_types is not None and activity_types != []
        if category_set and activity_types_set:
            raise ValueError("Cannot set category and activity_types at the same time")

        return values

    @field_serializer("activity_types")
    def serialize_activity_types(self, activity_types: Optional[List[ActivityType]]):
        if activity_types:
            return ",".join([t.value for t in activity_types])


# ############################## Documents ################################# #


class GetTradeDocumentsRequest(NonEmptyRequest):
    """
    Represents the various filters you can specify when making a call to get TradeDocuments for an Account

    Attributes:
        start (Optional[Union[date, str]]): Filter to TradeDocuments created after this Date. str values will attempt to
          be upcast into date instances. Format must be in YYYY-MM-DD.
        end (Optional[Union[date, str]]): Filter to TradeDocuments created before this Date. str values will attempt to
          be upcast into date instances. Format must be in YYYY-MM-DD.
        type (Optional[Union[TradeDocumentType, GetDocsForAccountTypeParameter]]): Filter to only these types of
          TradeDocuments
    """

    start: Optional[Union[date, str]] = None
    end: Optional[Union[date, str]] = None
    type: Optional[Union[TradeDocumentType, GetDocsForAccountTypeParameter]] = None

    def __init__(self, **data) -> None:
        if "start" in data and isinstance(data["start"], str):
            data["start"] = date.fromisoformat(data["start"])

        if "end" in data and isinstance(data["end"], str):
            data["end"] = date.fromisoformat(data["end"])

        super().__init__(**data)

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        if (
            "start" in values
            and values["start"] is not None
            and "end" in values
            and values["end"] is not None
            and values["start"] > values["end"]
        ):
            raise ValueError("start must not be after end!!")

        return values


class UploadDocumentRequest(NonEmptyRequest):
    """
    Attributes:
        document_type (Union[DocumentType, OwnerDocumentType]): The type of document you are uploading
        document_sub_type (Optional[UploadDocumentSubType]): If supported for the corresponding `document_type` this
          field allows you to specify a sub type to be even more specific.
        content (str): A string containing Base64 encoded data to upload.
        mime_type (UploadDocumentMimeType): The mime type of the data in `content`
    """

    document_type: Union[DocumentType, OwnerDocumentType]
    document_sub_type: Optional[UploadDocumentSubType] = None
    content: str
    mime_type: UploadDocumentMimeType

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        if values["document_type"] == DocumentType.W8BEN:
            raise ValueError(
                "Error please use the UploadW8BenDocument class for uploading W8BEN documents"
            )

        if values.get("document_sub_type", None) == UploadDocumentSubType.FORM_W8_BEN:
            raise ValueError(
                "Error please use the UploadW8BenDocument class for uploading W8BEN documents"
            )

        return values


# ############################## Banking and Transfers ################################# #


@_deprecate_compatibility_shape
class CreateACHRelationshipRequest(NonEmptyRequest):
    """
    Attributes:
        account_owner_name (str): The name of the ACH account owner for the relationship that is being created.
        bank_account_type (BankAccountType): Specifies the type of bank account for the ACH relationship that is being
          created.
        bank_account_number (str): The bank account number associated with the ACH relationship.
        bank_routing_number (str): THe bank routing number associated with the ACH relationship.
        nickname (Optional[str]): Optionally specify a nickname to assign to the created ACH relationship.
        instant (Optional[bool]): Whether to create an instant ACH relationship.
        processor_token (Optional[str]): Plaid processor token. Can be sent together with the bank account fields.
    """

    account_owner_name: str
    bank_account_type: Union[
        BankAccountType, CreateACHRelationshipRequestBankAccountType
    ]
    bank_account_number: str  # TODO: Validate bank account number format.
    bank_routing_number: str  # TODO: Validate bank routing number format.
    nickname: Optional[str] = None
    instant: Optional[bool] = None
    processor_token: Optional[str] = None


class CreatePlaidRelationshipRequest(NonEmptyRequest):
    """
    This request is made following the Plaid bank account link user flow.

    Upon the user completing their connection with Plaid, a public token specific to the user is returned by Plaid. This
    token is used to get an Alpaca processor token via Plaid's /processor/token/create endpoint, which is subsequently
    used by this endpoint to transfer the user's Plaid information to Alpaca.

    Attributes:
        processor_token (str): The processor token that is specific to Alpaca and was returned by Plaid.
    """

    processor_token: str


@_deprecate_compatibility_shape
class CreateBankRequest(NonEmptyRequest):
    """
    Attributes:
        name (str): The name of the recipient bank.
        bank_code_type (IdentifierType): Specifies the type of the bank (international or domestic). See
          enums.IdentifierType for more details.
        bank_code (str): The 9-digit ABA routing number (domestic) or bank identifier code (BIC, international).
        account_number (str): The bank account number.
        country (Optional[str]): The country of the bank, if and only if creating an international bank account
          connection.
        state_province (Optional[str]): The state/province of the bank, if and only if creating an international bank
          account connection.
        postal_code (Optional[str]): The postal code of the bank, if and only if creating an international bank account
          connection.
        city (Optional[str]): The city of the bank, if and only if creating an international bank account connection.
        street_address (Optional[str]): The street address of the bank, if and only if creating an international bank
          account connection.
        extra_fields (Optional[BankAdditionalFields]): Intermediary-bank instructions for an international wire.
    """

    name: str
    bank_code_type: Union[IdentifierType, BankBankCodeType]
    bank_code: str
    account_number: str
    country: Optional[str] = None
    state_province: Optional[str] = None
    postal_code: Optional[str] = None
    city: Optional[str] = None
    street_address: Optional[str] = None
    extra_fields: Optional[BankAdditionalFields] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        if "bank_code_type" not in values:
            # Bank code type was not valid, so a ValueError will be thrown regardless.
            return values

        international_parameters = [
            "country",
            "state_province",
            "postal_code",
            "city",
            "street_address",
        ]

        bank_code_type = values["bank_code_type"]
        if bank_code_type == IdentifierType.ABA:
            for international_param in international_parameters:
                if (
                    international_param in values
                    and values[international_param] is not None
                ):
                    raise ValueError(
                        f"You may only specify the {international_param} for international bank accounts."
                    )
        elif bank_code_type == IdentifierType.BIC:
            for international_param in international_parameters:
                if (
                    international_param not in values
                    or values[international_param] is None
                ):
                    raise ValueError(
                        f"You must specify the {international_param} for international bank accounts."
                    )

        return values


class TransferIRATaxWithholding(NonEmptyRequest):
    """
    IRA tax withholding sent when creating a transfer.

    Attributes:
        fed_pct (Optional[str]): Federal withholding percent.
        state_pct (Optional[str]): State withholding percent.
    """

    fed_pct: Optional[str] = None
    state_pct: Optional[str] = None


class TransferIRA(NonEmptyRequest):
    """
    IRA instructions sent when creating a transfer.

    Attributes:
        distribution_reason (Optional[str]): Reason for the IRA distribution.
        tax_withholding (Optional[TransferIRATaxWithholding]): Federal and state withholding percents.
        tax_year (Optional[str]): Tax year the distribution applies to.
    """

    distribution_reason: Optional[str] = None
    tax_withholding: Optional[TransferIRATaxWithholding] = None
    tax_year: Optional[str] = None


class _CreateTransferRequest(NonEmptyRequest):
    """
    Attributes:
        amount (str): Amount of transfer, must be > 0. Any applicable fees will be deducted from this value.
        direction (TransferDirection): Direction of the transfer.
        fee_payment_method (Optional[FeePaymentMethod]): Determines how any applicable fees will be paid. Default value
          is invoice.
        ira (Optional[TransferIRA]): IRA contribution or distribution instructions. The Broker API
          requires this when the account is an IRA account, for both ACH and wire transfers. Omit it
          for a non-IRA transfer.
    """

    amount: str
    direction: TransferDirection
    fee_payment_method: Optional[FeePaymentMethod] = None
    ira: Optional[TransferIRA] = None

    @field_validator("amount")
    def amount_must_be_positive(cls, value: str) -> str:
        if float(value) <= 0:
            raise ValueError("You must provide an amount > 0.")
        return value


class CreateACHTransferRequest(_CreateTransferRequest):
    """
    Attributes:
        transfer_type (TransferType): Type of the transfer.
        relationship_id (Optional[UUID]): ID of the relationship to use for the transfer, required for ACH transfers.
        ira (Optional[TransferIRA]): IRA contribution or distribution instructions. Omit for a non-IRA transfer.
    """

    relationship_id: UUID
    transfer_type: TransferType = TransferType.ACH

    @field_validator("transfer_type")
    def transfer_type_must_be_ach(cls, value: TransferType) -> TransferType:
        if value != TransferType.ACH:
            raise ValueError(
                "Transfer type must be TransferType.ACH for ACH transfer requests."
            )
        return value


class CreateBankTransferRequest(_CreateTransferRequest):
    """
    Attributes:
        bank_id (UUID): ID of the bank to use for the transfer, required for wire transfers.
        additional_information (Optional[str]): Additional wire transfer details.
        ira (Optional[TransferIRA]): IRA contribution or distribution instructions. Omit for a non-IRA transfer.
    """

    bank_id: UUID
    transfer_type: TransferType = TransferType.WIRE
    additional_information: Optional[str] = None

    @field_validator("transfer_type")
    def transfer_type_must_be_wire(cls, value: TransferType) -> TransferType:
        if value != TransferType.WIRE:
            raise ValueError(
                "Transfer type must be TransferType.WIRE for bank transfer requests."
            )
        return value


class GetTransfersRequest(NonEmptyRequest):
    """
    Attributes:
        direction: Optionally filter for transfers of only a single TransferDirection.
    """

    direction: Optional[TransferDirection] = None
    limit: Optional[int] = None
    offset: Optional[int] = None


# ############################## Orders ################################# #


class OrderRequest(BaseOrderRequest):
    """
    See base alpaca.trading.requests.OrderRequest model for more information.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[float]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        commission (Optional[float]): The dollar value commission you want to charge the end user.
    """

    commission: Optional[float] = None
    currency: Optional[SupportedCurrencies] = None  # None = USD

    @model_validator(mode="before")
    def order_type_must_be_market_for_lct(
        cls, values: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Order type must always be market if currency is not USD.
        See https://docs.alpaca.markets/us/docs/local-currency-trading-lct#submit-order
        """
        if (
            values.get("type") != OrderType.MARKET
            and "currency" in values
            and values.get("currency", SupportedCurrencies.USD)
            != SupportedCurrencies.USD
        ):
            raise ValueError(
                "Order type must be OrderType.MARKET if the order is in a local currency."
            )
        return values


class MarketOrderRequest(BaseMarketOrderRequest):
    """
    See base alpaca.trading.requests.MarketOrderRequest model for more information.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[float]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        commission (Optional[float]): The dollar value commission you want to charge the end user.
    """

    commission: Optional[float] = None


class LimitOrderRequest(BaseLimitOrderRequest):
    """
    See base alpaca.trading.requests.LimitOrderRequest model for more information.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[float]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        limit_price (float): The worst fill price for a limit or stop limit order.
        commission (Optional[float]): The dollar value commission you want to charge the end user.
    """

    commission: Optional[float] = None


class StopOrderRequest(BaseStopOrderRequest):
    """
    See base alpaca.trading.requests.StopOrderRequest model for more information.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[float]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        stop_price (float): The price at which the stop order is converted to a market order or a stop limit
            order is converted to a limit order.
        commission (Optional[float]): The dollar value commission you want to charge the end user.
    """

    commission: Optional[float] = None


class StopLimitOrderRequest(BaseStopLimitOrderRequest):
    """
    See base alpaca.trading.requests.StopLimitOrderRequest model for more information.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[float]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        stop_price (float): The price at which the stop order is converted to a market order or a stop limit
            order is converted to a limit order.
        limit_price (float): The worst fill price for a limit or stop limit order.
        commission (Optional[float]): The dollar value commission you want to charge the end user
    """

    commission: Optional[float] = None


class TrailingStopOrderRequest(BaseTrailingStopOrderRequest):
    """
    See base alpaca.trading.requests.TrailingStopOrderRequest model for more information.

    Attributes:
        symbol (str): The symbol identifier for the asset being traded
        qty (Optional[float]): The number of shares to trade. Fractional qty for stocks only with market orders.
        notional (Optional[float]): The base currency value of the shares to trade. For stocks, only works with MarketOrders.
            **Does not work with qty**.
        side (OrderSide): Whether the order will buy or sell the asset.
        type (OrderType): The execution logic type of the order (market, limit, etc).
        time_in_force (TimeInForce): The expiration logic of the order.
        extended_hours (Optional[bool]): Whether the order can be executed during extended hours.
        client_order_id (Optional[float]): A string to identify which client submitted the order.
        order_class (Optional[OrderClass]): The class of the order. Simple orders have no other legs.
        take_profit (Optional[TakeProfitRequest]): For orders with multiple legs, an order to exit a profitable trade.
        stop_loss (Optional[StopLossRequest]): For orders with multiple legs, an order to exit a losing trade.
        trail_price (Optional[float]): The absolute price difference by which the trailing stop will trail.
        trail_percent (Optional[float]): The percent price difference by which the trailing stop will trail.
        commission (Optional[float]): The dollar value commission you want to charge the end user.
    """

    commission: Optional[float] = None


# ############################## Journals ################################# #


@_deprecate_compatibility_shape
class CreateJournalRequest(NonEmptyRequest):
    """
    Data for request to initiate a single journal.

    Attributes:
        to_account (UUID): The account ID that received the journal.
        from_account (UUID): The account ID that initiates the journal.
        entry_type (JournalEntryType): Whether the journal is a cash or security journal.
        symbol (Optional[str]): For security journals, the symbol identifier of the security being journaled.
        qty (Optional[float]): For security journals, the quantity of the security being journaled.
        amount (Optional[float]): For cash journals, the total cash amount journaled in USD.
        description (Optional[str]): Journal description. It can include fixtures for sandbox API.
        transmitter_name (Optional[str]): For cash journals, travel rule related name info.
        transmitter_account_number (Optional[str]): For cash journals, travel rule account number info.
        transmitter_address (Optional[str]): For cash journals, travel rule related address info.
        transmitter_financial_institution (Optional[str]): For cash journals, travel rule related institution info.
        transmitter_timestamp (Optional[str]): For cash journals, travel rule related timestamp info.
    """

    from_account: UUID
    entry_type: JournalEntryType
    to_account: UUID
    amount: Optional[float] = None
    symbol: Optional[str] = None
    qty: Optional[float] = None
    description: Optional[str] = None
    transmitter_name: Optional[str] = None
    transmitter_account_number: Optional[str] = None
    transmitter_address: Optional[str] = None
    transmitter_financial_institution: Optional[str] = None
    transmitter_timestamp: Optional[str] = None
    currency: Optional[SupportedCurrencies] = None  # None = USD

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        entry_type = values.get("entry_type")
        symbol = values.get("symbol")
        qty = values.get("qty")
        amount = values.get("amount")

        # amount is for cash journals, symbol and qty are for security journals
        # they are mutually exclusive
        if entry_type is not None and entry_type == JournalEntryType.JNLC:
            if symbol or qty:
                raise ValueError("Symbol and qty are reserved for security journals.")

            if not amount:
                raise ValueError("Cash journals must contain an amount to transfer.")

        if entry_type is not None and entry_type == JournalEntryType.JNLS:
            if amount:
                raise ValueError("Amount is reserved for cash journals.")

            if not symbol or not qty:
                raise ValueError(
                    "Security journals must contain a symbol and corresponding qty to transfer."
                )

        return values


class BatchJournalRequestEntry(NonEmptyRequest):
    """
    Entry in batch journal request.

    Attributes:
        to_account (UUID): Account to fund in batch journal request.
        amount (Union[str, float]): The cash amount in USD to fund by.
        currency (Optional[str]): Currency code for the entry.
        qty (Optional[str]): Security quantity as a decimal string. Allowed alongside ``amount``.
        symbol (Optional[str]): Security symbol. Allowed alongside ``amount``.
        description (Optional[str]): Journal description.
        transmitter_name (Optional[str]): For cash journals, travel rule related name info.
        transmitter_account_number (Optional[str]): For cash journals, travel rule account number info.
        transmitter_address (Optional[str]): For cash journals, travel rule related address info.
        transmitter_financial_institution (Optional[str]): For cash journals, travel rule related institution info.
        transmitter_timestamp (Optional[str]): For cash journals, travel rule related timestamp info.
    """

    to_account: UUID
    amount: Union[str, float]
    currency: Optional[str] = None
    qty: Optional[str] = None
    symbol: Optional[str] = None
    description: Optional[str] = None
    transmitter_name: Optional[str] = None
    transmitter_account_number: Optional[str] = None
    transmitter_address: Optional[str] = None
    transmitter_financial_institution: Optional[str] = None
    transmitter_timestamp: Optional[str] = None


class ReverseBatchJournalRequestEntry(NonEmptyRequest):
    """
    Entry in reverse batch journal request.

    Attributes:
        from_account (UUID): Account from fund in batch journal request.
        amount (Union[str, float]): The cash amount in USD to fund by.
        description (Optional[str]): Journal description.
        transmitter_name (Optional[str]): For cash journals, travel rule related name info.
        transmitter_account_number (Optional[str]): For cash journals, travel rule account number info.
        transmitter_address (Optional[str]): For cash journals, travel rule related address info.
        transmitter_financial_institution (Optional[str]): For cash journals, travel rule related institution info.
        transmitter_timestamp (Optional[str]): For cash journals, travel rule related timestamp info.
    """

    from_account: UUID
    amount: Union[str, float]
    description: Optional[str] = None
    transmitter_name: Optional[str] = None
    transmitter_account_number: Optional[str] = None
    transmitter_address: Optional[str] = None
    transmitter_financial_institution: Optional[str] = None
    transmitter_timestamp: Optional[str] = None


class CreateBatchJournalRequest(NonEmptyRequest):
    """
    This model represents the fields you can specify when creating
    a request of many Journals out of one account to many others at once.

    Currently, batch journals are only enabled on cash journals.

    Attributes:
        entry_type (JournalEntryType): The type of journal transfer. Batch journals remain ``JNLC``.
        from_account (UUID): The originator of funds. Most likely is your Sweep Firm Account
        entries (List[BatchJournalRequestEntry]): List of journals to execute.
        correspondent (Optional[str]): The 4-character correspondent code.
    """

    entry_type: JournalEntryType
    from_account: UUID
    entries: List[BatchJournalRequestEntry]
    correspondent: Optional[str] = None


class CreateReverseBatchJournalRequest(NonEmptyRequest):
    """
    This model represents the fields you can specify when creating
    a request of many Journals into one account from many other accounts at once.

    Currently, reverse batch journals are only enabled on cash journals.

    Attributes:
        entry_type (JournalEntryType): The type of journal transfer.
        to_account (UUID): The destination of funds. Most likely is your Sweep Firm Account
        entries (List[BatchJournalRequestEntry]): List of journals to execute.
    """

    entry_type: JournalEntryType
    to_account: UUID
    entries: List[ReverseBatchJournalRequestEntry]


class GetJournalsRequest(NonEmptyRequest):
    """
    This model represents the fields you can specify when querying from the list of all journals.

    Attributes:
        after (Optional[date]): Journal creation dates after this date.
        before (Optional[date]): Journal creation dates before this date.
        status (Optional[JournalStatus]): Only journals with this status.
        entry_type (Optional[JournalEntryType]): Only journals with this entry type.
        to_account (Optional[UUID]): Only journals to this account.
        from_account (Optional[UUID]): Only journals from this account.
        limit (Optional[int]): Maximum number of journals to return.
    """

    after: Optional[date] = None
    before: Optional[date] = None
    status: Optional[JournalStatus] = None
    entry_type: Optional[JournalEntryType] = None
    to_account: Optional[UUID] = None
    from_account: Optional[UUID] = None
    limit: Optional[int] = None


class GetEventsRequest(NonEmptyRequest):
    """
    Represents the filters you can apply when subscribing to a Broker API events SSE stream.

    ``since``/``until``, ``since_id``/``until_id``, and ``since_ulid``/``until_ulid`` are mutually
    exclusive ways of specifying where in the event history to start. Prefer ``since_ulid``/``until_ulid``.

    Attributes:
        id (Optional[str]): Only return the event with this id. Opt-in v2 event calls
          reject this field because their endpoints do not support it.
        since (Optional[Union[date, str]]): Only return events at or after this date (``YYYY-MM-DD``).
        until (Optional[Union[date, str]]): Only return events at or before this date (``YYYY-MM-DD``).
        since_id (Optional[int]): Only return events at or after this id. Deprecated and available only to
          select broker partners; will be removed in a future release, before the 2027-02-15 sunset.
          Use since_ulid instead.
        until_id (Optional[int]): Only return events at or before this id. Deprecated and available only to
          select broker partners; will be removed in a future release, before the 2027-02-15 sunset.
          Use until_ulid instead.
        since_ulid (Optional[str]): Only return events at or after this ULID. v2 events
          endpoints take ULIDs as ``since_id`` instead. ``BrokerClient`` renames it for v2
          when the call sets ``include_event_id=True`` or passes an explicit
          ``api_version`` to ``get_trade_events`` or ``get_journal_events``. Other calls
          send it as ``since_ulid``, which v2 endpoints do not recognize, so on a client
          built with ``api_version="v2"`` pass ``include_event_id=True``.
        until_ulid (Optional[str]): Only return events at or before this ULID. Renamed to
          ``until_id`` for v2 in the same cases as ``since_ulid``.
    """

    id: Optional[str] = None
    since: Optional[Union[date, str]] = None
    until: Optional[Union[date, str]] = None
    since_id: Optional[int] = Field(
        default=None,
        deprecated=(
            "GetEventsRequest.since_id is deprecated and will be removed in a future release, "
            "before the 2027-02-15 sunset. It is available only to select broker partners. "
            "Use since_ulid instead."
        ),
    )
    until_id: Optional[int] = Field(
        default=None,
        deprecated=(
            "GetEventsRequest.until_id is deprecated and will be removed in a future release, "
            "before the 2027-02-15 sunset. It is available only to select broker partners. "
            "Use until_ulid instead."
        ),
    )
    since_ulid: Optional[str] = None
    until_ulid: Optional[str] = None


class GetV2EventsRequest(NonEmptyRequest):
    """Filters for the Broker v2 and v2beta1 event streams.

    ``since_id`` and ``until_id`` are ULID strings and are sent under those
    query names. ``GetEventsRequest`` stays the legacy filter: its ``since_id``
    is an integer, and its ULID fields are ``since_ulid`` and ``until_ulid``.

    Attributes:
        since (Optional[Union[date, str]]): Only return events at or after this time.
        until (Optional[Union[date, str]]): Only return events at or before this time.
        since_id (Optional[str]): ULID. Resume the stream from this event id.
        until_id (Optional[str]): ULID. Stop the stream at this event id.
        id (Optional[str]): Event id. Only ``GET /v2/events/journals/status`` accepts it.
    """

    since: Optional[Union[date, str]] = None
    until: Optional[Union[date, str]] = None
    since_id: Optional[str] = None
    until_id: Optional[str] = None
    id: Optional[str] = None


# ############################## Rebalancing ################################# #


class Weight(BaseModel):
    """
    Weight model.

    https://docs.alpaca.markets/us/reference/post-v1-rebalancing-portfolios
    """

    type: Union[WeightType, PortfolioWeightRequestType]
    symbol: Optional[str] = None
    percent: float

    @field_validator("percent")
    def percent_must_be_positive(cls, value: float) -> float:
        """Validate and round the percent field to 2 decimal places."""
        if value <= 0:
            raise ValueError("You must provide an amount > 0.")
        return round(value, 2)

    @model_validator(mode="before")
    def validator(cls, values: dict) -> dict:
        """Verify that the symbol is provided when the weights type is asset."""
        if (
            values["type"] == WeightType.ASSET.value
            and values.get("symbol", None) is None
        ):
            raise ValueError
        return values


@_deprecate_compatibility_shape
class RebalancingConditions(BaseModel):
    """
    Rebalancing conditions model.

    https://docs.alpaca.markets/us/reference/post-v1-rebalancing-portfolios

    The generated RebalancingConditions types percent as a strict string and the
    type/sub_type fields as plain strings; this shape keeps the published float and
    enum fields until the generated model replaces it.

    ``on_portfolio_update`` conditions have no sub-type: leave ``sub_type`` unset.
    Responses send an empty string for it, which parses as ``None``.
    """

    type: RebalancingConditionsType
    sub_type: Optional[Union[DriftBandSubType, CalendarSubType]] = None
    percent: Optional[float] = None
    day: Optional[str] = None

    @field_validator("sub_type", mode="before")
    @classmethod
    def _empty_sub_type_is_none(cls, value: Any) -> Any:
        return None if value == "" else value


class CreatePortfolioRequest(NonEmptyRequest):
    """
    Portfolio request model.

    https://docs.alpaca.markets/us/reference/post-v1-rebalancing-portfolios
    """

    name: str
    description: str
    weights: List[Weight]
    cooldown_days: int
    rebalance_conditions: Optional[List[RebalancingConditions]] = None


class UpdatePortfolioRequest(NonEmptyRequest):
    """
    Portfolio request update model.

    https://docs.alpaca.markets/us/reference/patch-v1-rebalancing-portfolios-portfolio_id-1
    """

    name: Optional[str] = None
    description: Optional[str] = None
    weights: Optional[List[Weight]] = None
    cooldown_days: Optional[int] = None
    rebalance_conditions: Optional[List[RebalancingConditions]] = None


class GetPortfoliosRequest(NonEmptyRequest):
    """
    Get portfolios request query parameters.

    https://docs.alpaca.markets/us/reference/get-v1-rebalancing-portfolios
    """

    name: Optional[str] = None
    description: Optional[str] = None
    symbol: Optional[str] = None
    portfolio_id: Optional[UUID] = None
    status: Optional[PortfolioStatus] = None


class CreateSubscriptionRequest(NonEmptyRequest):
    """
    Subscription request model.

    https://docs.alpaca.markets/us/reference/post-v1-rebalancing-subscriptions-1
    """

    account_id: UUID
    portfolio_id: UUID


class GetSubscriptionsRequest(NonEmptyRequest):
    """
    Get subscriptions request query parameters.

    https://docs.alpaca.markets/us/reference/get-v1-rebalancing-subscriptions-1
    """

    account_id: Optional[UUID] = None
    portfolio_id: Optional[UUID] = None
    limit: Optional[int] = None
    page_token: Optional[str] = None


class CreateRunRequest(NonEmptyRequest):
    """
    Manually creates a rebalancing run.

    https://docs.alpaca.markets/us/reference/post-v1-rebalancing-runs
    """

    account_id: UUID
    type: Union[RunType, PortfolioRunType]
    weights: List[Weight]


class GetRunsRequest(NonEmptyRequest):
    """
    Get runs request query parameters.

    https://docs.alpaca.markets/us/reference/get-v1-rebalancing-runs
    """

    account_id: Optional[UUID] = None
    type: Optional[Union[RunType, PortfolioRunType]] = None
    limit: Optional[int] = None
    page_token: Optional[str] = None


class CreateOptionExerciseRequest(NonEmptyRequest):
    """
    Body for exercising an options position.

    Attributes:
        commission (Optional[float]): Commission to collect from the user.
        qty (Optional[str]): Number of contracts to exercise. Omit to exercise every held contract.
    """

    commission: Optional[float] = None
    qty: Optional[str] = None


# ############################## Trading ################################# #


class ClosePositionRequest(NonEmptyRequest):
    """
    Query parameters for closing one open position.

    Exactly one of `qty` or `percentage` must be set.
    """

    qty: Optional[str] = None
    percentage: Optional[str] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        qty = values.get("qty", None)
        percentage = values.get("percentage", None)
        if qty is None and percentage is None:
            raise ValueError(
                "qty or percentage must be given to the ClosePositionRequest, got None for both."
            )

        if qty is not None and percentage is not None:
            raise ValueError(
                "Only one of qty or percentage must be given to the ClosePositionRequest, got both."
            )

        return values


class GetPortfolioHistoryRequest(NonEmptyRequest):
    """
    Query parameters for an account portfolio history request.
    """

    period: Optional[str] = None
    timeframe: Optional[str] = None
    intraday_reporting: Optional[
        GetV1TradingAccountsAccountIdAccountPortfolioHistoryIntradayReportingParameter
    ] = None
    start: Optional[datetime] = None
    pnl_reset: Optional[
        GetV1TradingAccountsAccountIdAccountPortfolioHistoryPnlResetParameter
    ] = None
    end: Optional[datetime] = None
    date_end: Optional[date] = None
    extended_hours: Optional[bool] = None
    cashflow_types: Optional[str] = None


class GetCalendarRequest(NonEmptyRequest):
    """
    Query parameters for the legacy market calendar.
    """

    start: Optional[date] = None
    end: Optional[date] = None
    date_type: Optional[LegacyCalendarDateTypeParameter] = None


class GetAssetsRequest(NonEmptyRequest):
    """
    Query parameters for listing assets.
    """

    status: Optional[GetAssetsStatusParameter] = None
    asset_class: Optional[GetAssetsAssetClassParameter] = None
    exchange: Optional[str] = None
    attributes: Optional[str] = None


class GetOrdersRequest(NonEmptyRequest):
    """
    Query parameters for listing orders on an account.
    """

    status: Optional[GetAllOrdersForAccountStatusParameter] = None
    limit: Optional[int] = None
    after: Optional[datetime] = None
    until: Optional[datetime] = None
    direction: Optional[Sort] = None
    nested: Optional[bool] = None
    side: Optional[OrderSide] = None
    symbols: Optional[List[str]] = None


class GetOrderByIdRequest(NonEmptyRequest):
    """
    Query parameters for retrieving one order by id.
    """

    nested: bool


class GetCorporateAnnouncementsRequest(NonEmptyRequest):
    """
    Query parameters for corporate action announcements.

    The `since`/`until` window is limited to 90 days.
    """

    ca_types: List[AnnouncementCAType]
    since: date
    until: date
    symbol: Optional[str] = None
    cusip: Optional[str] = None
    date_type: Optional[GetCorporateAnnouncementsDateTypeParameter] = None

    @model_validator(mode="before")
    def root_validator(cls, values: dict) -> dict:
        since = values.get("since")
        until = values.get("until")
        if since is None or until is None:
            return values

        since = _as_date(since)
        until = _as_date(until)
        if (until - since) > timedelta(days=90):
            raise ValueError("The date range is limited to 90 days.")

        return values


def _as_date(value: Union[date, datetime, str]) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


# ############################## OpenAPI query parameters ################################# #


class GetAccountActivitiesByTypeRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/activities/{activity_type}``.

    Retrieve Account Activities of Specific Type.
    """

    account_id: Optional[str] = None
    order_id: Optional[str] = None
    date: Optional[str] = None
    until: Optional[str] = None
    after: Optional[str] = None
    direction: Optional[str] = None
    page_size: Optional[int] = None
    page_token: Optional[str] = None


class GetOnfidoSdkTokenRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/{account_id}/onfido/sdk/tokens``.

    Retrieve an Onfido SDK Token.
    """

    referrer: Optional[str] = None
    platform: Optional[str] = None


class ListOptionsApprovalsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/options/approvals``.

    Retrieve options level approval requests (BETA).
    """

    account_id: Optional[str] = None
    requested_level: Optional[int] = None
    approved_level: Optional[int] = None
    status: Optional[str] = None
    page_size: Optional[int] = None
    page_token: Optional[str] = None


class ListFundingDetailsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1beta/accounts/{account_id}/funding_wallet/funding_details``.

    Retrieve funding details.
    """

    payment_type: Optional[str] = None
    currency: Optional[str] = None


class GetInstantFundingAccountLimitsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/instant_funding/limits/accounts``.

    Get instant funding account limits.
    """

    account_numbers: List[str]


class GetInstantFundingTransfersRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/instant_funding``.

    Get Instant Funding List.
    """

    sort_by: Optional[str] = None
    sort_order: Optional[str] = None
    limit: Optional[int] = None
    offset: Optional[int] = None
    system_date: Optional[str] = None
    deadline: Optional[str] = None
    status: Optional[str] = None
    before: Optional[str] = None


class GetInstantFundingReportsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/instant_funding/reports``.

    Get instant funding report.
    """

    report_type: Optional[str] = None
    system_date: Optional[str] = None


class GetInstantFundingSettlementsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/instant_funding/settlements``.

    List settlements.
    """

    statuses: Optional[str] = None


class GetJitSettlementsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/jit/settlements``.

    List all JIT Settlements.
    """

    statuses: Optional[str] = None


class GetJitLedgerBalancesRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/transfers/jit/{ledger_id}/balances``.

    Retrieve JIT Ledger Balances.
    """

    start_date: Optional[str] = None
    end_date: Optional[str] = None


class GetJitReportRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/transfers/jit/reports``.

    Retrieve JIT Reports.
    """

    report_type: str
    system_date: str
    asset_class: Optional[str] = None
    # The server default is ``inline`` (CSV or PDF). This client parses JSON,
    # so the SDK default asks for the signed download URL instead.
    response_type: Optional[str] = "download_url"


class GetCryptoTransferEstimateRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/wallets/fees/estimate``.

    Returns the estimated gas fee for a proposed transaction.
    """

    asset: Optional[str] = None
    from_address: Optional[str] = None
    to_address: Optional[str] = None
    amount: Optional[str] = None


class ListCryptoWalletsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/{account_id}/wallets``.

    Retrieve Crypto Funding Wallets.
    """

    asset: Optional[str] = None
    chain: Optional[str] = None
    network: Optional[str] = None


class SearchVaspsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/wallets/travel-rule/vasps``.

    Search for VASPs.
    """

    q: Optional[str] = None
    emailDomain: Optional[str] = None
    chainalysisName: Optional[str] = None
    fields: Optional[str] = None
    page: Optional[int] = None
    per_page: Optional[int] = None
    order: Optional[str] = None
    includeSubsidiaryVASPs: Optional[bool] = None


class GetV2CalendarRequest(NonEmptyRequest):
    """Query parameters for ``GET /v2/calendar/{market}``.

    Get Market Calendar.
    """

    start: Optional[str] = None
    end: Optional[str] = None
    timezone: Optional[str] = None


class GetV2ClockRequest(NonEmptyRequest):
    """Query parameters for ``GET /v2/clock``.

    Get Market Clock.
    """

    markets: Optional[str] = None
    time: Optional[str] = None


class GetAssetEntryRequirementsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/assets/entry-requirements``.

    Retrieve Entry Requirements for requested assets.
    """

    symbols: str


class GetOptionContractsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/options/contracts``.

    Get Option Contracts (BETA).
    """

    underlying_symbols: Optional[str] = None
    show_deliverables: Optional[bool] = None
    status: Optional[str] = None
    expiration_date: Optional[str] = None
    expiration_date_gte: Optional[str] = None
    expiration_date_lte: Optional[str] = None
    root_symbol: Optional[str] = None
    type: Optional[str] = None
    style: Optional[str] = None
    strike_price_gte: Optional[float] = None
    strike_price_lte: Optional[float] = None
    page_token: Optional[str] = None
    limit: Optional[int] = None
    ppind: Optional[bool] = None


class GetLogoRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1beta1/logos/{symbol}``.

    Get Logo.
    """

    placeholder: Optional[str] = None


class GetUsCorporateBondsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/assets/fixed_income/us_corporates``.

    Get US corporates.
    """

    bond_status: Optional[str] = None
    isins: Optional[str] = None
    cusips: Optional[str] = None
    tickers: Optional[str] = None


class GetUsTreasuriesRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/assets/fixed_income/us_treasuries``.

    Get US treasuries.
    """

    subtype: Optional[str] = None
    bond_status: Optional[str] = None
    cusips: Optional[str] = None
    isins: Optional[str] = None


class GetOauthClientRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/oauth/clients/{client_id}``.

    Get an OAuth client.
    """

    response_type: Optional[str] = None
    redirect_uri: Optional[str] = None
    scope: Optional[str] = None


class ListAcatsTransfersRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1beta1/acats``.

    List transfers.
    """

    account_number: Optional[str] = None
    transfer_type: Optional[str] = None
    transfer_direction: Optional[str] = None
    transfer_status: Optional[str] = None
    dtcc_status: Optional[str] = None
    contra_broker_number: Optional[str] = None
    since: Optional[str] = None
    until: Optional[str] = None
    sort_direction: Optional[str] = None
    sort_by: Optional[str] = None
    limit: Optional[int] = None
    page_token: Optional[str] = None


class ListAcatsTransfersForAccountRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1beta1/acats/{account_id}``.

    List transfers for an account.
    """

    limit: Optional[int] = None
    page_token: Optional[str] = None


class ListIpoOfferingsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/ipos``.

    List IPO Offerings.
    """

    availability: Optional[str] = None
    ticker: Optional[str] = None
    limit: Optional[int] = None
    page_token: Optional[str] = None


class GetTokenizationRequestByClientRequestIdRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/{account_id}/tokenization/requests:by_client_request_id``.

    Get Tokenization Request by `client_request_id`.
    """

    client_request_id: str


class GetTokenizationRequestByIssuerRequestIdRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/{account_id}/tokenization/requests:by_issuer_request_id``.

    Get Tokenization Request by `issuer_request_id`.
    """

    issuer_request_id: str


class ListTokenizationRequestsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/accounts/{account_id}/tokenization/requests``.

    List Tokenization Requests.
    """

    type: Optional[str] = None
    status: Optional[str] = None
    underlying_symbol: Optional[str] = None
    issuer: Optional[str] = None
    network: Optional[str] = None
    after: Optional[str] = None
    before: Optional[str] = None


class GetFpslAccountLoansRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/fpsl/analytics/{account_id}/loans``.

    Read FPSL Loans Analytics for an Account.
    """

    start: Optional[str] = None
    end: Optional[str] = None


class ListFpslLoansRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/fpsl/loans``.

    List FPSL Loans.
    """

    account_id: Optional[str] = None
    start: Optional[str] = None
    end: Optional[str] = None
    page_token: Optional[str] = None
    limit: Optional[int] = None


class GetEodCashInterestReportRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/reporting/eod/cash_interest``.

    Retrieve EOD Cash Interest Details.
    """

    account_id: Optional[str] = None
    date: Optional[str] = None
    after: Optional[str] = None
    before: Optional[str] = None
    direction: Optional[str] = None
    page_size: Optional[int] = None
    page_token: Optional[str] = None


class GetEodAggregatePositionsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/reporting/eod/aggregate_positions``.

    Retrieve Aggregate Positions.
    """

    date: str
    symbols: Optional[str] = None
    firm_accounts: Optional[str] = None


class GetEodPositionsRequest(NonEmptyRequest):
    """Query parameters for ``GET /v1/reporting/eod/positions``.

    Retrieve EOD Positions.
    """

    account_id: Optional[str] = None
    asset: Optional[str] = None
    asof: Optional[str] = None
    page_token: Optional[str] = None
    limit: Optional[int] = None
