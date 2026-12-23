"""Allowlist patterns for unmapped generated models name each class."""

import fnmatch

import check_surface
import pytest


@pytest.mark.parametrize(
    "item",
    [
        "response:alpaca.data.EventContractFutureModel.field",
        "response:alpaca.data.IndexFutureModel.field",
        "response:alpaca.data.StockV3FutureModel.field",
    ],
)
def test_new_generated_model_with_an_allowlisted_prefix_is_not_hidden(item):
    # A model the next spec refresh adds must get a scenario or its own entry, even
    # when its name shares a prefix with models that are allowlisted today.
    patterns = check_surface.load_allowlist()

    assert not any(fnmatch.fnmatchcase(item, pattern) for pattern in patterns)
