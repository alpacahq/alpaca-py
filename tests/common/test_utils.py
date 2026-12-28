from enum import Enum
from uuid import UUID

import pytest

from alpaca.common.utils import validate_uuid_id_param

SAMPLE_UUID_STR = "904837e3-3b76-47ec-b432-046db621571b"
SAMPLE_UUID = UUID(SAMPLE_UUID_STR)


class CustomStr(str):
    pass


class StrEnumId(str, Enum):
    ACCOUNT = SAMPLE_UUID_STR


class CustomUUID(UUID):
    pass


def test_validate_uuid_id_param_accepts_uuid_and_str():
    assert validate_uuid_id_param(SAMPLE_UUID) is SAMPLE_UUID

    parsed = validate_uuid_id_param(SAMPLE_UUID_STR)
    assert type(parsed) is UUID
    assert parsed == SAMPLE_UUID


def test_validate_uuid_id_param_accepts_str_subclasses():
    parsed_custom = validate_uuid_id_param(CustomStr(SAMPLE_UUID_STR))
    assert type(parsed_custom) is UUID
    assert parsed_custom == SAMPLE_UUID

    parsed_enum = validate_uuid_id_param(StrEnumId.ACCOUNT)
    assert type(parsed_enum) is UUID
    assert parsed_enum == SAMPLE_UUID


def test_validate_uuid_id_param_accepts_uuid_subclass():
    custom_uuid = CustomUUID(SAMPLE_UUID_STR)
    result = validate_uuid_id_param(custom_uuid)
    assert result is custom_uuid
    assert isinstance(result, UUID)
    assert result == SAMPLE_UUID


@pytest.mark.parametrize("invalid_str", ["not-a-uuid", CustomStr("not-a-uuid")])
def test_validate_uuid_id_param_rejects_invalid_uuid_str(invalid_str):
    with pytest.raises(ValueError):
        validate_uuid_id_param(invalid_str)


@pytest.mark.parametrize("invalid_value", [None, 123, True, b"1234", object()])
def test_validate_uuid_id_param_rejects_non_uuid_non_str(invalid_value):
    with pytest.raises(ValueError, match="account_id must be a UUID or a UUID str"):
        validate_uuid_id_param(invalid_value)

    with pytest.raises(ValueError, match="order_id must be a UUID or a UUID str"):
        validate_uuid_id_param(invalid_value, var_name="order_id")
