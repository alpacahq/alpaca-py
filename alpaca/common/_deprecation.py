"""Helpers for compatibility types that are deprecated by a generated replacement."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Annotated, Any, Callable, Iterator, Mapping, TypeVar, Union
import warnings

from pydantic import Field, TypeAdapter
from typing_extensions import deprecated

_T = TypeVar("_T", bound=type)
_M = TypeVar("_M")
_F = TypeVar("_F", bound=Callable[..., Any])
_Legacy = TypeVar("_Legacy")
_Generated = TypeVar("_Generated")

# The type of a field that nests a deprecated class: ``LegacyFirst[Old, Replacement]``
# also accepts the generated replacement. Validation tries the deprecated class
# first, so API payloads keep parsing into it even if a regenerated replacement gains
# fields; instances of either class are kept as they are, and payloads only the
# replacement accepts fall back to it.
LegacyFirst = Annotated[Union[_Legacy, _Generated], Field(union_mode="left_to_right")]

# Set while an SDK client builds a model from an API response. The caller cannot
# choose the returned type, so the direct-instantiation warning is not actionable.
_BUILDING_FROM_RESPONSE: ContextVar[bool] = ContextVar(
    "alpaca_building_from_response", default=False
)
_DEFER_SHARED_MODEL_MODULE: ContextVar[bool] = ContextVar(
    "alpaca_defer_shared_model_module", default=False
)


@contextmanager
def _defer_shared_model_module() -> Iterator[None]:
    """Allow schema construction to read module names without loading re-exports."""
    token = _DEFER_SHARED_MODEL_MODULE.set(True)
    try:
        yield
    finally:
        _DEFER_SHARED_MODEL_MODULE.reset(token)


@contextmanager
def building_from_response() -> Iterator[None]:
    """Mark the enclosed code as the SDK building models from an API response.

    Deprecated models warn when users instantiate them directly. Pydantic also runs
    a model's own ``__init__`` when it validates the model inside a list or another
    model, so the SDK builds every response inside this context to stay silent.
    """
    token = _BUILDING_FROM_RESPONSE.set(True)
    try:
        yield
    finally:
        _BUILDING_FROM_RESPONSE.reset(token)


def builds_from_response(func: _F) -> _F:
    """Run ``func`` inside :func:`building_from_response`.

    For constructors that build deprecated models from API data themselves, such as
    a set that parses each item.
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        with building_from_response():
            return func(*args, **kwargs)

    return wrapper  # type: ignore[return-value]


def build_from_response(cls: "type[_M]", data: Mapping[str, Any]) -> _M:
    """Build ``cls`` from an API response through its normal ``__init__``.

    Compatibility shapes warn when users instantiate them directly. Clients use this
    helper so returning a shape stays silent, while custom ``__init__`` logic (such
    as Calendar's time parsing) still runs.
    """
    with building_from_response():
        return cls(**data)


def parse_from_response(type_: Any, data: Any) -> Any:
    """Validate an API response against ``type_``, such as ``List[Order]``.

    The list-capable sibling of :func:`build_from_response`: deprecated models in the
    result stay silent, as they do when a client builds a single model.
    """
    with building_from_response():
        return TypeAdapter(type_).validate_python(data)


def compatibility_shape_message(name: str) -> str:
    """Deprecation text for a same-name legacy type awaiting its generated twin.

    Temporary: kept only so later branches in the release stack that still import
    it keep working. Remove once every caller uses the literal two-decorator form.
    """
    return (
        f"{name} is a temporary compatibility shape and will be replaced "
        f"by the OpenAPI-generated {name} in a future release."
    )


def deprecate_compatibility_shape(cls: _T) -> _T:
    """Mark a hand-written public type that shares a name with a generated replacement.

    Temporary: type checkers (PEP 702) do not see the ``deprecated`` applied here.
    New code should use a literal ``@deprecated(MESSAGE, category=None)`` above
    ``@warn_on_direct_instantiation(MESSAGE)`` instead. This shim exists only so
    later branches in the release stack that still import it keep working, and
    should be removed once those callers are migrated.

    Not for enums: enum lookup never calls ``__init__``, so nothing would warn, and an
    enum shape deprecates only the members its generated twin lacks.
    """
    message = compatibility_shape_message(cls.__name__)
    return warn_on_direct_instantiation(message)(
        deprecated(message, category=None)(cls)
    )


def warn_on_direct_instantiation(message: str):
    """Warn when the decorated compatibility class itself is instantiated.

    Unlike ``typing_extensions.deprecated``, this does not warn when a subclass is
    declared. That distinction matters for compatibility bases such as OrderRequest,
    which still have public subclasses during the deprecation window.

    This only provides the runtime warning. Type checkers (PEP 702) do not execute
    decorator helpers, so apply a literal ``@deprecated(message, category=None)``
    directly on each public class as well, with the same message::

        @deprecated(MESSAGE, category=None)
        @warn_on_direct_instantiation(MESSAGE)
        class CreateWatchlistRequest: ...

    Not for enums: enum lookup never calls ``__init__``, so nothing would warn, and an
    enum shape deprecates only the members its generated twin lacks.
    """

    def decorate(cls: _T) -> _T:
        original_init = cls.__init__

        @wraps(original_init)
        def warned_init(self, *args, **kwargs):
            if type(self) is cls and not _BUILDING_FROM_RESPONSE.get():
                warnings.warn(message, DeprecationWarning, stacklevel=2)
            original_init(self, *args, **kwargs)

        cls.__init__ = warned_init
        return cls

    return decorate
