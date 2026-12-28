import base64
import json
import re
import warnings
from enum import Enum
from typing import (
    Any,
    Callable,
    Dict,
    Generator,
    Iterator,
    List,
    Literal,
    Optional,
    Type,
    Union,
    overload,
)
from uuid import UUID

import sseclient
from pydantic import TypeAdapter
from requests import HTTPError, Response
from typing_extensions import deprecated as _deprecated

from alpaca.broker.enums import (
    ACHRelationshipStatus,
    ActivityType as _BrokerActivityType,
    GetRecipientBanksStatusParameter,
    RecipientBankStatus,
)

from alpaca.broker.models import AccountConfiguration as TradeAccountConfiguration
from alpaca.broker.models import (
    AccountConfigurations as _BrokerAccountConfigurations,
)
from alpaca.broker.models import Asset as _BrokerAsset
from alpaca.broker.models import BrokerAsset as Asset
from alpaca.broker.models import BrokerClock as Clock
from alpaca.broker.models import BrokerNonTradeActivity as NonTradeActivity
from alpaca.broker.models import BrokerPortfolioHistory as PortfolioHistory
from alpaca.broker.models import BrokerPosition as Position
from alpaca.broker.models import BrokerTradeActivity as TradeActivity
from alpaca.broker.models import BrokerWatchlist as Watchlist
from alpaca.broker.models import LegacyCalendarDay as _BrokerLegacyCalendarDay
from alpaca.broker.models import LegacyClock as _BrokerLegacyClock
from alpaca.broker.models import (
    Account,
    AccountExtended,
    ACHRelationship,
    AllAccountsPositions,
    Bank,
    BaseActivity,
    BaseModel,
    BatchJournalResponse,
    Calendar,
    ClosePositionResponse,
    CorporateActionAnnouncement,
    Journal,
    OptionExerciseResponse,
    Order,
    Portfolio,
    RebalancingRun,
    RebalancingRunPage,
    Subscription,
    SubscriptionPage,
    TradeAccount,
    TradeDocument,
    Transfer,
)
from alpaca.broker.models.compatibility import (
    _AccountConfigurationInput,
    _account_configuration_patch_payload,
)
from alpaca.broker.models.events import StreamEvent
from alpaca.broker.operations import BrokerOperations

# Broker request types added with the generated surface. Methods accept them next to
# the alpaca.trading.requests types they have always taken.
from alpaca.broker.requests import ClosePositionRequest as _BrokerClosePositionRequest
from alpaca.broker.requests import (
    CreateAccountRequest,
    CreateACHRelationshipRequest,
    CreateACHTransferRequest,
    CreateBankRequest,
    CreateBankTransferRequest,
    CreateBatchJournalRequest,
    CreateJournalRequest,
    CreateOptionExerciseRequest,
    CreatePlaidRelationshipRequest,
    CreatePortfolioRequest,
    CreateReverseBatchJournalRequest,
    CreateRunRequest,
    CreateSubscriptionRequest,
)
from alpaca.broker.requests import (
    CreateWatchlistRequest as _BrokerCreateWatchlistRequest,
)
from alpaca.broker.requests import GetAccountActivitiesRequest
from alpaca.broker.requests import GetAssetsRequest as _BrokerGetAssetsRequest
from alpaca.broker.requests import GetCalendarRequest as _BrokerGetCalendarRequest
from alpaca.broker.requests import (
    GetCorporateAnnouncementsRequest as _BrokerGetCorporateAnnouncementsRequest,
)
from alpaca.broker.requests import GetEventsRequest, GetJournalsRequest
from alpaca.broker.requests import GetOrderByIdRequest as _BrokerGetOrderByIdRequest
from alpaca.broker.requests import GetOrdersRequest as _BrokerGetOrdersRequest
from alpaca.broker.requests import (
    GetPortfolioHistoryRequest as _BrokerGetPortfolioHistoryRequest,
)
from alpaca.broker.requests import (
    GetPortfoliosRequest,
    GetRunsRequest,
    GetSubscriptionsRequest,
    GetTradeDocumentsRequest,
    GetTransfersRequest,
    ListAccountsRequest,
    OrderRequest,
    UpdateAccountRequest,
)
from alpaca.broker.requests import UpdateOrderRequest as _BrokerUpdateOrderRequest
from alpaca.broker.requests import UpdatePortfolioRequest, UploadDocumentRequest
from alpaca.common import RawData
from alpaca.common._deprecation import build_from_response as _build_from_response
from alpaca.common._deprecation import parse_from_response as _parse_from_response
from alpaca.common.constants import (
    ACCOUNT_ACTIVITIES_DEFAULT_PAGE_SIZE,
    BROKER_DOCUMENT_UPLOAD_LIMIT,
)
from alpaca.common.enums import BaseURL, PaginationType
from alpaca.common.exceptions import APIError, EventStreamError
from alpaca.common.rest import HTTPResult, RESTClient
from alpaca.common.types import RequestTimeout
from alpaca.common.utils import (
    encode_path_symbol,
    validate_symbol_or_asset_id,
    validate_symbol_or_contract_id,
    validate_uuid_id_param,
)

# Keep the historical input type and deprecated enum aliases for existing imports.
from alpaca.trading._generated.models import (
    AccountConfigurations as _TradingAccountConfigurations,
)
from alpaca.trading.enums import ActivityType as ActivityType
from alpaca.trading.requests import (
    CancelOrderResponse,
    ClosePositionRequest,
    CreateWatchlistRequest,
    GetAssetsRequest,
    GetCalendarRequest,
    GetCorporateAnnouncementsRequest,
    GetOrderByIdRequest,
    GetOrdersRequest,
    GetPortfolioHistoryRequest,
    ReplaceOrderRequest,
    UpdateWatchlistRequest,
)

from ..common import RawData
from ..common.rest import HTTPResult, RESTClient
from .enums import ACHRelationshipStatus
from .requests import (
    CreateAccountRequest,
    CreateACHRelationshipRequest,
    CreateACHTransferRequest,
    CreateBankRequest,
    CreateBankTransferRequest,
    CreateBatchJournalRequest,
    CreateJournalRequest,
    CreatePlaidRelationshipRequest,
    CreateReverseBatchJournalRequest,
    GetAccountActivitiesRequest,
    GetEventsRequest,
    GetJournalsRequest,
    GetTradeDocumentsRequest,
    GetTransfersRequest,
    ListAccountsRequest,
    OrderRequest,
    UpdateAccountRequest,
    UploadDocumentRequest,
    UploadW8BenDocumentRequest,
)

# The values ``get_trade_events`` and ``get_journal_events`` accept as ``api_version``.
_EVENT_API_VERSIONS = ("v1", "v2")

# SSE comments Alpaca's events service uses to report lost events or a failing
# stream (the same ones alpaca-trade-api-js treats as errors). Other comments,
# such as ``:heartbeat``, are ignored.
_DROPPED_EVENTS_COMMENT = re.compile(
    r"^you are reading too slowly,\s*dropped (\d+) messages$", re.IGNORECASE
)
_SERVER_ERROR_COMMENT = re.compile(r"^internal server error$", re.IGNORECASE)
_SSE_LINE_BREAK = re.compile(rb"\r\n|\r|\n")


class _EventStreamWatcher:
    """
    Passes an SSE byte stream through unchanged, raising ``EventStreamError`` on the
    comment lines that report lost events or a failing stream.

    ``sseclient`` ignores comments, so this watcher checks complete lines before
    forwarding each chunk. If a line reports an error, the watcher withholds the
    entire chunk, including any earlier events in it.

    A final comment without a line break can only be checked when the stream
    ends. By then, ``sseclient`` may have yielded complete events preceding the
    comment. In either case, no event after the report is yielded.
    """

    def __init__(self, source: Any):
        self._source = source

    def __iter__(self) -> Iterator[bytes]:
        partial_line = b""
        for chunk in self._source:
            lines = _SSE_LINE_BREAK.split(partial_line + chunk)
            partial_line = lines.pop()
            for line in lines:
                self._check(line)
            yield chunk

        self._check(partial_line)

    def close(self) -> None:
        self._source.close()

    @staticmethod
    def _check(line: bytes) -> None:
        if not line.startswith(b":"):
            return

        comment = line[1:].decode("utf-8", errors="replace").strip()
        dropped = _DROPPED_EVENTS_COMMENT.match(comment)
        if dropped:
            raise EventStreamError(
                f"The events stream dropped events: {comment}",
                dropped=int(dropped.group(1)),
            )
        if _SERVER_ERROR_COMMENT.match(comment):
            raise EventStreamError(f"The events stream failed: {comment}")


class _BrokerTradeAccountConfiguration(
    TradeAccountConfiguration, _BrokerAccountConfigurations
):
    """The deprecated TradeAccountConfiguration, also an ``alpaca.broker.models.AccountConfigurations``.

    The Broker configuration methods return it, so callers can already name the Broker
    API's AccountConfigurations. Its fields keep TradeAccountConfiguration's types. A
    future version returns ``alpaca.broker.models.AccountConfigurations`` itself.
    """


class _BrokerClock(Clock, _BrokerLegacyClock):
    """The deprecated ``alpaca.trading.models.Clock``, also an ``alpaca.broker.models.LegacyClock``.

    ``BrokerClient.get_clock`` returns it, so callers can already name the Broker API's
    LegacyClock. The three classes have the same fields. A future version returns
    ``alpaca.broker.models.LegacyClock`` itself.
    """


class BrokerClient(BrokerOperations, RESTClient):
    """
    Client for accessing Broker API services

    **Note on the `handle_pagination` param you'll see across these methods**

    By default, list methods fetch every page and return the results as one list
    (``PaginationType.FULL``). That can take a long time and a lot of memory when there are
    many results. Pass ``handle_pagination=PaginationType.ITERATOR`` to walk one page at a
    time, or ``PaginationType.NONE`` to get a single page. See the PaginationType enum for
    what each value returns.

    How to resume after a ``PaginationType.NONE`` page depends on the method:

    - ``get_subscriptions`` and ``get_runs`` return a page object that includes a
      ``next_page_token``. Pass it back as ``page_token`` to request the next page.
    - ``get_account_activities`` returns a plain list. Pass the ``id`` of the last item as
      ``page_token`` to request the next page.
    - ``get_transfers_for_account`` returns a plain list. Pass an ``offset`` (the number of
      items already retrieved) to request the next page.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        api_version: str = "v1",
        sandbox: bool = True,
        raw_data: bool = False,
        url_override: Optional[str] = None,
        oauth_token: Optional[str] = None,
        timeout: Optional[RequestTimeout] = None,
    ):
        """
        Args:
            api_key (Optional[str]): Broker API key - set sandbox to true if using sandbox keys. Defaults to None.
            secret_key (Optional[str]): Broker API secret key - set sandbox to true if using sandbox keys. Defaults to None.
            api_version (str): API version. Defaults to 'v1'.
            sandbox (bool): True if using sandbox mode. Defaults to True.
            raw_data (bool): True if you want raw response instead of wrapped responses. Defaults to False.
                This has not been implemented yet.
            url_override (Optional[str]): A url to override and use as the base url.
            oauth_token (Optional[str]): The oauth token if authenticating via OAuth. Defaults to None.
            timeout (Optional[RequestTimeout]): Connect and read timeout in seconds for each HTTP
                request, or a ``(connect, read)`` pair where either side may be ``None``. A request
                that times out raises ``requests.exceptions.Timeout`` and is not retried.
                Event streams and ``download_trade_document_for_account_by_id`` use no timeout.
                Defaults to None (no timeout).

        Raises:
            ValueError: If ``timeout`` is not a positive number of seconds or a valid pair.
        """
        base_url = (
            url_override
            if url_override is not None
            else BaseURL.BROKER_SANDBOX.value if sandbox else BaseURL.BROKER_PRODUCTION
        )

        super().__init__(
            base_url=base_url,
            api_key=api_key,
            secret_key=secret_key,
            oauth_token=oauth_token,
            api_version=api_version,
            sandbox=sandbox,
            raw_data=raw_data,
            timeout=timeout,
        )

    def _get_auth_headers(self) -> dict:
        # Broker API accepts either Basic credentials or an OAuth access token,
        # so only build the Basic header when no token was supplied.
        if self._oauth_token:
            return {"Authorization": "Bearer " + self._oauth_token}

        auth_string = f"{self._api_key}:{self._secret_key}"
        auth_string_encoded = base64.b64encode(str.encode(auth_string))

        return {"Authorization": "Basic " + auth_string_encoded.decode("utf-8")}

    def _iterate_over_pages(
        self,
        endpoint: str,
        params: Dict[str, Any],
        response_field: str,
        base_model_type: Type[BaseModel],
        max_items_limit: Optional[int] = None,
    ) -> Iterator[Union[RawData, BaseModel]]:
        """
        Internal method to iterate over the result pages.
        """

        # we need to track total items retrieved
        total_items = 0
        page_size = params.get("limit", 100)

        while True:
            if max_items_limit is not None:
                normalized_page_size = min(
                    int(max_items_limit) - total_items, page_size
                )
                params["limit"] = normalized_page_size

            response = self.get(endpoint, params)
            if response is None:
                break
            result = response.get(response_field, None)

            if not isinstance(result, List) or len(result) == 0:
                break

            num_items_returned = len(result)
            if (
                max_items_limit is not None
                and num_items_returned + total_items > max_items_limit
            ):
                result = result[: (max_items_limit - total_items)]
                total_items += max_items_limit - total_items
            else:
                total_items += num_items_returned

            if self._use_raw_data:
                yield result
            else:
                yield _parse_from_response(List[base_model_type], result)

            if max_items_limit is not None and total_items >= max_items_limit:
                break

            page_token = response.get("next_page_token", None)

            if page_token is None:
                break

            params["page_token"] = page_token

    def _get_single_page(
        self,
        endpoint: str,
        params: Dict[str, Any],
        page_model: Type[BaseModel],
    ) -> Union[BaseModel, RawData]:
        """Return one response page, including its ``next_page_token``."""
        response = self.get(endpoint, params)
        if self._use_raw_data:
            return response
        # An empty body is ``None``; the page model treats that as no items.
        # Any other non-dict body is left for validation to reject.
        if response is None:
            response = {}
        return _parse_from_response(page_model, response)

    # ############################## ACCOUNTS/TRADING ACCOUNTS ################################# #

    def create_account(
        self,
        account_data: CreateAccountRequest,
    ) -> Union[Account, RawData]:
        """
        Create an account.

        Args:
            account_data (CreateAccountRequest): The data representing the Account you wish to create

        Returns:
            Account: The newly created Account instance as returned from the API. Should now have id
            and other generated fields filled out.
        """

        data = account_data.to_request_fields()
        response = self.post("/accounts", data)

        if self._use_raw_data:
            return response

        return _build_from_response(Account, response)

    def get_account_by_id(
        self,
        account_id: Union[UUID, str],
    ) -> Union[AccountExtended, RawData]:
        """
        Get an Account by its associated account_id.

        Note: If no account is found the api returns a 401, not a 404

        Args:
            account_id (Union[UUID, str]): The id of the account you wish to get. str uuid values will be upcast
            into UUID instances

        Returns:
            AccountExtended: The requested account, including AccountExtended fields.
        """

        account_id = validate_uuid_id_param(account_id)

        resp = self.get(f"/accounts/{account_id}", {"params": ""})

        if self._use_raw_data:
            return resp

        return _build_from_response(AccountExtended, resp)

    def update_account(
        self,
        account_id: Union[UUID, str],
        update_data: UpdateAccountRequest,
    ) -> Union[AccountExtended, RawData]:
        """
        Updates data for an account with an id of `account_id`. Note that not all data for an account is modifiable
        after creation so there is a special data type of AccountUpdateRequest representing the data that is
        allowed to be modified.

        see: https://docs.alpaca.markets/us/reference/patchaccount for more info

        Args:
            account_id (Union[UUID, str]): The id for the account you with to update. str uuid values will be upcast
            into UUID instances
            update_data (UpdateAccountRequest): The data you wish to update this account to

        Returns:
            AccountExtended: The updated account, including AccountExtended fields.
        """
        account_id = validate_uuid_id_param(account_id)
        params = update_data.to_request_fields()

        if len(params) < 1:
            raise ValueError("update_data must contain at least 1 field to change")

        response = self.patch(f"/accounts/{account_id}", params)

        if self._use_raw_data:
            return response

        return _build_from_response(AccountExtended, response)

    @_deprecated(
        "delete_account is deprecated and will be removed in a future version. "
        "Please use `close_account(account_id)` instead",
    )
    def delete_account(
        self,
        account_id: Union[UUID, str],
    ) -> None:
        """
        .. deprecated:: 0.23.0
            delete_account is deprecated and will be removed in a future version.
            Please use `close_account(account_id)` instead

        Args:
            account_id (Union[UUID, str]): The id of the account to be closed

        Returns:
            None:
        """
        self.close_account(account_id)

    def close_account(
        self,
        account_id: Union[UUID, str],
    ) -> None:
        """
        This operation closes an active account. The underlying records and information of the account are not deleted by this operation.

        Before closing an account, you are responsible for closing all the positions and withdrawing all the money associated with that account.

        ref. https://docs.alpaca.markets/us/reference/post-v1-accounts-account_id-actions-close-1

        Args:
            account_id (Union[UUID, str]): The id of the account to be closed

        Returns:
            None:
        """

        account_id = validate_uuid_id_param(account_id)

        self.post(f"/accounts/{account_id}/actions/close")

    def list_accounts(
        self,
        search_parameters: Optional[ListAccountsRequest] = None,
    ) -> Union[List[AccountExtended], RawData]:
        """
        Get a List of Accounts allowing for passing in some filters.

        Args:
            search_parameters (Optional[ListAccountsRequest]): The various filtering criteria you can specify.

        Returns:
            List[AccountExtended]: The filtered list of accounts, including AccountExtended fields.
        """

        params = search_parameters.to_request_fields() if search_parameters else {}

        # API expects comma separated for entities not multiple params
        if "entities" in params and params["entities"] is not None:
            params["entities"] = ",".join(params["entities"])

        response = self.get(
            f"/accounts",
            params,
        )

        if self._use_raw_data:
            return response
        return _parse_from_response(List[AccountExtended], response)

    def get_trade_account_by_id(
        self,
        account_id: Union[UUID, str],
    ) -> Union[TradeAccount, RawData]:
        """
        Gets TradeAccount information for a given Account id.

        Args:
            account_id (Union[UUID, str]): The UUID identifier for the Account you wish to get the info for. str values
              will be upcast into UUID instances and checked for validity.

        Returns:
            alpaca.broker.models.accounts.TradeAccount: TradeAccount info for the given account if found.
        """

        account_id = validate_uuid_id_param(account_id)

        result = self.get(f"/trading/accounts/{account_id}/account")

        if self._use_raw_data:
            return result

        return _build_from_response(TradeAccount, result)

    def upload_documents_to_account(
        self,
        account_id: Union[UUID, str],
        document_data: List[Union[UploadDocumentRequest, UploadW8BenDocumentRequest]],
    ) -> None:
        """
        Allows you to upload up to 10 documents at a time for an Account.

        Document data must be a binary objects whose contents are encoded in base64. Each encoded content size is
        limited to 10MB if you use Alpaca for KYCaaS.

        If you perform your own KYC there are no document size limitations.

        Args:
            account_id (Union[UUID, str]): The id of the Account you wish to upload the document data to.
            document_data (List[UploadDocumentRequest]): List of UploadDocumentRequest's that contain the relevant
              Document data

        Returns:
            None: This function returns nothing on success and will raise an APIError in case of a failure

        Raises:
            APIError: this will be raised if the API didn't return a 204 for your request.
        """

        account_id = validate_uuid_id_param(account_id)

        if len(document_data) > BROKER_DOCUMENT_UPLOAD_LIMIT:
            raise ValueError(
                f"document_data cannot be longer than {BROKER_DOCUMENT_UPLOAD_LIMIT}"
            )

        self.post(
            f"/accounts/{account_id}/documents/upload",
            [document.to_request_fields() for document in document_data],
        )

    def get_trade_configuration_for_account(
        self,
        account_id: Union[UUID, str],
    ) -> Union[_BrokerTradeAccountConfiguration, RawData]:
        """
        Gets the TradeAccountConfiguration for a given Account.

        Args:
            account_id (Union[UUID, str]): The id of the Account you wish to get the TradeAccountConfiguration for

        Returns:
            TradeAccountConfiguration: The resulting TradeAccountConfiguration for the Account. It is also an ``alpaca.broker.models.AccountConfigurations``,
              so the result can be annotated and used as one; a future version returns that class.
        """

        account_id = validate_uuid_id_param(account_id, "account_id")

        resp = self.get(f"/trading/accounts/{account_id}/account/configurations")

        if self._use_raw_data:
            return resp

        return _build_from_response(_BrokerTradeAccountConfiguration, resp)

    def update_trade_configuration_for_account(
        self,
        account_id: Union[UUID, str],
        config: _AccountConfigurationInput,
    ) -> Union[_BrokerTradeAccountConfiguration, RawData]:
        """
        Updates an Account with new TradeAccountConfiguration information.

        Args:
            account_id (Union[UUID, str]): The id of the Account you wish to update.
            config (Union[TradeAccountConfiguration, AccountConfigurations]): The Updated Options you wish to set on
              the Account. The Trading and Broker AccountConfigurations are both accepted; with them, only the fields
              you set are sent.

        Returns:
            TradeAccountConfiguration: The resulting TradeAccountConfiguration with updates. It is also an ``alpaca.broker.models.AccountConfigurations``,
              so the result can be annotated and used as one; a future version returns that class.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")

        result = self.patch(
            f"/trading/accounts/{account_id}/account/configurations",
            _account_configuration_patch_payload(config),
        )

        if self._use_raw_data:
            return result

        return _build_from_response(_BrokerTradeAccountConfiguration, result)

    # ############################## ACCOUNT ACTIVITIES ################################# #

    def get_account_activities(
        self,
        activity_filter: GetAccountActivitiesRequest,
        max_items_limit: Optional[int] = None,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        List[BaseActivity],
        Iterator[List[BaseActivity]],
        List[RawData],
        Iterator[List[RawData]],
    ]:
        """
        Gets a list of Account activities, with various filtering options. Please see the documentation for
        GetAccountActivitiesRequest for more information as to what filters are available.

        The return type of this function is List[BaseActivity] however the list will contain concrete instances of one
        of the child classes of BaseActivity, either TradeActivity or NonTradeActivity. It can be a mixed list depending
        on what filtering criteria you pass through `activity_filter`


        Args:
            activity_filter (GetAccountActivitiesRequest): The various filtering fields you can specify to restrict
              results
            max_items_limit (Optional[int]): A maximum number of items to return over all for when handle_pagination is
              of type `PaginationType.FULL`. Ignored otherwise.
            handle_pagination (Optional[PaginationType]): What kind of pagination you want. If None then defaults to
              `PaginationType.FULL`.

        Returns:
            Union[List[BaseActivity], Iterator[List[BaseActivity]], List[RawData], Iterator[List[RawData]]]: Either a
              list or an Iterator of lists of BaseActivity child classes (or raw dictionaries when raw_data=True).
        """
        handle_pagination = BrokerClient._validate_pagination(
            max_items_limit, handle_pagination
        )

        # otherwise, user wants pagination so we grab an interator
        iterator = self._get_account_activities_iterator(
            activity_filter=activity_filter,
            max_items_limit=max_items_limit,
            mapping=(
                (lambda raw_activities: raw_activities)
                if self._use_raw_data
                else (
                    lambda raw_activities: [
                        self._parse_activity(activity) for activity in raw_activities
                    ]
                )
            ),
        )

        return BrokerClient._return_paginated_result(iterator, handle_pagination)

    def _get_account_activities_iterator(
        self,
        activity_filter: GetAccountActivitiesRequest,
        mapping: Callable[[HTTPResult], Union[List[BaseActivity], List[RawData]]],
        max_items_limit: Optional[int] = None,
    ) -> Iterator[Union[List[BaseActivity], List[RawData]]]:
        """
        Private method for handling the iterator parts of get_account_activities
        """

        # we need to track total items retrieved
        total_items = 0
        request_fields = activity_filter.to_request_fields()

        while True:
            """
            we have a couple cases to handle here:
              - max limit isn't set, so just handle normally
              - max is set, and page_size isn't
                - date isn't set. So we'll fall back to the default page size
                - date is set, in this case the api is allowed to not page and return all results. Need to  make
                  sure only take the we allow for making still a single request here but only taking the items we
                  need, in case user wanted only 1 request to happen.
              - max is set, and page_size is also set. Keep track of total_items and run a min check every page to
                see if we need to take less than the page_size items
            """

            if max_items_limit is not None:
                page_size = (
                    activity_filter.page_size
                    if activity_filter.page_size is not None
                    else ACCOUNT_ACTIVITIES_DEFAULT_PAGE_SIZE
                )

                normalized_page_size = min(
                    int(max_items_limit) - total_items, page_size
                )

                request_fields["page_size"] = normalized_page_size

            result = self.get("/accounts/activities", request_fields)

            # the api returns [] when it's done

            if not isinstance(result, List) or len(result) == 0:
                break

            num_items_returned = len(result)

            # need to handle the case where the api won't page and returns all results, ie `date` is set
            if (
                max_items_limit is not None
                and num_items_returned + total_items > max_items_limit
            ):
                result = result[: (max_items_limit - total_items)]

                total_items += max_items_limit - total_items
            else:
                total_items += num_items_returned

            yield mapping(result)

            if max_items_limit is not None and total_items >= max_items_limit:
                break

            # ok we made it to the end, we need to ask for the next page of results
            last_result = result[-1]

            if "id" not in last_result:
                raise APIError(
                    "AccountActivity didn't contain an `id` field to use for paginating results"
                )

            # set the pake token to the id of the last activity so we can get the next page
            request_fields["page_token"] = last_result["id"]

    @staticmethod
    def _parse_activity(data: dict) -> Union[TradeActivity, NonTradeActivity]:
        """
        We cannot just use TypeAdapter for Activity types since we need to know what child instance to cast it into.

        So this method does just that.

        Args:
            data (dict): a dict of raw data to attempt to convert into an Activity instance

        Raises:
            ValueError: Will raise a ValueError if `data` doesn't contain an `activity_type` field to compare
        """

        if "activity_type" not in data or data["activity_type"] is None:
            raise ValueError(
                "Failed parsing raw activity data, `activity_type` is not present in fields"
            )

        if data["activity_type"] == _BrokerActivityType.FILL:
            return _parse_from_response(TradeActivity, data)
        else:
            return _parse_from_response(NonTradeActivity, data)

    # ############################## TRADE ACCOUNT DOCUMENTS ################################# #

    def get_trade_documents_for_account(
        self,
        account_id: Union[UUID, str],
        documents_filter: Optional[GetTradeDocumentsRequest] = None,
    ) -> Union[List[TradeDocument], RawData]:
        """
        Gets the list of TradeDocuments for an Account.

        Args:
            account_id (Union[UUID, str]): The id of the Account you wish to retrieve documents for. str values will
              attempt to be upcast into UUID instances
            documents_filter (Optional[GetTradeDocumentsRequest]): The optional set of filters you can apply to filter the
              returned list.

        Returns:
            List[TradeDocument]: The filtered list of TradeDocuments
        """
        account_id = validate_uuid_id_param(account_id)

        result = self.get(
            f"/accounts/{account_id}/documents",
            documents_filter.to_request_fields() if documents_filter else {},
        )

        if self._use_raw_data:
            return result

        return TypeAdapter(List[TradeDocument]).validate_python(result)

    def get_trade_document_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        document_id: Union[UUID, str],
    ) -> Union[TradeDocument, RawData]:
        """
        Gets a single TradeDocument by its id

        Args:
            account_id (Union[UUID, str]): The id of the Account that owns the document
            document_id (Union[UUID, str]): The id of the TradeDocument

        Returns:
            TradeDocument: The requested TradeDocument

        Raises:
            APIError: Will raise an APIError if the account_id or a matching document_id for the account are not found.
        """

        account_id = validate_uuid_id_param(account_id)
        document_id = validate_uuid_id_param(document_id, "document_id")

        response = self.get(f"/accounts/{account_id}/documents/{document_id}")

        if self._use_raw_data:
            return response

        return TypeAdapter(TradeDocument).validate_python(response)

    def download_trade_document_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        document_id: Union[UUID, str],
        file_path: str,
    ) -> None:
        """
        Downloads a TradeDocument to `file_path`

        Args:
            account_id (Union[UUID, str]): ID of the account to pull the document from
            document_id (Union[UUID, str]): ID of the document itself
            file_path (str): A full path for where to save the file to

        Returns:
            None:
        """

        account_id = validate_uuid_id_param(account_id)
        document_id = validate_uuid_id_param(document_id, "document_id")
        response: Optional[Response] = None

        # self.get/post/etc all set follow redirects to false, however API will return a 301 redirect we need to follow,
        # so we just do a raw request

        # force base_url to be a string value instead of enum name
        base_url = self._base_url + ""

        target_url = f"{base_url}/{self._api_version}/accounts/{account_id}/documents/{document_id}/download"
        num_tries = 0

        while num_tries <= self._retry:
            response = self._session.get(
                url=target_url,
                headers=self._get_default_headers(),
                allow_redirects=True,
                stream=True,
            )
            num_tries += 1

            try:
                response.raise_for_status()
            except HTTPError as http_error:
                if response.status_code in self._retry_codes:
                    continue
                if "code" in response.text:
                    error = response.json()
                    if "code" in error:
                        raise APIError(error, http_error)
                else:
                    raise http_error

            # if we got here there were no issues', so response is now a value
            break

        if response is None:
            # we got here either by error or someone has mis-configured us, so we didn't even try
            raise Exception("Somehow we never made a request for download!")

        if 300 <= response.status_code < 400:
            response.close()
            raise APIError(
                f"Unexpected HTTP {response.status_code} while downloading trade document",
                HTTPError(response=response),
            )

        if not response.ok:
            # every attempt returned a retryable error code, so surface the API error instead of
            # writing the error payload to the document file
            raise APIError(response.text, HTTPError(response=response))

        with open(file_path, "wb") as f:
            # we specify chunk_size none which is okay since we set stream to true above, so chunks will be as we
            # receive them from the api
            for chunk in response.iter_content(chunk_size=None):
                f.write(chunk)

    # ############################## FUNDING ################################# #

    def create_ach_relationship_for_account(
        self,
        account_id: Union[UUID, str],
        ach_data: Union[CreateACHRelationshipRequest, CreatePlaidRelationshipRequest],
    ) -> Union[ACHRelationship, RawData]:
        """
        Creates a single ACH relationship for the given account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account that has the ACH Relationship.
            ach_data (Union[CreateACHRelationshipRequest, CreatePlaidRelationshipRequest]): The request data used to
              create the ACH relationship.

        Returns:
            ACHRelationship: The ACH relationship that was created.
        """
        account_id = validate_uuid_id_param(account_id)

        if not isinstance(
            ach_data, (CreateACHRelationshipRequest, CreatePlaidRelationshipRequest)
        ):
            raise ValueError(
                f"Request data must either be a CreateACHRelationshipRequest instance, or a "
                f"CreatePlaidRelationshipRequest instance. Got unsupported {type(ach_data)} instead."
            )

        response = self.post(
            f"/accounts/{account_id}/ach_relationships", ach_data.to_request_fields()
        )

        if self._use_raw_data:
            return response

        return _build_from_response(ACHRelationship, response)

    def get_ach_relationships_for_account(
        self,
        account_id: Union[UUID, str],
        statuses: Optional[List[ACHRelationshipStatus]] = None,
    ) -> Union[List[ACHRelationship], RawData]:
        """
        Gets the ACH relationships for an account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to get the ACH relationships for.
            statuses (Optional[List[ACHRelationshipStatus]]): Optionally filter a subset of ACH relationship statuses.

        Returns:
            List[ACHRelationship]: List of ACH relationships returned by the query.
        """
        account_id = validate_uuid_id_param(account_id)

        params = {}
        if statuses is not None and len(statuses) != 0:
            params["statuses"] = ",".join(statuses)

        response = self.get(f"/accounts/{account_id}/ach_relationships", params)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[ACHRelationship], response)

    def delete_ach_relationship_for_account(
        self,
        account_id: Union[UUID, str],
        ach_relationship_id: Union[UUID, str],
    ) -> None:
        """
        Delete an ACH Relation by its ID.

        As the api itself returns a 204 on success this function returns nothing in the successful case and will raise
        an exception in any other case.

        Args:
            account_id (Union[UUID, str]): The ID of the Account which has the ACH relationship to be deleted.
            ach_relationship_id (Union[UUID, str]): The ID of the ACH relationship to delete.
        """
        account_id = validate_uuid_id_param(account_id)
        ach_relationship_id = validate_uuid_id_param(
            ach_relationship_id, "ach_relationship_id"
        )
        self.delete(f"/accounts/{account_id}/ach_relationships/{ach_relationship_id}")

    def create_bank_for_account(
        self,
        account_id: Union[UUID, str],
        bank_data: CreateBankRequest,
    ) -> Union[Bank, RawData]:
        """
        Creates a single bank relationship for the given account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to create the bank connection for.
            bank_data (CreateBankRequest): The request data used to create the bank connection.

        Returns:
            Bank: The Bank that was created.
        """
        account_id = validate_uuid_id_param(account_id)
        response = self.post(
            f"/accounts/{account_id}/recipient_banks", bank_data.to_request_fields()
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Bank, response)

    def get_banks_for_account(
        self,
        account_id: Union[UUID, str],
        status: Optional[
            Union[RecipientBankStatus, GetRecipientBanksStatusParameter, str]
        ] = None,
        bank_name: Optional[str] = None,
    ) -> Union[List[Bank], RawData]:
        """
        Gets the Banks for an account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to get the Banks for.
            status (Optional[Union[GetRecipientBanksStatusParameter, str]]): ``ACTIVE`` or ``INACTIVE``.
            bank_name (Optional[str]): Filter to recipient banks with this name.

        Returns:
            List[Bank]: List of Banks returned by the query.
        """
        account_id = validate_uuid_id_param(account_id)
        params: Dict[str, Any] = {}
        if status is not None:
            params["status"] = status.value if isinstance(status, Enum) else status
        if bank_name is not None:
            params["bank_name"] = bank_name
        response = self.get(f"/accounts/{account_id}/recipient_banks", params or None)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[Bank], response)

    def delete_bank_for_account(
        self,
        account_id: Union[UUID, str],
        bank_id: Union[UUID, str],
    ) -> None:
        """
        Delete a Bank by its ID.

        As the api itself returns a 204 on success this function returns nothing in the successful case and will raise
        an exception in any other case.

        Args:
            account_id (Union[UUID, str]): The ID of the Account which has the Bank to be deleted.
            bank_id (Union[UUID, str]): The ID of the Bank to delete.
        """
        account_id = validate_uuid_id_param(account_id)
        bank_id = validate_uuid_id_param(bank_id, "bank_id")
        self.delete(f"/accounts/{account_id}/recipient_banks/{bank_id}")

    def create_transfer_for_account(
        self,
        account_id: Union[UUID, str],
        transfer_data: Union[CreateACHTransferRequest, CreateBankTransferRequest],
    ) -> Union[Transfer, RawData]:
        """
        Creates a single Transfer for the given account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to create the bank connection for.
            transfer_data (Union[CreateACHTransferRequest, CreateBankTransferRequest]): The request data used to
              create the bank connection.

        Returns:
            Transfer: The Transfer that was created.
        """
        account_id = validate_uuid_id_param(account_id)
        response = self.post(
            f"/accounts/{account_id}/transfers", transfer_data.to_request_fields()
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Transfer, response)

    def get_transfers_for_account(
        self,
        account_id: Union[UUID, str],
        transfers_filter: Optional[GetTransfersRequest] = None,
        max_items_limit: Optional[int] = None,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        List[Transfer],
        Iterator[List[Transfer]],
        List[RawData],
        Iterator[List[RawData]],
    ]:
        """
        Gets the transfers for an account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to create the bank connection for.
            transfers_filter (Optional[GetTransferRequest]): The various filtering parameters to apply to the request.
            max_items_limit (Optional[int]): A maximum number of items to return over all for when handle_pagination is
              of type `PaginationType.FULL`. Ignored otherwise.
            handle_pagination (Optional[PaginationType]): What kind of pagination you want. If None then defaults to
              `PaginationType.FULL`.

        Returns:
            Union[List[Transfer], Iterator[List[Transfer]], List[RawData], Iterator[List[RawData]]]: Either a list or
              an Iterator of lists of Transfer child classes (or raw dictionaries when raw_data=True).
        """
        account_id = validate_uuid_id_param(account_id)
        handle_pagination = BrokerClient._validate_pagination(
            max_items_limit, handle_pagination
        )

        iterator = self._get_transfers_iterator(
            account_id=account_id,
            transfers_filter=(
                transfers_filter
                if transfers_filter is not None
                else GetTransfersRequest()
            ),
            max_items_limit=max_items_limit,
        )

        return BrokerClient._return_paginated_result(iterator, handle_pagination)

    def _get_transfers_iterator(
        self,
        account_id: UUID,
        transfers_filter: GetTransfersRequest,
        max_items_limit: Optional[int],
    ) -> Iterator[Union[List[Transfer], List[RawData]]]:
        """
        Private method for handling the iterator parts of get_transfers_for_account.
        """
        # We need to track total items retrieved.
        total_items = 0
        request_fields = transfers_filter.to_request_fields()
        # Start from the caller's offset, if one was given.
        start_offset = request_fields.get("offset") or 0

        while True:
            request_fields["offset"] = start_offset + total_items
            result = self.get(f"/accounts/{account_id}/transfers", request_fields)

            # The api returns [] when it's done.
            if not isinstance(result, List) or len(result) == 0:
                break

            num_items_returned = len(result)

            if (
                max_items_limit is not None
                and num_items_returned + total_items > max_items_limit
            ):
                result = result[: (max_items_limit - total_items)]
                total_items += max_items_limit - total_items
            else:
                total_items += num_items_returned

            if self._use_raw_data:
                yield result
            else:
                yield _parse_from_response(List[Transfer], result)

            if max_items_limit is not None and total_items >= max_items_limit:
                break

    def cancel_transfer_for_account(
        self,
        account_id: Union[UUID, str],
        transfer_id: Union[UUID, str],
    ) -> None:
        """
        Cancel a Transfer by its ID.

        As the api itself returns a 204 on success this function returns nothing in the successful case and will raise
        an exception in any other case.

        Args:
            account_id (Union[UUID, str]): The ID of the Account which has the Transfer to be canceled.
            transfer_id (Union[UUID, str]): The ID of the Transfer to cancel.
        """
        account_id = validate_uuid_id_param(account_id)
        transfer_id = validate_uuid_id_param(transfer_id, "transfer_id")
        self.delete(f"/accounts/{account_id}/transfers/{transfer_id}")

    # ############################## TRADING ################################# #

    def get_all_positions_for_account(
        self,
        account_id: Union[UUID, str],
    ) -> Union[List[Position], RawData]:
        """
        Gets all the current positions for an account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to get the open positions for.

        Returns:
            List[Position]: List of open positions from the account.
        """
        account_id = validate_uuid_id_param(account_id)
        response = self.get(f"/trading/accounts/{account_id}/positions")

        if self._use_raw_data:
            return response
        return _parse_from_response(List[Position], response)

    @_deprecated(
        "get_all_accounts_positions is deprecated and will be removed in a future version. "
        "The Broker API endpoint it calls (GET /v1/accounts/positions) is deprecated; "
        "use GET /v1/reporting/eod/positions instead",
    )
    def get_all_accounts_positions(
        self,
        page: Optional[int] = None,
    ) -> Union[AllAccountsPositions, RawData]:
        """
        .. deprecated:: 0.45.0
            The Broker API endpoint this method calls (GET /v1/accounts/positions) is deprecated.
            Please use GET /v1/reporting/eod/positions instead.
            ref. https://docs.alpaca.markets/us/reference/get-v1-reporting-eod-positions

        Gets all the current positions for every account in bulk.

        Args:
            page (Optional[int]): Page of bulk positions to return.

        Returns:
            AllAccountsPositions: The collection of open positions keyed by account_id.
        """
        params = {"page": page} if page is not None else None
        response = self.get("/accounts/positions", params)

        if self._use_raw_data:
            return response

        return _build_from_response(AllAccountsPositions, response)

    def get_open_position_for_account(
        self, account_id: Union[UUID, str], symbol_or_asset_id: Union[UUID, str]
    ) -> Union[Position, RawData]:
        """
        Gets the open position for an account for a single asset. Throws an APIError if the position does not exist.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to get the open position for.
            symbol_or_asset_id (Union[UUID, str]): The symbol name of asset id of the position to get from the account.

        Returns:
            Position: Open position of the asset from the account.
        """
        account_id = validate_uuid_id_param(account_id)
        symbol_or_asset_id = validate_symbol_or_asset_id(symbol_or_asset_id)
        response = self.get(
            f"/trading/accounts/{account_id}/positions/{encode_path_symbol(symbol_or_asset_id)}"
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Position, response)

    def close_all_positions_for_account(
        self,
        account_id: Union[UUID, str],
        cancel_orders: Optional[bool] = None,
    ) -> Union[List[ClosePositionResponse], RawData]:
        """
        Liquidates all positions for an account.

        Places an order for each open position to liquidate.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to close the positions for.
            cancel_orders (Optional[bool]): If true is specified, cancel all open orders before liquidating all positions.

        Returns:
            List[ClosePositionResponse]: A list of responses from each closed position containing the status code and
              order id.
        """
        account_id = validate_uuid_id_param(account_id)
        response = self.delete(
            f"/trading/accounts/{account_id}/positions",
            {"cancel_orders": cancel_orders} if cancel_orders else None,
        )

        if self._use_raw_data:
            return response
        return _parse_from_response(List[ClosePositionResponse], response)

    def close_position_for_account(
        self,
        account_id: Union[UUID, str],
        symbol_or_asset_id: Union[UUID, str],
        close_options: Optional[
            Union[ClosePositionRequest, _BrokerClosePositionRequest]
        ] = None,
    ) -> Union[Order, RawData]:
        """
        Liquidates the position for an account for a single asset.

        Places a single order to close the position for the asset.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to close the position for.
            symbol_or_asset_id (Union[UUID, str]): The symbol name of asset id of the position to close on the account.
            close_options: The various close position request parameters.

        Returns:
            alpaca.broker.models.Order: The order that was placed to close the position.
        """
        account_id = validate_uuid_id_param(account_id)
        symbol_or_asset_id = validate_symbol_or_asset_id(symbol_or_asset_id)
        response = self.delete(
            f"/trading/accounts/{account_id}/positions/{encode_path_symbol(symbol_or_asset_id)}",
            close_options.to_request_fields() if close_options else {},
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Order, response)

    def get_portfolio_history_for_account(
        self,
        account_id: Union[UUID, str],
        history_filter: Optional[
            Union[GetPortfolioHistoryRequest, _BrokerGetPortfolioHistoryRequest]
        ] = None,
    ) -> Union[PortfolioHistory, RawData]:
        """
        Gets the portfolio history statistics for an account.

        Args:
            account_id (Union[UUID, str]): The ID of the Account to get the portfolio history for.
            history_filter: The various portfolio history request parameters.

        Returns:
            PortfolioHistory: The portfolio history statistics for the account.
        """
        account_id = validate_uuid_id_param(account_id)

        response = self.get(
            f"/trading/accounts/{account_id}/account/portfolio/history",
            history_filter.to_request_fields() if history_filter else {},
        )

        if self._use_raw_data:
            return response

        return _build_from_response(PortfolioHistory, response)

    # ############################## CLOCK & CALENDAR ################################# #

    def get_clock(self) -> Union[_BrokerClock, RawData]:
        """
        Gets the current market timestamp, whether or not the market is currently open, as well as the times
        of the next market open and close.

        This method reads the legacy ``GET /v1/clock`` route. Multi-market clocks are
        available from :meth:`get_v2_clock`.

        Returns:
            Clock: The market Clock data. It is also an ``alpaca.broker.models.LegacyClock``, so the result
              can be annotated and used as one; a future version returns that class.
        """

        response = self.get("/clock")

        if self._use_raw_data:
            return response

        return _build_from_response(_BrokerClock, response)

    @overload
    @_deprecated(
        "Without generated=True, get_calendar returns the deprecated "
        "alpaca.trading.models.Calendar. Pass generated=True to get "
        "`alpaca.broker.models.LegacyCalendarDay`, which will become the default in a "
        "future version.",
        category=None,
    )
    def get_calendar(
        self,
        filters: Optional[Union[GetCalendarRequest, _BrokerGetCalendarRequest]] = None,
        *,
        generated: Literal[False] = False,
    ) -> Union[List[Calendar], RawData]: ...

    @overload
    def get_calendar(
        self,
        filters: Optional[Union[GetCalendarRequest, _BrokerGetCalendarRequest]] = None,
        *,
        generated: Literal[True],
    ) -> Union[List[_BrokerLegacyCalendarDay], RawData]: ...

    @overload
    def get_calendar(
        self,
        filters: Optional[Union[GetCalendarRequest, _BrokerGetCalendarRequest]] = None,
        *,
        generated: bool,
    ) -> Union[List[Calendar], List[_BrokerLegacyCalendarDay], RawData]: ...

    def get_calendar(
        self,
        filters: Optional[Union[GetCalendarRequest, _BrokerGetCalendarRequest]] = None,
        *,
        generated: bool = False,
    ) -> Union[List[Calendar], List[_BrokerLegacyCalendarDay], RawData]:
        """
        The calendar API serves the full list of market days from 1970 to 2029. It can also be queried by specifying a
        start and/or end time to narrow down the results.

        In addition to the dates, the response also contains the specific open and close times for the market days,
        taking into account early closures.

        This method reads the legacy ``GET /v1/calendar`` route. Per-market calendars are
        available from :meth:`get_v2_calendar`.

        Args:
            filters: Any optional filters to limit the returned market days
            generated (bool): Pass True for ``alpaca.broker.models.LegacyCalendarDay``.
              The default response model is ``alpaca.broker.models.Calendar``.
              Defaults to False; a future version will default to True.
              Ignored when the client was built with ``raw_data=True``.

        Returns:
            Union[List[Calendar], List[LegacyCalendarDay]]: The market days, as the Broker API's
              ``LegacyCalendarDay`` when ``generated`` is True.
        """

        result = self.get(
            "/calendar", filters.to_request_fields() if filters is not None else {}
        )

        if self._use_raw_data:
            return result

        if generated:
            return TypeAdapter(List[_BrokerLegacyCalendarDay]).validate_python(result)
        return _parse_from_response(List[Calendar], result)

    # ############################## WATCHLISTS ################################# #

    def get_watchlists_for_account(
        self,
        account_id: Union[UUID, str],
    ) -> Union[List[Watchlist], RawData]:
        """
        Returns all watchlists for an account.

        Args:
            account_id (Union[UUID, str]): The account to retrieve watchlists for

        Returns:
            List[Watchlist]: The watchlists for that account
        """
        account_id = validate_uuid_id_param(account_id, "account_id")

        result = self.get(f"/trading/accounts/{account_id}/watchlists")

        if self._use_raw_data:
            return result

        return _parse_from_response(List[Watchlist], result)

    def get_watchlist_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        watchlist_id: Union[UUID, str],
    ) -> Union[Watchlist, RawData]:
        """
        Returns a specific watchlist by its id for a given account.

        Args:
            account_id (Union[UUID, str]): The account to retrieve watchlist data for.
            watchlist_id (Union[UUID, str]): The watchlist to retrieve.

        Returns:
            Watchlist: The watchlist.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        watchlist_id = validate_uuid_id_param(watchlist_id, "watchlist_id")

        result = self.get(f"/trading/accounts/{account_id}/watchlists/{watchlist_id}")

        if self._use_raw_data:
            return result

        return _build_from_response(Watchlist, result)

    def create_watchlist_for_account(
        self,
        account_id: Union[UUID, str],
        watchlist_data: Union[CreateWatchlistRequest, _BrokerCreateWatchlistRequest],
    ) -> Union[Watchlist, RawData]:
        """
        Creates a new watchlist for a given account.

        Args:
            account_id (Union[UUID, str]): The account to create a new watchlist for.
            watchlist_data (CreateWatchlistRequest): The watchlist to create.

        Returns:
            Watchlist: The new watchlist.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")

        result = self.post(
            f"/trading/accounts/{account_id}/watchlists",
            watchlist_data.to_request_fields(),
        )

        if self._use_raw_data:
            return result

        return _build_from_response(Watchlist, result)

    def update_watchlist_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        watchlist_id: Union[UUID, str],
        # Might be worth taking a union of this and Watchlist itself; but then we should make a change like that SDK
        # wide. Probably a good 0.2.x change
        watchlist_data: Union[UpdateWatchlistRequest, _BrokerCreateWatchlistRequest],
    ) -> Union[Watchlist, RawData]:
        """
        Updates a watchlist with new data.

        Args:
            account_id (Union[UUID, str]): The account whose watchlist to be updated.
            watchlist_id (Union[UUID, str]): The watchlist to be updated.
            watchlist_data (UpdateWatchlistRequest): The new watchlist data.

        Returns:
            Watchlist: The watchlist with updated data.
        """
        watchlist_id = validate_uuid_id_param(watchlist_id, "watchlist_id")
        account_id = validate_uuid_id_param(account_id, "account_id")

        result = self.put(
            f"/trading/accounts/{account_id}/watchlists/{watchlist_id}",
            watchlist_data.to_request_fields(),
        )

        if self._use_raw_data:
            return result

        return _build_from_response(Watchlist, result)

    def add_asset_to_watchlist_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        watchlist_id: Union[UUID, str],
        symbol: str,
    ) -> Union[Watchlist, RawData]:
        """
        Adds an asset by its symbol to a specified watchlist for a given account.
        Args:
            account_id (Union[UUID, str]): The account id that the watchlist belongs to.
            watchlist_id (Union[UUID, str]): The watchlist to add the symbol to.
            symbol (str): The symbol for the asset to add.

        Returns:
            Watchlist: The updated watchlist.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        watchlist_id = validate_uuid_id_param(watchlist_id, "watchlist_id")

        params = {"symbol": symbol}

        result = self.post(
            f"/trading/accounts/{account_id}/watchlists/{watchlist_id}", params
        )

        if self._use_raw_data:
            return result

        return _build_from_response(Watchlist, result)

    def delete_watchlist_from_account_by_id(
        self,
        account_id: Union[UUID, str],
        watchlist_id: Union[UUID, str],
    ) -> None:
        """
        Deletes a watchlist. This is permanent.

        Args:
            account_id (Union[UUID, str]): The account the watchlist belongs to.
            watchlist_id (Union[UUID, str]): The watchlist to delete.

        Returns:
            None
        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        watchlist_id = validate_uuid_id_param(watchlist_id, "watchlist_id")

        self.delete(f"/trading/accounts/{account_id}/watchlists/{watchlist_id}")

    def remove_asset_from_watchlist_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        watchlist_id: Union[UUID, str],
        symbol: str,
    ) -> Union[Watchlist, RawData]:
        """
        Removes an asset from a watchlist for a given account.

        Args:
            account_id (Union[UUID, str]): The account the watchlist belongs to.
            watchlist_id (Union[UUID, str]): The watchlist to remove the asset from.
            symbol (str): The symbol for the asset to add.

        Returns:
            Watchlist: The updated watchlist.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        watchlist_id = validate_uuid_id_param(watchlist_id, "watchlist_id")

        result = self.delete(
            f"/trading/accounts/{account_id}/watchlists/{watchlist_id}/{encode_path_symbol(symbol)}"
        )

        if self._use_raw_data:
            return result

        return _build_from_response(Watchlist, result)

    # ############################## JOURNALS ################################# #

    def create_journal(
        self,
        journal_data: CreateJournalRequest,
    ) -> Union[Journal, RawData]:
        """
        The journal API allows you to transfer cash and securities between accounts.

        Creates a new journal request.

        Args:
            journal_data (CreateJournalRequest): THe journal to be submitted.

        Returns:
            Journal: The submitted journal.
        """
        params = journal_data.to_request_fields() if journal_data else {}

        response = self.post("/journals", params)

        if self._use_raw_data:
            return response

        return _build_from_response(Journal, response)

    def create_batch_journal(
        self,
        batch_data: CreateBatchJournalRequest,
    ) -> Union[List[BatchJournalResponse], RawData]:
        """
        A batch journal moves assets from one account into many others.

        Currently, cash batch journals are supported.

        Args:
            batch_data (CreateBatchJournalRequest): The batch journals to be submitted.

        Returns:
            BatchJournalResponse: The submitted batch journals.
        """
        params = batch_data.to_request_fields() if batch_data else {}

        response = self.post("/journals/batch", params)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[BatchJournalResponse], response)

    def create_reverse_batch_journal(
        self,
        reverse_batch_data: CreateReverseBatchJournalRequest,
    ) -> Union[List[BatchJournalResponse], RawData]:
        """
        A  reverse batch journal moves assets into one account from many others.

        Currently, cash reverse batch journals are supported.

        Args:
            reverse_batch_data (CreateReverseBatchJournalRequest): The reverse batch journals to be submitted.

        Returns:
            BatchJournalResponse: The submitted reverse batch journals.
        """
        params = reverse_batch_data.to_request_fields() if reverse_batch_data else {}

        response = self.post("/journals/reverse_batch", params)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[BatchJournalResponse], response)

    def get_journals(
        self, journal_filter: Optional[GetJournalsRequest] = None
    ) -> Union[List[Journal], RawData]:
        """
        Returns journals from the master list.

        Args:
            journal_filter (Optional[GetJournalsRequest]): The parameters to filter the query by.

        Returns:
            List[Journal]: The journals from the query.
        """
        params = journal_filter.to_request_fields() if journal_filter else {}

        response = self.get("/journals", params)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[Journal], response)

    def get_journal_by_id(
        self, journal_id: Union[UUID, str] = None
    ) -> Union[Journal, RawData]:
        """
        Returns a specific journal by its id.

        Args:
            journal_id (Union[UUID, str]): The id of the journal to retrieve.

        Returns:
            Journal: The journal with given id.
        """
        journal_id = validate_uuid_id_param(journal_id, "journal id")

        response = self.get(f"/journals/{journal_id}")

        if self._use_raw_data:
            return response

        return _build_from_response(Journal, response)

    def cancel_journal_by_id(
        self,
        journal_id: Union[UUID, str],
    ) -> None:
        """
        Cancels a specific journal by its id.

        Args:
            journal_id (Union[UUID, str]): The id of the journal to be cancelled.

        Returns:
            None
        """
        journal_id = validate_uuid_id_param(journal_id, "journal id")

        self.delete(f"/journals/{journal_id}")

    # ############################## Assets ################################# #

    @overload
    @_deprecated(
        "Without generated=True, get_all_assets returns the deprecated "
        "alpaca.trading.models.Asset. Pass generated=True to get "
        "`alpaca.broker.models.Asset`, which will become the default in a future "
        "version.",
        category=None,
    )
    def get_all_assets(
        self,
        filter: Optional[Union[GetAssetsRequest, _BrokerGetAssetsRequest]] = None,
        *,
        generated: Literal[False] = False,
    ) -> Union[List[Asset], RawData]: ...

    @overload
    def get_all_assets(
        self,
        filter: Optional[Union[GetAssetsRequest, _BrokerGetAssetsRequest]] = None,
        *,
        generated: Literal[True],
    ) -> Union[List[_BrokerAsset], RawData]: ...

    @overload
    def get_all_assets(
        self,
        filter: Optional[Union[GetAssetsRequest, _BrokerGetAssetsRequest]] = None,
        *,
        generated: bool,
    ) -> Union[List[Asset], List[_BrokerAsset], RawData]: ...

    def get_all_assets(
        self,
        filter: Optional[Union[GetAssetsRequest, _BrokerGetAssetsRequest]] = None,
        *,
        generated: bool = False,
    ) -> Union[List[Asset], List[_BrokerAsset], RawData]:
        """
        The assets API serves as the master list of assets available for trade and data consumption from Alpaca.
        Some assets are not tradable with Alpaca. These assets will be marked with the flag tradable=false.

        Args:
            filter (Optional[GetAssetsRequest]): The parameters that can be assets can be queried by.
            generated (bool): Pass True for ``alpaca.broker.models.Asset``.
              The default response model is ``alpaca.broker.models.BrokerAsset``.
              Defaults to False; a future version will default to True.
              Ignored when the client was built with ``raw_data=True``.

        Returns:
            Union[List[Asset], List[alpaca.broker.models.Asset]]: The list of assets, as the Broker API's
              ``Asset`` when ``generated`` is True.
        """
        # checking to see if we specified at least one param
        params = filter.to_request_fields() if filter is not None else {}

        response = self.get(f"/assets", params)

        if self._use_raw_data:
            return response

        if generated:
            return TypeAdapter(List[_BrokerAsset]).validate_python(response)
        return _parse_from_response(List[Asset], response)

    @overload
    @_deprecated(
        "Without generated=True, get_asset returns the deprecated "
        "alpaca.trading.models.Asset. Pass generated=True to get "
        "`alpaca.broker.models.Asset`, which will become the default in a future "
        "version.",
        category=None,
    )
    def get_asset(
        self, symbol_or_asset_id: Union[UUID, str], *, generated: Literal[False] = False
    ) -> Union[Asset, RawData]: ...

    @overload
    def get_asset(
        self, symbol_or_asset_id: Union[UUID, str], *, generated: Literal[True]
    ) -> Union[_BrokerAsset, RawData]: ...

    @overload
    def get_asset(
        self, symbol_or_asset_id: Union[UUID, str], *, generated: bool
    ) -> Union[Asset, _BrokerAsset, RawData]: ...

    def get_asset(
        self, symbol_or_asset_id: Union[UUID, str], *, generated: bool = False
    ) -> Union[Asset, _BrokerAsset, RawData]:
        """
        Returns a specific asset by its symbol or asset id. If the specified asset does not exist
        a 404 error will be thrown.

        Args:
            symbol_or_asset_id (Union[UUID, str]): The symbol or asset id for the specified asset
            generated (bool): Pass True for ``alpaca.broker.models.Asset``.
              The default response model is ``alpaca.broker.models.BrokerAsset``.
              Defaults to False; a future version will default to True.
              Ignored when the client was built with ``raw_data=True``.

        Returns:
            Union[Asset, alpaca.broker.models.Asset]: The asset if it exists, as the Broker API's ``Asset``
              when ``generated`` is True.
        """

        symbol_or_asset_id = validate_symbol_or_asset_id(symbol_or_asset_id)

        response = self.get(f"/assets/{encode_path_symbol(symbol_or_asset_id)}")

        if self._use_raw_data:
            return response

        if generated:
            return _BrokerAsset.model_validate(response)
        return _build_from_response(Asset, response)

    # ############################## ORDERS ################################# #

    def submit_order_for_account(
        self, account_id: Union[UUID, str], order_data: OrderRequest
    ) -> Union[Order, RawData]:
        """Creates an order to buy or sell an asset for an account.

        Args:
            account_id (Union[UUID, str]): The account the order will be created for.
            order_data (alpaca.broker.requests.OrderRequest): The request data for creating a new order.

        Returns:
            alpaca.broker.models.OrderOrder: The resulting submitted order.
        """

        account_id = validate_uuid_id_param(account_id, "account_id")

        data = order_data.to_request_fields()

        response = self.post(f"/trading/accounts/{account_id}/orders", data)

        if self._use_raw_data:
            return response

        return _build_from_response(Order, response)

    def get_orders_for_account(
        self,
        account_id: Union[UUID, str],
        filter: Optional[Union[GetOrdersRequest, _BrokerGetOrdersRequest]] = None,
    ) -> Union[List[Order], RawData]:
        """
        Returns all orders for an account. Orders can be filtered by parameters.

        Args:
            account_id (Union[UUID, str]): The account to get the orders for.
            filter (Optional[GetOrdersRequest]): The parameters to filter the orders with.

        Returns:
            List[alpaca.broker.models.Order]: The queried orders.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")

        # checking to see if we specified at least one param
        params = filter.to_request_fields() if filter is not None else {}

        if "symbols" in params and isinstance(params["symbols"], list):
            params["symbols"] = ",".join(params["symbols"])

        response = self.get(f"/trading/accounts/{account_id}/orders", params)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[Order], response)

    def get_order_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        order_id: Union[UUID, str],
        filter: Optional[Union[GetOrderByIdRequest, _BrokerGetOrderByIdRequest]] = None,
    ) -> Union[Order, RawData]:
        """
        Returns a specific order by its order id.

        Args:
            account_id (Union[UUID, str]): The account to get the order for.
            order_id (Union[UUID, str]): The unique uuid identifier for the order.
            filter (Optional[GetOrderByIdRequest]): The parameters for the query.

        Returns:
            alpaca.broker.models.Order: The order that was queried.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        order_id = validate_uuid_id_param(order_id, "order_id")

        # checking to see if we specified at least one param
        params = filter.to_request_fields() if filter is not None else {}

        response = self.get(f"/trading/accounts/{account_id}/orders/{order_id}", params)

        if self._use_raw_data:
            return response

        return _build_from_response(Order, response)

    def get_order_for_account_by_client_id(
        self, account_id: Union[UUID, str], client_id: str
    ) -> Union[Order, RawData]:
        """
        Returns a specific order by its client order id.

        Args:
            account_id (Union[UUID, str]): The account to get the order for.
            client_id (str): The client order identifier for the order.

        Returns:
            alpaca.broker.models.Order: The queried order.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")

        params = {"client_order_id": client_id}

        response = self.get(
            f"/trading/accounts/{account_id}/orders:by_client_order_id", params
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Order, response)

    def replace_order_for_account_by_id(
        self,
        account_id: Union[UUID, str],
        order_id: Union[UUID, str],
        order_data: Optional[
            Union[ReplaceOrderRequest, _BrokerUpdateOrderRequest]
        ] = None,
    ) -> Union[Order, RawData]:
        """
        Updates an order with new parameters.

        Args:
            account_id (Union[UUID, str]): The account to replace the order for.
            order_id (Union[UUID, str]): The unique uuid identifier for the order being replaced.
            order_data (Optional[ReplaceOrderRequest]): The parameters we wish to update.

        Returns:
            alpaca.broker.models.Order: The updated order.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        order_id = validate_uuid_id_param(order_id, "order_id")

        # checking to see if we specified at least one param
        params = order_data.to_request_fields() if order_data is not None else {}

        response = self.patch(
            f"/trading/accounts/{account_id}/orders/{order_id}", params
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Order, response)

    def cancel_orders_for_account(
        self, account_id: Union[UUID, str]
    ) -> Union[List[CancelOrderResponse], RawData]:
        """
        Cancels all orders.

        Args:
            account_id (Union[UUID, str]): The account to cancel the orders for.

        Returns:
            List[CancelOrderResponse]: The list of HTTP statuses for each order attempted to be cancelled.
        """
        account_id = validate_uuid_id_param(account_id, "account_id")

        response = self.delete(f"/trading/accounts/{account_id}/orders")

        if self._use_raw_data:
            return response

        return _parse_from_response(List[CancelOrderResponse], response)

    def cancel_order_for_account_by_id(
        self, account_id: Union[UUID, str], order_id: Union[UUID, str]
    ) -> None:
        """
        Cancels a specific order by its order id.

        Args:
            account_id (Union[UUID, str]): The account to cancel the order for.
            order_id (Union[UUID, str]): The unique uuid identifier of the order being cancelled.

        """
        account_id = validate_uuid_id_param(account_id, "account_id")
        order_id = validate_uuid_id_param(order_id, "order_id")

        # TODO: Should ideally return some information about the order's cancel status (Issue #78)
        # TODO: Currently no way to retrieve status details for empty responses with base REST implementation
        self.delete(f"/trading/accounts/{account_id}/orders/{order_id}")

    # ############################## CORPORATE ACTIONS ################################# #

    @_deprecated(
        "get_corporate_announcements is deprecated and will be removed in a future version. "
        "Please use alpaca.data.historical.corporate_actions.CorporateActionsClient.get_corporate_actions() instead",
    )
    def get_corporate_announcements(
        self,
        filter: Union[
            GetCorporateAnnouncementsRequest, _BrokerGetCorporateAnnouncementsRequest
        ],
    ) -> Union[List[CorporateActionAnnouncement], RawData]:
        """
        .. deprecated:: 0.45.0
            Please use the new corporate actions endpoint instead.
            alpaca.data.historical.corporate_actions.CorporateActionsClient.get_corporate_actions()
            ref. https://docs.alpaca.markets/us/reference/corporateactions-1

        Returns corporate action announcements data given specified search criteria.
        Args:
            filter (GetCorporateAnnouncementsRequest): The parameters to filter the search by.
        Returns:
            List[CorporateActionAnnouncement]: The resulting announcements from the search.
        """
        params = filter.to_request_fields() if filter else {}

        if "ca_types" in params and isinstance(params["ca_types"], list):
            params["ca_types"] = ",".join(params["ca_types"])

        response = self.get("/corporate_actions/announcements", params)

        if self._use_raw_data:
            return response

        return _parse_from_response(List[CorporateActionAnnouncement], response)

    @_deprecated(
        "get_corporate_announcement_by_id is deprecated and will be removed in a future version. "
        "Please use alpaca.data.historical.corporate_actions.CorporateActionsClient.get_corporate_actions() instead",
    )
    def get_corporate_announcement_by_id(
        self, corporate_announcment_id: Union[UUID, str]
    ) -> Union[CorporateActionAnnouncement, RawData]:
        """
        .. deprecated:: 0.45.0
            Please use the new corporate actions endpoint instead.
            alpaca.data.historical.corporate_actions.CorporateActionsClient.get_corporate_actions()
            ref. https://docs.alpaca.markets/us/reference/corporateactions-1

        Returns a specific corporate action announcement.
        Args:
            corporate_announcment_id: The id of the desired corporate action announcement
        Returns:
            CorporateActionAnnouncement: The corporate action queried.
        """
        corporate_announcment_id = validate_uuid_id_param(
            corporate_announcment_id, "corporate_announcment_id"
        )

        response = self.get(
            f"/corporate_actions/announcements/{corporate_announcment_id}"
        )

        if self._use_raw_data:
            return response

        return _build_from_response(CorporateActionAnnouncement, response)

    # ############################## EVENTS ################################# #

    @overload
    def get_account_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_account_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_account_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    def get_account_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Subscribes to SSE stream for account status events.

        Use ``contextlib.closing`` around the iterator if you may stop early.

        Args:
            filter: The arguments for filtering the events stream.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event ULID to resume from instead of the bare event data strings. It also
              raises ``APIError`` on error responses, ``EventStreamError`` when the
              server reports dropped events or a failure, and ``ValueError`` on an
              event without a ULID. Defaults to False.

        Returns:
            Generator: Yields events as they arrive
        """
        yield from self._stream_events(
            f"/{self._api_version}/events/accounts/status",
            filter,
            include_event_id,
            strict=include_event_id,
        )

    @overload
    def get_trade_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
        api_version: Optional[str] = None,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_trade_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
        api_version: Optional[str] = None,
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_trade_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
        api_version: Optional[str] = None,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    def get_trade_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
        api_version: Optional[str] = None,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Subscribes to SSE stream for trade events.

        By default, this uses the client's API version (``v1`` unless configured
        otherwise). Alpaca has removed GET /v1/events/trades, which returns 404, so a
        call on ``v1`` emits a ``FutureWarning``. Pass
        ``api_version="v2"`` to use GET /v2/events/trades. Its events use a different
        schema: ``event_id`` is a ULID string.

        Without ``since`` or ``since_ulid`` the stream sends no history, only new
        events, and it does not end unless ``until`` or ``until_ulid`` is set.

        Use ``since``/``until`` (dates) or ``since_ulid``/``until_ulid`` (event ULIDs)
        on the filter to choose where in the event history to start. v2 takes ULIDs
        as ``since_id``/``until_id``, so they are sent under those names when
        ``api_version`` or ``include_event_id`` is set. A client built with
        ``api_version="v2"`` that sets neither sends them as
        ``since_ulid``/``until_ulid``, which v2 does not recognize.

        Use ``contextlib.closing`` to release the response when stopping early::

            from contextlib import closing

            with closing(client.get_trade_events(api_version="v2")) as events:
                for event in events:
                    handle(event)
                    break

        Args:
            filter: The arguments for filtering the events stream.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event ULID to resume from instead of the bare event data strings. It also
              raises ``APIError`` on error responses, ``EventStreamError`` when the
              server reports dropped events or a failure, and ``ValueError`` on an
              event without a ULID. Defaults to False.
            api_version: ``"v1"`` or ``"v2"``. Defaults to the client's API version.

        Raises:
            ValueError: If ``api_version`` is not one of the values above, or (when
              ``api_version`` or ``include_event_id`` is set) if the filter is not valid
              for a v2 endpoint. With ``include_event_id``, also on an event without a
              ULID.
            APIError: When ``api_version`` or ``include_event_id`` is set and the API
              returns an error status.
            EventStreamError: When ``api_version`` or ``include_event_id`` is set and
              the server reports that it dropped events or is closing the stream on
              an error.

        Returns:
            Generator: Yields events as they arrive
        """
        version = self._event_api_version(api_version)
        if version == "v1":
            warnings.warn(
                "GET /v1/events/trades has been removed and returns 404. Use "
                "get_trade_events(api_version='v2') instead. The v2 stream sends "
                "no history without since or since_ulid and stays open without "
                "until or until_ulid.",
                FutureWarning,
                stacklevel=2,
            )

        yield from self._stream_events(
            f"/{version}/events/trades",
            filter,
            include_event_id,
            strict=include_event_id or api_version is not None,
        )

    @overload
    def get_journal_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
        api_version: Optional[str] = None,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_journal_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
        api_version: Optional[str] = None,
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_journal_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
        api_version: Optional[str] = None,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    def get_journal_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
        api_version: Optional[str] = None,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Subscribes to SSE stream for journal status events.

        Use ``contextlib.closing`` around the iterator if you may stop early.

        By default this uses the client's API version (``v1`` unless configured
        otherwise). Pass ``api_version="v2"`` to use GET /v2/events/journals/status.
        The v2 stream is not compatible with v1: its event ids (ULIDs) are always
        different and the number of events may differ, so do not reuse v1 cursors
        with v2.

        Args:
            filter: The arguments for filtering the events stream.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event ULID to resume from instead of the bare event data strings. It also
              raises ``APIError`` on error responses, ``EventStreamError`` when the
              server reports dropped events or a failure, and ``ValueError`` on an
              event without a ULID. Defaults to False.
            api_version: ``"v1"`` or ``"v2"``. Defaults to the client's API version.

        Raises:
            ValueError: If ``api_version`` is not one of the values above, or (when
              ``api_version`` or ``include_event_id`` is set) if the filter is not valid
              for a v2 endpoint. With ``include_event_id``, also on an event without a
              ULID.
            APIError: When ``api_version`` or ``include_event_id`` is set and the API
              returns an error status.
            EventStreamError: When ``api_version`` or ``include_event_id`` is set and
              the server reports that it dropped events or is closing the stream on
              an error.

        Returns:
            Generator: Yields events as they arrive
        """
        version = self._event_api_version(api_version)

        yield from self._stream_events(
            f"/{version}/events/journals/status",
            filter,
            include_event_id,
            strict=include_event_id or api_version is not None,
        )

    @overload
    def get_transfer_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_transfer_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_transfer_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    @_deprecated(
        "get_transfer_events is deprecated and will be removed in a future version. "
        "The legacy transfer events endpoint (GET /v1/events/transfers/status) is deprecated; "
        "use get_funding_status_events (GET /v2/events/funding/status) instead",
    )
    def get_transfer_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        .. deprecated:: 0.45.0
            The legacy transfer events endpoint this method calls (GET /v1/events/transfers/status)
            is deprecated and only available to existing broker partners.
            Please use ``get_funding_status_events`` (GET /v2/events/funding/status)
            instead. Its events use a different schema.

        Subscribes to SSE stream for transfer status events.

        Use ``contextlib.closing`` around the iterator if you may stop early.

        Args:
            filter: The arguments for filtering the events stream.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event ULID to resume from instead of the bare event data strings. It also
              raises ``APIError`` on error responses, ``EventStreamError`` when the
              server reports dropped events or a failure, and ``ValueError`` on an
              event without a ULID. Defaults to False.

        Returns:
            Generator: Yields events as they arrive
        """
        yield from self._stream_events(
            f"/{self._api_version}/events/transfers/status",
            filter,
            include_event_id,
            strict=include_event_id,
        )

    @overload
    def get_non_trading_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_non_trading_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_non_trading_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    def get_non_trading_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Subscribes to SSE stream for non trading activity events.

        Alpaca documents the activities stream (``get_activity_events``, GET
        /v2beta1/events/activities) as the successor of this stream, with a richer
        schema that also covers trade activities.

        Use ``contextlib.closing`` around the iterator if you may stop early.

        Args:
            filter: The arguments for filtering the events stream.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event ULID to resume from instead of the bare event data strings. It also
              raises ``APIError`` on error responses, ``EventStreamError`` when the
              server reports dropped events or a failure, and ``ValueError`` on an
              event without a ULID. Defaults to False.

        Returns:
            Generator: Yields events as they arrive
        """
        yield from self._stream_events(
            f"/{self._api_version}/events/nta",
            filter,
            include_event_id,
            strict=include_event_id,
        )

    @overload
    def get_funding_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_funding_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_funding_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    def get_funding_status_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Subscribes to SSE stream for funding status events.

        Uses GET /v2/events/funding/status, which streams status changes of funding
        entities (such as ACH relationships, banks and transfers) as Alpaca's
        backoffice processes them, for end-user and firm accounts. It replaces the
        deprecated ``get_transfer_events``, with a different event schema.

        Use ``since``/``until`` (dates) or ``since_ulid``/``until_ulid`` (event ULIDs)
        to choose where in the event history to start. Without ``since`` or
        ``since_ulid`` the stream only sends new events.

        Args:
            filter: The arguments for filtering the events stream. Pass a ULID cursor
              as ``since_ulid``/``until_ulid``; it is sent as ``since_id``/``until_id``,
              the names this endpoint uses.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event cursor to resume from, instead of the bare event data strings.

        Raises:
            ValueError: If the filter sets integer ``since_id``/``until_id`` (this
              endpoint only accepts ULIDs), or a date and a ULID for the same bound.
            APIError: If the API returns an error status.

        Returns:
            Iterator: Yields events as they arrive
        """
        yield from self._stream_events(
            "/v2/events/funding/status", filter, include_event_id, strict=True
        )

    @overload
    def get_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[False] = False,
    ) -> Generator[str, None, None]: ...

    @overload
    def get_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: Literal[True],
    ) -> Generator[StreamEvent, None, None]: ...

    @overload
    def get_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool,
    ) -> Generator[Union[str, StreamEvent], None, None]: ...

    def get_activity_events(
        self,
        filter: Optional[GetEventsRequest] = None,
        *,
        include_event_id: bool = False,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Subscribes to SSE stream for account activity events.

        Uses GET /v2beta1/events/activities, which streams account activities
        (trade and non-trade, such as fees). Alpaca documents it as the successor of
        the non-trading activities stream (``get_non_trading_activity_events``).

        Use ``since``/``until`` (``YYYY-MM-DD`` dates, or RFC3339 timestamps as
        strings) or ``since_ulid``/``until_ulid`` (event ULIDs) to choose where in
        the event history to start. Without ``since`` or ``since_ulid`` the stream
        only sends new events.

        Args:
            filter: The arguments for filtering the events stream. Pass a ULID cursor
              as ``since_ulid``/``until_ulid``; it is sent as ``since_id``/``until_id``,
              the names this endpoint uses.
            include_event_id: If True, yield ``StreamEvent`` objects that carry the
              event cursor to resume from, instead of the bare event data strings.

        Raises:
            ValueError: If the filter sets integer ``since_id``/``until_id`` (this
              endpoint only accepts ULIDs), or a date and a ULID for the same bound.
            APIError: If the API returns an error status.

        Returns:
            Iterator: Yields events as they arrive
        """
        yield from self._stream_events(
            "/v2beta1/events/activities", filter, include_event_id, strict=True
        )

    def _event_api_version(self, api_version: Optional[str]) -> str:
        """
        Returns the API version an events call uses: ``api_version`` if given,
        otherwise the client's.

        Raises:
            ValueError: If ``api_version`` is given and is not ``"v1"`` or ``"v2"``.
        """
        if api_version is None:
            return self._api_version
        if api_version not in _EVENT_API_VERSIONS:
            raise ValueError(
                f"api_version must be one of {', '.join(_EVENT_API_VERSIONS)}, "
                f"got {api_version!r}"
            )
        return api_version

    def _stream_events(
        self,
        path: str,
        filter: Optional[GetEventsRequest],
        include_event_id: bool,
        strict: bool,
    ) -> Generator[Union[str, StreamEvent], None, None]:
        """
        Opens an events SSE stream and yields its events.

        ``strict`` turns on handling that would change what existing calls send or
        return, so it is only set on calls that opt in to something new
        (``include_event_id``, an explicit ``api_version``). Under ``strict``:

        * on endpoints other than v1, ULID cursors are renamed to the v2 param names, and a
          filter v2 cannot accept raises ``ValueError`` before anything is sent
          (see ``_to_v2_event_cursor_params``);
        * an error status raises ``APIError`` instead of ending the stream silently;
        * a comment reporting dropped events or a server error raises
          ``EventStreamError`` instead of being skipped.

        Without ``strict`` the filter is sent as given and an error status ends the
        stream without raising.

        Redirects are refused with ``APIError`` in both modes.

        Args:
            path: The endpoint path, including the API version (e.g. ``/v2/events/trades``).
            filter: The arguments for filtering the events stream.
            include_event_id: If True, yield ``StreamEvent`` objects instead of the bare
              data, and raise ``ValueError`` on an event that carries no ULID.
            strict: Apply the validation and error handling described above.

        Returns:
            Generator: Yields events as they arrive
        """
        # Only the v1 endpoints take ULIDs as ``since_ulid``/``until_ulid``.
        if filter is not None and strict and not path.startswith("/v1/"):
            params = self._to_v2_event_cursor_params(filter)
        else:
            params = filter.to_request_fields() if filter else {}

        response = self._session.get(
            url=self._base_url + path,
            params=params,
            stream=True,
            headers=self._get_sse_headers(),
            allow_redirects=False,
        )

        try:
            if response.is_redirect:
                raise APIError(response.text or "SSE redirect refused")

            if strict:
                try:
                    response.raise_for_status()
                except HTTPError as http_error:
                    raise APIError(response.text, http_error) from http_error

            client = sseclient.SSEClient(
                _EventStreamWatcher(response) if strict else response
            )

            for event in client.events():
                if not include_event_id:
                    yield event.data
                    continue

                cursor = self._event_cursor(event.data)
                if cursor is None:
                    raise ValueError(
                        f"{path} sent an event without a ULID (event_ulid, or a "
                        f"string event_id on v2), so it has no cursor to resume "
                        f"from: {event.data[:200]!r}"
                    )
                yield StreamEvent(cursor=cursor, data=event.data)
        finally:
            response.close()

    @staticmethod
    def _event_cursor(data: str) -> Optional[str]:
        """
        Returns the ULID to resume a stream from, for one event, or None if it has none.

        Alpaca's event payloads always carry their ULID (the events service does not
        send an event without one): ``event_ulid`` on v1 streams, and ``event_id`` (a
        ULID string) on v2 streams. Integer ``event_id`` values are legacy ids, not
        cursors. The SSE ``id`` field is not used: the service never sends it.
        """
        try:
            payload = json.loads(data)
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            for key in ("event_ulid", "event_id"):
                value = payload.get(key)
                if isinstance(value, str) and value:
                    return value

        return None

    @staticmethod
    def _to_v2_event_cursor_params(request: GetEventsRequest) -> dict:
        """
        Renames ULID cursor params to the names the v2 events endpoints expect.

        The v1 endpoints take event ULIDs as ``since_ulid``/``until_ulid`` (and
        deprecated integer ids as ``since_id``/``until_id``). Later versions (``v2``,
        ``v2beta1``) take ULIDs as ``since_id``/``until_id`` and have no ``*_ulid``
        params, so callers keep using ``since_ulid``/``until_ulid``
        and this maps them. Only used on strict paths (see ``_stream_events``).

        Raises:
            ValueError: If ``id`` or an integer ``since_id``/``until_id`` is set, a
              bound is blank, a date and a ULID are set for the same bound, or an
              end bound is set without its corresponding start bound.
        """
        if request.id is not None:
            raise ValueError("id is not supported by v2 events endpoints.")

        # Serialization omits empty strings, which would silently remove a bound.
        for field in ("since", "until", "since_ulid", "until_ulid"):
            value = getattr(request, field)
            if isinstance(value, str) and not value.strip():
                raise ValueError(f"{field} cannot be blank on v2 events endpoints.")

        requested = request.to_request_fields()
        params = requested.copy()

        for bound in ("since", "until"):
            id_key = f"{bound}_id"
            ulid_key = f"{bound}_ulid"

            if id_key in params:
                raise ValueError(
                    f"{id_key} (integer event id) is not supported by v2 events "
                    f"endpoints. Use {ulid_key} instead."
                )

            if bound in params and ulid_key in params:
                raise ValueError(
                    f"{bound} and {ulid_key} can't be used together on v2 events "
                    "endpoints. Set only one of them."
                )

            if ulid_key in params:
                params[id_key] = params.pop(ulid_key)

        for start, end in (("since", "until"), ("since_ulid", "until_ulid")):
            if end in requested and start not in requested:
                raise ValueError(
                    f"{end} requires {start} on v2 events endpoints. Set {start} too."
                )

        return params

    def _get_sse_headers(self) -> dict:
        return self._sse_headers()

    # ############################## REBALANCING ################################# #

    def create_portfolio(
        self, portfolio_request: CreatePortfolioRequest
    ) -> Union[Portfolio, RawData]:
        """
        Create a new portfolio.

        ref. https://docs.alpaca.markets/us/reference/post-v1-rebalancing-portfolios

        Args:
            portfolio_request (CreatePortfolioRequest): The details required to create a new portfolio.

        Returns:
            Portfolio: Newly created portfolio.
        """

        response = self.post(
            "/rebalancing/portfolios", data=portfolio_request.to_request_fields()
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Portfolio, response)

    def get_all_portfolios(
        self,
        filter: Optional[GetPortfoliosRequest] = None,
    ) -> Union[List[Portfolio], List[RawData]]:
        """
        Retrieves all portfolios based on the filter provided.

        ref. https://docs.alpaca.markets/us/reference/get-v1-rebalancing-portfolios

        Args:
            filter (Optional[GetPortfoliosRequest]): Filter criteria to narrow down portfolio list.

        Returns:
            List[Portfolio]: List of portfolios.
        """

        response = self.get(
            "/rebalancing/portfolios", filter.to_request_fields() if filter else {}
        )

        if self._use_raw_data:
            return response

        return _parse_from_response(List[Portfolio], response)

    def get_portfolio_by_id(
        self, portfolio_id: Union[UUID, str]
    ) -> Union[Portfolio, RawData]:
        """
        Retrieves a specific portfolio using its ID.

        Args:
            portfolio_id (Union[UUID, str]): The ID of the desired portfolio.

        Returns:
            Portfolio: The portfolio queried.
        """

        response = self.get(f"/rebalancing/portfolios/{portfolio_id}")

        if self._use_raw_data:
            return response

        return _build_from_response(Portfolio, response)

    def update_portfolio_by_id(
        self,
        portfolio_id: Union[UUID, str],
        update_request: UpdatePortfolioRequest,
    ) -> Union[Portfolio, RawData]:
        """
        Updates a portfolio by ID.
        If weights or conditions are changed, all subscribed accounts will be evaluated for rebalancing at the next opportunity (normal market hours).
        If a cooldown is active on the portfolio, the rebalancing will occur after the cooldown expired.

        ref. https://docs.alpaca.markets/us/reference/patch-v1-rebalancing-portfolios-portfolio_id-1

        Args:
            portfolio_id (Union[UUID, str]): The ID of the portfolio to be updated.
            update_request: The details to be updated for the portfolio.

        Returns:
            Portfolio: Updated portfolio.
        """
        portfolio_id = validate_uuid_id_param(portfolio_id)

        response = self.patch(
            f"/rebalancing/portfolios/{portfolio_id}",
            data=update_request.to_request_fields(),
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Portfolio, response)

    def inactivate_portfolio_by_id(self, portfolio_id: Union[UUID, str]) -> None:
        """
        Sets a portfolio to “inactive”, so it can be filtered out of the list request.
        Only permitted if there are no active subscriptions to this portfolio and this portfolio is not a listed in the weights of any active portfolios.
        Inactive portfolios cannot be linked in new subscriptions or added as weights to new portfolios.

        ref. https://docs.alpaca.markets/us/reference/delete-v1-rebalancing-portfolios-portfolio_id-1

        Args:
            portfolio_id (Union[UUID, str]): The ID of the portfolio to be inactivated.
        """
        portfolio_id = validate_uuid_id_param(portfolio_id)

        self.delete(
            f"/rebalancing/portfolios/{portfolio_id}",
        )

    def create_subscription(
        self, subscription_request: CreateSubscriptionRequest
    ) -> Union[Subscription, RawData]:
        """
        Create a new subscription.

        Args:
            subscription_request (CreateSubscriptionRequest): The details required to create a new subscription.

        Returns:
            Subscription: Newly created subscription.
        """

        response = self.post(
            "/rebalancing/subscriptions", data=subscription_request.to_request_fields()
        )

        if self._use_raw_data:
            return response

        return _build_from_response(Subscription, response)

    def get_subscriptions(
        self,
        filter: Optional[GetSubscriptionsRequest] = None,
        max_items_limit: Optional[int] = None,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        List[Subscription],
        Iterator[List[Subscription]],
        SubscriptionPage,
        List[RawData],
        Iterator[List[RawData]],
        RawData,
    ]:
        """
        Retrieves subscriptions based on the filter provided.

        ref. https://docs.alpaca.markets/us/reference/get-v1-rebalancing-subscriptions-1

        Args:
            filter (Optional[GetSubscriptionsRequest]): Filter criteria to narrow down subscription list.
              Set ``page_token`` to request the page after a ``SubscriptionPage``.
            max_items_limit (Optional[int]): A maximum number of items to return over all for when handle_pagination is
              of type `PaginationType.FULL`. Ignored otherwise.
            handle_pagination (Optional[PaginationType]): What kind of pagination you want. If None then defaults to
              `PaginationType.FULL`.

        Returns:
            Union[List[Subscription], Iterator[List[Subscription]], SubscriptionPage]:
            Every subscription for ``PaginationType.FULL``, an iterator of pages
            for ``PaginationType.ITERATOR``, or one ``SubscriptionPage``
            (including ``next_page_token``) for ``PaginationType.NONE``.
        """
        handle_pagination = BrokerClient._validate_pagination(
            max_items_limit, handle_pagination
        )
        params = filter.to_request_fields() if filter else {}

        if handle_pagination == PaginationType.NONE:
            return self._get_single_page(
                "/rebalancing/subscriptions", params, SubscriptionPage
            )

        subscriptions_iterator = self._iterate_over_pages(
            endpoint="/rebalancing/subscriptions",
            params=params,
            response_field="subscriptions",
            base_model_type=Subscription,
            max_items_limit=max_items_limit,
        )

        return BrokerClient._return_paginated_result(
            subscriptions_iterator, handle_pagination
        )

    @_deprecated(
        "get_all_subscriptions is deprecated and will be removed in a future version. "
        "Please use `get_subscriptions()` instead",
    )
    def get_all_subscriptions(
        self,
        filter: Optional[GetSubscriptionsRequest] = None,
        max_items_limit: Optional[int] = None,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[List[Subscription], List[RawData]]:
        """
        .. deprecated:: 0.45.0
            get_all_subscriptions is deprecated and will be removed in a future version.
            Please use `get_subscriptions()` instead. With `PaginationType.NONE` it
            returns a `SubscriptionPage` that includes `next_page_token`.

        Retrieves all subscriptions based on the filter provided.

        ref. https://docs.alpaca.markets/us/reference/get-v1-rebalancing-subscriptions-1

        Args:
            filter (Optional[GetSubscriptionsRequest]): Filter criteria to narrow down subscription list.
            max_items_limit (Optional[int]): A maximum number of items to return over all for when handle_pagination is
              of type `PaginationType.FULL`. Ignored otherwise.
            handle_pagination (Optional[PaginationType]): What kind of pagination you want. If None then defaults to
              `PaginationType.FULL`, so this deprecated method still returns every subscription.

        Returns:
            List[Subscription]: List of subscriptions.
        """
        # Deprecated "get all" keeps fetching every page when the caller omits the argument.
        if handle_pagination is None:
            handle_pagination = PaginationType.FULL
        result = self.get_subscriptions(filter, max_items_limit, handle_pagination)
        if handle_pagination != PaginationType.NONE:
            return result
        # Released behavior: one page is returned as its item list, without the token.
        if self._use_raw_data:
            items = result.get("subscriptions") if isinstance(result, dict) else None
            return items if isinstance(items, list) else []
        return result.subscriptions

    def get_subscription_by_id(
        self, subscription_id: Union[UUID, str]
    ) -> Union[Subscription, RawData]:
        """
        Get a subscription by its ID.

        Args:
            subscription_id (Union[UUID, str]): The ID of the desired subscription.

        Returns:
            Subscription: The subscription queried.
        """
        subscription_id = validate_uuid_id_param(subscription_id)

        response = self.get(f"/rebalancing/subscriptions/{subscription_id}")

        if self._use_raw_data:
            return response

        return _build_from_response(Subscription, response)

    def unsubscribe_account(self, subscription_id: Union[UUID, str]) -> None:
        """
        Deletes the subscription which stops the rebalancing of an account.

        Args:
            subscription_id (Union[UUID, str]): The ID of the subscription to be removed.
        """
        subscription_id = validate_uuid_id_param(subscription_id)

        self.delete(
            f"/rebalancing/subscriptions/{subscription_id}",
        )

    def create_manual_run(
        self, rebalancing_run_request: CreateRunRequest
    ) -> Union[RebalancingRun, RawData]:
        """
        Create a new manual rebalancing run.

        Args:
            rebalancing_run_request: The details required to create a new rebalancing run.

        Returns:
            RebalancingRun: The rebalancing run initiated.
        """

        response = self.post(
            "/rebalancing/runs", data=rebalancing_run_request.to_request_fields()
        )

        if self._use_raw_data:
            return response

        return _build_from_response(RebalancingRun, response)

    def get_runs(
        self,
        filter: Optional[GetRunsRequest] = None,
        max_items_limit: Optional[int] = None,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[
        List[RebalancingRun],
        Iterator[List[RebalancingRun]],
        RebalancingRunPage,
        List[RawData],
        Iterator[List[RawData]],
        RawData,
    ]:
        """
        Get rebalancing runs.

        ref. https://docs.alpaca.markets/us/reference/get-v1-rebalancing-runs

        Args:
            filter (Optional[GetRunsRequest]): Filter criteria to narrow down run list.
              Set ``page_token`` to request the page after a ``RebalancingRunPage``.
            max_items_limit (Optional[int]): A maximum number of items to return over all for when handle_pagination is
              of type `PaginationType.FULL`. Ignored otherwise.
            handle_pagination (Optional[PaginationType]): What kind of pagination you want. If None then defaults to
              `PaginationType.FULL`.

        Returns:
            Union[List[RebalancingRun], Iterator[List[RebalancingRun]], RebalancingRunPage]:
            Every run for ``PaginationType.FULL``, an iterator of pages for
            ``PaginationType.ITERATOR``, or one ``RebalancingRunPage``
            (including ``next_page_token``) for ``PaginationType.NONE``.
        """
        handle_pagination = BrokerClient._validate_pagination(
            max_items_limit, handle_pagination
        )
        params = filter.to_request_fields() if filter else {}

        if handle_pagination == PaginationType.NONE:
            return self._get_single_page(
                "/rebalancing/runs", params, RebalancingRunPage
            )

        runs_iterator = self._iterate_over_pages(
            endpoint="/rebalancing/runs",
            params=params,
            response_field="runs",
            base_model_type=RebalancingRun,
            max_items_limit=max_items_limit,
        )

        return BrokerClient._return_paginated_result(runs_iterator, handle_pagination)

    @_deprecated(
        "get_all_runs is deprecated and will be removed in a future version. "
        "Please use `get_runs()` instead",
    )
    def get_all_runs(
        self,
        filter: Optional[GetRunsRequest] = None,
        max_items_limit: Optional[int] = None,
        handle_pagination: Optional[PaginationType] = None,
    ) -> Union[List[RebalancingRun], List[RawData]]:
        """
        .. deprecated:: 0.45.0
            get_all_runs is deprecated and will be removed in a future version.
            Please use `get_runs()` instead. With `PaginationType.NONE` it returns
            a `RebalancingRunPage` that includes `next_page_token`.

        Get all runs.

        Args:
            filter (Optional[GetRunsRequest]): Filter criteria to narrow down run list.
            max_items_limit (Optional[int]): A maximum number of items to return over all for when handle_pagination is
              of type `PaginationType.FULL`. Ignored otherwise.
            handle_pagination (Optional[PaginationType]): What kind of pagination you want. If None then defaults to
              `PaginationType.FULL`, so this deprecated method still returns every run.

        Returns:
            List[RebalancingRun]: List of rebalancing runs.
        """
        # Deprecated "get all" keeps fetching every page when the caller omits the argument.
        if handle_pagination is None:
            handle_pagination = PaginationType.FULL
        result = self.get_runs(filter, max_items_limit, handle_pagination)
        if handle_pagination != PaginationType.NONE:
            return result
        # Released behavior: one page is returned as its item list, without the token.
        if self._use_raw_data:
            items = result.get("runs") if isinstance(result, dict) else None
            return items if isinstance(items, list) else []
        return result.runs

    def get_run_by_id(self, run_id: Union[UUID, str]) -> Union[RebalancingRun, RawData]:
        """
        Get a run by its ID.

        Args:
            run_id (Union[UUID, str]): The ID of the desired rebalancing run.

        Returns:
            RebalancingRun: The rebalancing run queried.
        """
        run_id = validate_uuid_id_param(run_id)

        response = self.get(f"/rebalancing/runs/{run_id}")

        if self._use_raw_data:
            return response

        return _build_from_response(RebalancingRun, response)

    def cancel_run_by_id(self, run_id: Union[UUID, str]) -> None:
        """
        Cancels a run.

        Only runs within certain statuses (QUEUED, CANCELED, SELLS_IN_PROGRESS, BUYS_IN_PROGRESS) are cancelable.
        If this endpoint is called after orders have been submitted, we’ll attempt to cancel the orders.

        Args:
            run_id (Union[UUID, str]): The ID of the desired rebalancing run.
        """
        run_id = validate_uuid_id_param(run_id)

        self.delete(f"/rebalancing/runs/{run_id}")

    def exercise_options_position_for_account_by_id(
        self,
        symbol_or_contract_id: Union[UUID, str],
        account_id: Union[UUID, str],
        commission: Optional[float] = None,
        qty: Optional[str] = None,
    ) -> Union[OptionExerciseResponse, RawData, None]:
        """
        This endpoint enables the correspondent to exercise a held option contract for an account, converting it into the underlying asset based on the specified terms.
        When ``qty`` is omitted, every held contract of this option is exercised.
        By default, Alpaca will automatically exercise in-the-money (ITM) contracts at expiry.
        Exercise requests will be processed immediately once received. Exercise requests submitted outside market hours will be rejected.
        To cancel an exercise request or to submit a Do-not-exercise (DNE) instruction, please contact our support team.

        Args:
            account_id (Union[UUID, str]): The Account id you wish to retrieve CIPInfo for
            symbol_or_contract_id (Union[UUID, str]): Option contract symbol or ID.
            commission (Optional[float]): The dollar value commission you want to charge the end user.
            qty (Optional[str]): Number of contracts to exercise. Omit to exercise every held contract.

        Returns:
            Union[OptionExerciseResponse, RawData, None]: Quantities exercised and remaining.
            ``None`` when the server sends no body.
        """

        account_id = validate_uuid_id_param(account_id)
        symbol_or_contract_id = validate_symbol_or_contract_id(symbol_or_contract_id)
        req = CreateOptionExerciseRequest(commission=commission, qty=qty)

        params = req.to_request_fields()
        response = self.post(
            f"/trading/accounts/{account_id}/positions/{symbol_or_contract_id}/exercise",
            params,
        )
        if not response:
            return None
        if self._use_raw_data:
            return response
        return OptionExerciseResponse(**response)
