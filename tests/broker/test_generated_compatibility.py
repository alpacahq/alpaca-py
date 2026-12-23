import ast
import importlib
import inspect
import pickle
import re
import subprocess
import sys
import warnings
from pathlib import Path

import pytest
from pydantic import BaseModel

import alpaca.broker
from alpaca._deprecating_enum import DeprecatingEnumMeta
from alpaca.broker import enums, models, requests
from alpaca.broker._generated import enums as generated_enums
from alpaca.broker._generated import models as generated_models
from alpaca.broker._generated import requests as generated_requests
from alpaca.common._deprecation import (
    build_from_response,
    compatibility_shape_message,
)
from alpaca.common.models import ModelWithID
from alpaca.trading import enums as trading_enums
from alpaca.trading import models as trading_models
from alpaca.trading._generated import models as generated_trading_models

# Same-name generated types that intentionally keep the handwritten public binding.
# Generated implementations stay available from alpaca.broker._generated.*.
SAME_NAME_LEGACY = {
    "enums": {
        "AgreementType",  # public keeps deprecated short aliases and CUSTODIAL_CUSTOMER
        "JournalEntryType",  # public keeps deprecated CASH/SECURITY aliases
        "TransferStatus",  # public keeps deprecated SETTLED
    },
    "models": {
        "ACHRelationship",  # public keeps processor_token; generated adds requiredness drift
        "Account",  # public keeps custom __init__ and kyc_results / account_sub_type
        "AccountExtended",  # public keeps newly documented account response fields
        "AccountDocument",  # public uses content/mime_type; generated is TradeDocument-shaped
        "BankAdditionalFields",  # public keeps intermediary-bank instructions
        "Bank",  # generated adds extra_fields
        "BatchJournalResponse",  # public subclasses legacy Journal
        "Beneficiary",  # public keeps the documented IRA beneficiary shape
        "CIPDocument",  # public keeps compromised_document spelling
        "CIPPhoto",  # public keeps face_comparision spelling
        "Disclosures",  # generated adds employment_sector / context
        "Agreement",  # public keeps str signed_at and the short-name AgreementType
        "CIPIdentity",  # public keeps CIPResult/CIPStatus enums and datetime created_at
        "CIPInfo",  # public keeps required ids/timestamps and CIPProvider list
        "CIPWatchlist",  # public keeps CIPResult/CIPStatus enums and datetime created_at
        "Identity",  # generated adds investment-profile fields
        "Journal",  # generated adds created_at / transmitter_info
        "Order",  # public subclasses Trading Order and adds commission
        "Portfolio",  # public keeps rebalance_conditions field name
        "RebalancingConditions",  # public keeps float percent and enum type/sub_type
        "TradeAccount",  # public subclasses Trading TradeAccount with broker fields
        "Transfer",  # generated adds ira / hold_until / instant_amount
        "TransferIRADetails",  # public keeps documented IRA distribution fields
    },
    "requests": {
        "CreateACHRelationshipRequest",  # generated adds instant / processor_token
        "CreateBankRequest",  # generated adds extra_fields; public keeps ABA/BIC validator
        "CreateJournalRequest",  # public keeps float amount and entry-type validators
    },
}

# Members an enum shape keeps although its generated twin lacks them, so they are not
# deprecated.
KEPT_MEMBERS_MISSING_FROM_TWIN: dict[str, set[str]] = {}

PACKAGE = alpaca.broker

# Same-name public types that subclass the generated type to attach SDK-only behavior
# (not temporary compatibility shapes, so they are not deprecated).
SAME_NAME_SDK_EXTENSIONS = {
    "enums": set(),
    "models": {
        "Contact",  # keeps the published usa_state_has_value validator
        "TrustedContact",  # accepts a deprecated string street_address and stores a list
    },
    "requests": set(),
}

PUBLIC_MODULES = {
    "enums": (enums, generated_enums),
    "models": (models, generated_models),
    "requests": (requests, generated_requests),
}


def _generated_class_names(generated_module) -> set[str]:
    tree = ast.parse(Path(generated_module.__file__).read_text())
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(
                target.id for target in node.targets if isinstance(target, ast.Name)
            )
    return names


def _replacements_from_deprecated(message: str) -> list[str]:
    # "Please use `New` instead." (enums) or "use New instead." (models, requests).
    # A message may name more than one replacement, each in backticks.
    match = re.search(r"\buse (.+?) instead", message)
    if not match:
        return []
    return re.findall(r"`(\w+)`", match.group(1)) or [match.group(1)]


@pytest.mark.parametrize(
    ("broker_name", "trading_name"),
    [
        ("AccountConfiguration", "AccountConfiguration"),
        ("AllAccountsPositions", "AllAccountsPositions"),
        ("BaseActivity", "BaseActivity"),
        ("BrokerAsset", "Asset"),
        ("BrokerClock", "Clock"),
        ("BrokerNonTradeActivity", "NonTradeActivity"),
        ("BrokerPortfolioHistory", "PortfolioHistory"),
        ("BrokerPosition", "Position"),
        ("BrokerTradeActivity", "TradeActivity"),
        ("BrokerWatchlist", "Watchlist"),
        ("Calendar", "Calendar"),
        ("ClosePositionResponse", "ClosePositionResponse"),
        ("CorporateActionAnnouncement", "CorporateActionAnnouncement"),
    ],
)
def test_broker_exports_preserve_legacy_class_identity_and_pickle_path(
    broker_name, trading_name
):
    broker_model = getattr(models, broker_name)
    trading_model = getattr(trading_models, trading_name)

    assert broker_model is trading_model
    assert f"class {trading_name}(" in inspect.getsource(broker_model)
    assert pickle.dumps(broker_model, protocol=0) == (
        f"calpaca.trading.models\n{trading_name}\np0\n.".encode()
    )


def test_account_configuration_patch_method_keeps_its_public_pickle_path():
    method = models.AccountConfiguration.to_patch_payload
    assert method.__module__ == "alpaca.trading.models"
    assert pickle.loads(pickle.dumps(method)) is method


def test_broker_extensions_preserve_legacy_base_classes():
    assert issubclass(models.Order, trading_models.Order)
    assert issubclass(models.TradeAccount, trading_models.TradeAccount)


@pytest.mark.parametrize(
    "broker_model",
    [
        models.AccountConfiguration,
        models.BrokerClock,
        models.BrokerNonTradeActivity,
        models.Order,
        models.TradeAccount,
    ],
)
def test_shared_models_can_be_subclassed_with_a_consumer_metaclass(broker_model):
    class ConsumerMeta(type(BaseModel)):
        pass

    class ConsumerModel(BaseModel, metaclass=ConsumerMeta):
        label: str

    class ConsumerResponse(broker_model, ConsumerModel):
        pass

    assert type(ConsumerResponse) is ConsumerMeta
    assert issubclass(ConsumerResponse, broker_model)
    assert set(ConsumerResponse.model_fields) == {
        *broker_model.model_fields,
        "label",
    }


@pytest.mark.parametrize(
    "first_module",
    [
        "alpaca.common._legacy_models",
        "alpaca.broker",
        "alpaca.trading.models",
    ],
)
def test_shared_models_bootstrap_from_each_public_entry_point(first_module):
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import importlib.util
import inspect
import pickle
import sys

importlib.import_module(sys.argv[1])
from alpaca.broker.models import AccountConfiguration, BrokerClock

if sys.argv[1] != "alpaca.trading.models":
    assert "alpaca.trading.models" not in sys.modules
    from alpaca.common._deprecation import parse_from_response

    raw_clock = {
        "timestamp": "2026-01-01T00:00:00Z",
        "is_open": False,
        "next_open": "2026-01-02T00:00:00Z",
        "next_close": "2026-01-02T12:00:00Z",
    }
    assert type(parse_from_response(list[BrokerClock], [raw_clock])[0]) is BrokerClock
    assert "alpaca.trading.models" not in sys.modules

assert "class Clock(" in inspect.getsource(BrokerClock)
assert pickle.loads(pickle.dumps(BrokerClock)) is BrokerClock
patch_method = AccountConfiguration.to_patch_payload
assert pickle.loads(pickle.dumps(patch_method)) is patch_method
assert importlib.util.find_spec("alpaca.trading._legacy_models") is None

from alpaca.trading import *
from alpaca.trading.models import Clock as LegacyClock
assert Clock is LegacyClock is BrokerClock
assert TradingClient.__name__ == "TradingClient"
assert TradingStream.__name__ == "TradingStream"
""",
            first_module,
        ],
        check=True,
    )


def test_shared_model_source_waits_for_concurrent_trading_import():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from importlib import import_module
import inspect
import sys
from threading import Event

from alpaca.broker.models import BrokerClock

module_name = "alpaca.trading.models"
assert module_name not in sys.modules
import_started = Event()
release_import = Event()
inspection_started = Event()

def pause_trading_import(frame, event, arg):
    if (
        event == "call"
        and frame.f_globals.get("__name__") == module_name
        and frame.f_code.co_name == "<module>"
    ):
        import_started.set()
        assert release_import.wait(5)

def import_trading():
    sys.settrace(pause_trading_import)
    try:
        return import_module(module_name)
    finally:
        sys.settrace(None)

def inspect_clock():
    inspection_started.set()
    return inspect.getsource(BrokerClock)

with ThreadPoolExecutor(max_workers=2) as executor:
    importing = executor.submit(import_trading)
    try:
        assert import_started.wait(5)
        inspection = executor.submit(inspect_clock)
        assert inspection_started.wait(5)
        try:
            inspection.result(timeout=0.5)
        except TimeoutError:
            pass
        else:
            raise AssertionError("source lookup did not wait for the Trading import")
    finally:
        release_import.set()

    assert importing.result(timeout=5).Clock is BrokerClock
    assert "class Clock(" in inspection.result(timeout=5)
""",
        ],
        check=True,
        timeout=15,
    )


@pytest.mark.parametrize(
    ("module_name", "public_module", "generated_module"),
    [(name, public, generated) for name, (public, generated) in PUBLIC_MODULES.items()],
)
def test_every_generated_type_is_available_from_its_public_module(
    module_name, public_module, generated_module
):
    generated_names = _generated_class_names(generated_module)
    assert generated_names <= set(vars(public_module))

    mismatches = {
        name
        for name in generated_names
        if getattr(public_module, name) is not getattr(generated_module, name)
    }
    assert mismatches == (
        SAME_NAME_LEGACY[module_name] | SAME_NAME_SDK_EXTENSIONS[module_name]
    )


@pytest.mark.parametrize(
    ("public_module", "generated_module", "canonical_name"),
    [
        (enums, generated_enums, "AccountSubType"),
        (enums, generated_enums, "AccountType"),
        (enums, generated_enums, "ACHRelationshipStatus"),
        (enums, generated_enums, "BankStatus"),
        (enums, generated_enums, "JournalStatus"),
        (enums, generated_enums, "PortfolioStatus"),
        (enums, generated_enums, "TransferDirection"),
        (enums, generated_enums, "TransferType"),
        (enums, generated_enums, "DisclosuresEmploymentStatus"),
        (enums, generated_enums, "PortfolioRunStatus"),
        (models, generated_models, "SkippedOrder"),
        (requests, generated_requests, "CreateTransferRequest"),
        (requests, generated_requests, "CreateOrderRequest"),
        (requests, generated_requests, "AccountCreationRequest"),
    ],
)
def test_canonical_public_types_are_generated(
    public_module, generated_module, canonical_name
):
    assert getattr(public_module, canonical_name) is getattr(
        generated_module, canonical_name
    )


@pytest.mark.parametrize(
    ("module_path", "name", "canonical"),
    [
        ("alpaca.broker.models.accounts", "AgreementType", enums.AgreementType),
        ("alpaca.broker.models", "CIPProvider", enums.CIPProvider),
        ("alpaca.broker.models.cip", "CIPProvider", enums.CIPProvider),
        ("alpaca.broker.requests", "CalendarSubType", enums.CalendarSubType),
        ("alpaca.broker.requests", "DriftBandSubType", enums.DriftBandSubType),
        (
            "alpaca.broker.requests",
            "RebalancingConditionsType",
            enums.RebalancingConditionsType,
        ),
        ("alpaca.broker.models.cip", "ModelWithID", ModelWithID),
        (
            "alpaca.broker.client",
            "_BrokerAccountConfigurations",
            generated_models.AccountConfigurations,
        ),
        ("alpaca.broker.client", "_BrokerAsset", generated_models.Asset),
        (
            "alpaca.broker.client",
            "_BrokerLegacyCalendarDay",
            generated_models.LegacyCalendarDay,
        ),
        ("alpaca.broker.client", "_BrokerLegacyClock", generated_models.LegacyClock),
        (
            "alpaca.broker.client",
            "_TradingAccountConfigurations",
            generated_trading_models.AccountConfigurations,
        ),
    ],
)
def test_legacy_import_paths_stay_bound(module_path, name, canonical):
    module = importlib.import_module(module_path)
    assert getattr(module, name) is canonical


def test_models_agreement_type_uses_compatibility_shape():
    # alpaca.broker.models re-exports the enums-module compatibility shape (which keeps
    # the deprecated short member names), not the generated enum, so every public
    # AgreementType path resolves to the same shape and stays backwards compatible.
    assert models.AgreementType is enums.AgreementType
    assert models.AgreementType is not generated_enums.AgreementType


def test_trusted_contact_requires_a_contact_method():
    with pytest.raises(ValueError, match="At least one method of contact"):
        models.TrustedContact(given_name="Jane", family_name="Doe")

    contact = models.TrustedContact(
        given_name="Jane", family_name="Doe", email_address="jane@example.com"
    )
    assert contact.email_address == "jane@example.com"


def test_contact_leaves_the_usa_state_rule_to_the_api():
    # The Broker API requires contact.state on create only for US tax residents and
    # never checks presence on partial updates, so the SDK rejects nothing here
    # (as in earlier releases) and keeps usa_state_has_value for compatibility.
    assert issubclass(models.Contact, generated_models.Contact)
    assert hasattr(models.Contact, "usa_state_has_value")
    assert hasattr(requests.UpdatableContact, "usa_state_has_value")

    without_state = models.Contact(
        email_address="a@b.com",
        street_address=["1 Main"],
        city="San Mateo",
        country="USA",
    )
    assert without_state.state is None
    assert requests.UpdatableContact(country="USA").state is None

    contact = models.Contact(
        email_address="a@b.com",
        street_address=["1 Main"],
        city="San Mateo",
        state="CA",
        country="USA",
    )
    assert contact.state == "CA"


@pytest.mark.parametrize(
    ("module_name", "public_module"),
    [(name, public) for name, (public, _) in PUBLIC_MODULES.items()],
)
def test_same_name_legacy_types_are_deprecated(module_name, public_module):
    for name in SAME_NAME_LEGACY[module_name]:
        obj = getattr(public_module, name)
        assert hasattr(obj, "__deprecated__"), f"{name} should be deprecated"
        # Enum shapes add a sentence naming the members their twin lacks.
        assert obj.__deprecated__.startswith(compatibility_shape_message(name)), name


def test_same_name_legacy_enums_deprecate_only_the_members_their_twin_lacks():
    for name in SAME_NAME_LEGACY["enums"]:
        shape = getattr(enums, name)
        twin = getattr(generated_enums, name)
        # The enum's own deprecation is static only, so looking up a member the twin
        # also has stays silent at runtime.
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            shape(next(iter(twin)).value)
        missing_from_twin = set(shape.__members__) - set(twin.__members__)
        deprecated_members = set(DeprecatingEnumMeta._deprecations.get(shape, {}))
        assert (
            missing_from_twin - KEPT_MEMBERS_MISSING_FROM_TWIN.get(name, set())
            == deprecated_members
        ), name


def test_same_name_legacy_enums_keep_every_member_of_their_twin():
    # A response value only the generated twin knows must still parse into the public
    # shape, so every shape keeps each twin member's name and wire value.
    for name in SAME_NAME_LEGACY["enums"]:
        shape = getattr(enums, name)
        twin = getattr(generated_enums, name)
        assert set(twin.__members__) <= set(shape.__members__), name
        assert {member.value for member in twin} <= {
            member.value for member in shape
        }, name


def test_package_does_not_reexport_deprecation_helpers():
    for helper in (
        "deprecated",
        "compatibility_shape_message",
        "deprecate_compatibility_shape",
        "warn_on_direct_instantiation",
        "build_from_response",
    ):
        assert not hasattr(PACKAGE, helper), helper


@pytest.mark.parametrize(
    ("public_module",),
    [(enums,), (models,), (requests,)],
)
def test_deprecated_public_types_point_at_existing_replacements(public_module):
    deprecated_types = [
        (name, obj)
        for name, obj in vars(public_module).items()
        if isinstance(obj, type)
        and "__deprecated__" in obj.__dict__
        and obj.__module__.startswith(public_module.__name__)
    ]
    assert deprecated_types

    # A compatibility shape can live in a different public module than its generated
    # twin (RebalancingConditions is defined in requests; the generated one is a model).
    all_legacy = set().union(*SAME_NAME_LEGACY.values())

    for name, obj in deprecated_types:
        message = obj.__deprecated__
        if name in all_legacy:
            assert message.startswith(compatibility_shape_message(name)), name
            continue
        replacements = _replacements_from_deprecated(message)
        assert replacements, f"{name} has no 'use <Replacement> instead' message"
        for replacement in replacements:
            assert hasattr(
                public_module, replacement
            ), f"{name} points at missing replacement {replacement}"


def test_compatibility_shape_is_deprecated_without_a_runtime_warning():
    # Same-name shapes have nothing to migrate to: type checkers flag them, but
    # instantiating one must not warn, even with warnings turned into errors.
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        models.Identity(
            given_name="John",
            family_name="Doe",
            country_of_tax_residence="USA",
        )

    assert "OpenAPI-generated Identity" in models.Identity.__deprecated__


def test_deprecated_enum_warns_when_constructed():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        enums.RunType("full_rebalance")
        enums.RunStatus("QUEUED")
        enums.RunInitiatedFrom("api")
        enums.AccountEntities("contact")
        enums.CIPApprovalStatus("approved")
        enums.FundingSource("savings")
        enums.IdentifierType("ABA")
        enums.RecipientBankStatus("ACTIVE")
        enums.WeightType("cash")

    messages = [
        str(warning.message)
        for warning in caught
        if warning.category is DeprecationWarning
    ]
    assert any("PortfolioRunType" in message for message in messages)
    assert any("PortfolioRunStatus" in message for message in messages)
    assert any("PortfolioRunInitiator" in message for message in messages)
    assert any("GetAllAccountsEntitiesParameter" in message for message in messages)
    for replacement in (
        "CIPKYCApprovalStatus",
        "IdentityFundingSourceInner",
        "BankBankCodeType",
        "GetRecipientBanksStatusParameter",
        "PortfolioWeightRequestType",
    ):
        assert any(replacement in message for message in messages), replacement
    assert {member.value for member in enums.AccountEntities} == {
        member.value for member in enums.GetAllAccountsEntitiesParameter
    }


def test_journal_entry_type_short_names_are_deprecated_aliases():
    with pytest.warns(DeprecationWarning, match="JournalEntryType.JNLC") as caught:
        cash = enums.JournalEntryType.CASH
    assert [warning.filename for warning in caught] == [__file__]
    assert cash is enums.JournalEntryType.JNLC
    with pytest.warns(DeprecationWarning, match="JournalEntryType.JNLS"):
        assert enums.JournalEntryType.SECURITY is enums.JournalEntryType.JNLS

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert enums.JournalEntryType("JNLC") is enums.JournalEntryType.JNLC
        assert enums.JournalEntryType("JNLS") is enums.JournalEntryType.JNLS


def test_requests_accept_the_replacement_enums():
    runs = requests.GetRunsRequest(type=enums.PortfolioRunType.INVEST_CASH)
    assert type(runs.type) is enums.PortfolioRunType
    assert runs.to_request_fields()["type"] == "invest_cash"
    # Strings keep parsing into the legacy enum.
    assert type(requests.GetRunsRequest(type="invest_cash").type) is enums.RunType

    weight = requests.Weight(type=enums.PortfolioWeightRequestType.CASH, percent=10.0)
    assert weight.type == "cash"

    accounts = requests.ListAccountsRequest(
        entities=[enums.GetAllAccountsEntitiesParameter.CONTACT]
    )
    assert accounts.to_request_fields()["entities"] == ["contact"]

    documents = requests.GetTradeDocumentsRequest(
        type=enums.GetDocsForAccountTypeParameter.CRYPTO_ACCOUNT_STATEMENT
    )
    assert documents.to_request_fields()["type"] == "crypto_account_statement"

    with warnings.catch_warnings():
        # CreateACHRelationshipRequest is itself a compatibility shape.
        warnings.simplefilter("ignore", DeprecationWarning)
        relationship = requests.CreateACHRelationshipRequest(
            account_owner_name="Jane Doe",
            bank_account_type=enums.CreateACHRelationshipRequestBankAccountType.SAVINGS,
            bank_account_number="123456789",
            bank_routing_number="121000358",
        )
    assert relationship.to_request_fields()["bank_account_type"] == "SAVINGS"


@pytest.mark.parametrize(
    ("enum_cls", "value", "replacements"),
    [
        # A runtime warning would also fire for CHECKING and SAVINGS and double the
        # per-member warning on NONE.
        (
            enums.BankAccountType,
            "CHECKING",
            (
                "ACHRelationshipBankAccountType",
                "CreateACHRelationshipRequestBankAccountType",
            ),
        ),
        # A runtime warning would fire while parsing documents whose type this enum
        # lacks, since Pydantic calls the enum class to look them up.
        (
            enums.TradeDocumentType,
            "account_statement",
            ("AccountDocumentType", "GetDocsForAccountTypeParameter"),
        ),
        # Same for account documents whose type this enum lacks.
        (enums.DocumentType, "w8ben", ("OwnerDocumentType",)),
    ],
)
def test_statically_deprecated_enums_do_not_warn_at_runtime(
    enum_cls, value, replacements
):
    for replacement in replacements:
        assert replacement in enum_cls.__deprecated__

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        assert enum_cls(value).value == value


def test_trade_document_parses_types_missing_from_the_legacy_enum():
    def document(document_type: str):
        return models.TradeDocument(
            id="b0b6dd9d-8b9b-48a9-ba46-b9d54906e415",
            name="statement",
            type=document_type,
            date="2024-01-31",
        )

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        crypto = document("crypto_account_statement")
        options = document("options_application")
        legacy = document("tax_w8")

    assert crypto.type is enums.AccountDocumentType.CRYPTO_ACCOUNT_STATEMENT
    assert options.type is enums.AccountDocumentType.OPTIONS_APPLICATION
    # Values the legacy enum has keep parsing into it.
    assert legacy.type is enums.TradeDocumentType.TAX_W8


def test_account_document_parses_types_missing_from_the_legacy_enum():
    def document(document_type: str):
        # Built as the client builds responses: AccountDocument is itself a
        # compatibility shape that warns when instantiated directly.
        return build_from_response(
            models.AccountDocument,
            {
                "id": "b0b6dd9d-8b9b-48a9-ba46-b9d54906e415",
                "document_type": document_type,
            },
        )

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        w9 = document("w9")
        formation = document("company_formation")
        other = document("other")

    assert w9.document_type is enums.OwnerDocumentType.W9
    assert formation.document_type is enums.OwnerDocumentType.COMPANY_FORMATION
    # Values the legacy enum has keep parsing into it.
    assert other.document_type is enums.DocumentType.OTHER


def test_upload_document_request_accepts_the_generated_document_type():
    upload = requests.UploadDocumentRequest(
        document_type=enums.OwnerDocumentType.W9,
        content="ZGF0YQ==",
        mime_type=enums.UploadDocumentMimeType.PDF,
    )
    assert upload.to_request_fields()["document_type"] == "w9"

    # W8BEN still has to go through UploadW8BenDocumentRequest.
    with pytest.raises(ValueError, match="UploadW8BenDocument"):
        requests.UploadDocumentRequest(
            document_type=enums.OwnerDocumentType.W8BEN,
            content="ZGF0YQ==",
            mime_type=enums.UploadDocumentMimeType.PDF,
        )


def test_disclosures_accept_both_employment_status_enums():
    # EmploymentStatus tells callers to switch to DisclosuresEmploymentStatus, but
    # the replacement's values are lowercase. Both have to validate, with the
    # legacy enum first so existing uppercase payloads keep their type.
    # The old enum's runtime warning is off: Pydantic calls it while trying the
    # lowercase values, which would warn callers who already switched.
    assert "DisclosuresEmploymentStatus" in enums.EmploymentStatus.__deprecated__
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        enums.EmploymentStatus("EMPLOYED")

    cases = (
        (
            enums.EmploymentStatus.EMPLOYED,
            enums.EmploymentStatus,
            "EMPLOYED",
        ),
        (
            enums.DisclosuresEmploymentStatus.EMPLOYED,
            enums.DisclosuresEmploymentStatus,
            "employed",
        ),
        ("EMPLOYED", enums.EmploymentStatus, "EMPLOYED"),
        ("employed", enums.DisclosuresEmploymentStatus, "employed"),
    )
    for status, expected_type, wire_value in cases:
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            disclosures = requests.UpdatableDisclosures(
                immediate_family_exposed=False,
                employment_status=status,
            )
        assert type(disclosures.employment_status) is expected_type
        assert disclosures.employment_status == wire_value

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        legacy = models.Disclosures(
            immediate_family_exposed=False,
            employment_status=enums.EmploymentStatus.EMPLOYED,
        )
        generated = models.Disclosures(
            immediate_family_exposed=False,
            employment_status=enums.DisclosuresEmploymentStatus.EMPLOYED,
        )
    assert type(legacy.employment_status) is enums.EmploymentStatus
    assert type(generated.employment_status) is enums.DisclosuresEmploymentStatus

    sent = requests.UpdateAccountRequest(
        disclosures=requests.UpdatableDisclosures(
            employment_status=enums.DisclosuresEmploymentStatus.EMPLOYED,
        )
    ).to_request_fields()
    assert sent["disclosures"]["employment_status"] == "employed"

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        parsed = build_from_response(
            models.Disclosures,
            {"immediate_family_exposed": False, "employment_status": "EMPLOYED"},
        )
    assert type(parsed.employment_status) is enums.EmploymentStatus


def test_input_models_accept_the_replacement_enums():
    identity = build_from_response(
        models.Identity,
        {
            "given_name": "Jane",
            "family_name": "Doe",
            "country_of_tax_residence": "USA",
            "funding_source": [enums.IdentityFundingSourceInner.SAVINGS],
        },
    )
    assert identity.funding_source == ["savings"]

    configurations = models.AccountTradingConfigurations(
        trade_confirm_email=enums.AccountConfigurationsTradeConfirmEmail.NONE
    )
    assert configurations.trade_confirm_email == "none"


def test_account_activities_request_accepts_both_category_enums():
    # ActivityCategory's deprecation names the Trading enum, while the Broker spec
    # generates its own class with the same values.
    for category in (
        enums.GetAccountActivitiesCategoryParameter.TRADE_ACTIVITY,
        trading_enums.GetAccountActivitiesCategoryParameter.TRADE_ACTIVITY,
    ):
        request = requests.GetAccountActivitiesRequest(category=category)
        assert type(request.category) is type(category)
        assert request.to_request_fields()["category"] == "trade_activity"


def test_deprecated_compatibility_types_do_not_warn_during_import():
    subprocess.run(
        [
            sys.executable,
            "-W",
            "error::DeprecationWarning:alpaca",
            "-c",
            "import alpaca.broker.enums; import alpaca.broker.models; import alpaca.broker.requests",
        ],
        check=True,
    )


def _rebalancing_run(run_type: str, initiated_from: str) -> dict:
    return {
        "id": "2ad28f83-796c-4c4d-895e-d360aeb95297",
        "type": run_type,
        "amount": None,
        "initiated_from": initiated_from,
        "status": "COMPLETED_SUCCESS",
        "account_id": "cf175fbc-ca19-4741-88ed-70d6c133f8d7",
        "portfolio_id": "ac89fa84-e3bb-48ff-9b81-d5f313e77463",
        "weights": [{"type": "asset", "symbol": "SPY", "percent": "100"}],
        "orders": [],
        "created_at": "2026-12-01T10:46:08.045817Z",
        "updated_at": "2026-12-01T13:11:07.84719Z",
    }


def test_legacy_run_enums_keep_every_member_of_their_replacement():
    pairs = (
        (enums.RunType, generated_enums.PortfolioRunType),
        (enums.RunInitiatedFrom, generated_enums.PortfolioRunInitiator),
        (enums.RunStatus, generated_enums.PortfolioRunStatus),
    )
    for legacy, replacement in pairs:
        missing = {m.value for m in replacement} - {m.value for m in legacy}
        assert not missing, (legacy.__name__, missing)


def test_broker_client_reads_dashboard_and_partial_liquidation_runs(reqmock, client):
    from alpaca.common.enums import BaseURL, PaginationType

    run_id = "2ad28f83-796c-4c4d-895e-d360aeb95297"
    dashboard = _rebalancing_run("full_rebalance", "dashboard")
    liquidation = _rebalancing_run("partial_liquidation", "system")
    reqmock.get(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/rebalancing/runs/{run_id}",
        json=dashboard,
    )
    reqmock.get(
        f"{BaseURL.BROKER_SANDBOX.value}/v1/rebalancing/runs",
        json={
            "runs": [_rebalancing_run("invest_cash", "api"), dashboard, liquidation],
            "next_page_token": None,
        },
    )

    single = client.get_run_by_id(run_id)
    page = client.get_runs(handle_pagination=PaginationType.NONE)

    assert single.initiated_from == "dashboard"
    assert [run.type for run in page.runs] == [
        "invest_cash",
        "full_rebalance",
        "partial_liquidation",
    ]
    assert page.runs[1].initiated_from == "dashboard"
    assert page.runs[2].type is enums.RunType.PARTIAL_LIQUIDATION


def test_position_closed_response_parses_the_documented_error():
    # The "Partially Closed" example of the close-all-positions 207 response.
    response = models.PositionClosedResponse.model_validate(
        {
            "symbol": "NVDA",
            "status": 403,
            "body": {
                "available": "2",
                "code": 40310000,
                "existing_qty": "2",
                "held_for_orders": "0",
                "message": "insufficient qty available for order (requested: 10, available: 2)",
                "symbol": "NVDA",
            },
        }
    )

    assert type(response.body) is models.ClosePositionError
    assert response.body.code == 40310000
