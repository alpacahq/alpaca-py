"""Trading API exports, loaded on demand to keep submodule imports independent."""

from importlib import import_module as _import_module
from typing import TYPE_CHECKING as _TYPE_CHECKING

if _TYPE_CHECKING:
    from alpaca.trading.client import *
    from alpaca.trading.models import *
    from alpaca.trading.enums import *
    from alpaca.trading.requests import *
    from alpaca.trading.stream import *

_EXPORT_MODULES = ("client", "models", "enums", "requests", "stream")


def _load_exports() -> None:
    if "__all__" in globals():
        return

    # Match the previous star imports, including their order for overlapping names.
    exports = {}
    for name in _EXPORT_MODULES:
        module = _import_module(f".{name}", __name__)
        names = getattr(module, "__all__", None)
        if names is None:
            names = (name for name in vars(module) if not name.startswith("_"))
        exports.update((name, getattr(module, name)) for name in names)
    globals().update(exports)
    globals()["__all__"] = [name for name in globals() if not name.startswith("_")]


def __getattr__(name: str):
    if name in _EXPORT_MODULES:
        return _import_module(f".{name}", __name__)
    if name == "__all__" or not name.startswith("_"):
        _load_exports()
        if name in globals():
            return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    _load_exports()
    return sorted(globals())
